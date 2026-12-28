# 13 — Exceeding the Limit: HTTP Responses and Queues

## Decision outcomes

| Situation | Common response |
|---|---|
| Caller exceeds a configured quota | 429 Too Many Requests |
| Backend temporarily unavailable or service-wide load shed | 503 Service Unavailable (policy may instead use 429) |
| Limiter state cannot be checked and fail-closed due to dependency failure | 503 or defined service error, not falsely claiming confirmed quota exhaustion |
| Async job durably accepted under contract | 202 Accepted + job reference |
| Forwarded request | Actual backend result, not automatically 200 |

A 429 response is often generated at the gateway, avoiding backend work. It can contain a useful retry hint. A 503 may also carry Retry-After. No client should automatically retry every failure.

## HTTP headers

| Header | Meaning |
|---|---|
| Retry-After | Standard HTTP field; delay in whole seconds or HTTP date |
| X-RateLimit-Limit | Common nonstandard vendor-specific maximum usage |
| X-RateLimit-Remaining | Common nonstandard available quota |
| X-RateLimit-Reset | Vendor-specific reset time; verify timestamp/delay semantics |
| X-RateLimit-Retry-After | Custom field encountered in some designs; prefer standard Retry-After for interoperable hint |

Avoid presenting X-prefixed fields as universally standardized. Document policy scope, units, and whether remaining quota is an estimate. If multiple policies apply, identify the binding quota without leaking sensitive infrastructure or identity details.

```http
HTTP/1.1 429 Too Many Requests
Content-Type: application/json
Cache-Control: no-store
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 0
Retry-After: 15

{"error":"rate_limit_exceeded","retry_after_seconds":15}
```

Example: fixed minute starts 10:00:00, quota exhausted, request at 10:00:45, next aligned window begins 10:01:00 ⇒ wait 15 seconds. Round fractional hints up. Retry-After says when retry may become reasonable, not that a slot is reserved.

## How to compute the hint

| Algorithm | Earliest possible retry, absent competition |
|---|---|
| Fixed window | Next window boundary minus now |
| Sliding log | Oldest accepted timestamp + W − now (single-unit request) |
| Token bucket | Required missing tokens / refill rate, if request cost ≤ capacity |
| Sliding counter | Estimate decay until admission possible, accounting for rotation; or conservative next opportunity |
| Leaky queue | Next dispatch can free space; queue-specific estimate, not a guaranteed reservation |

## Async vs sync

```mermaid
flowchart TD
  A["Quota decision"] --> B{"Allowed?"}
  B -->|Yes| S["Synchronous backend request"]
  B -->|No| C{"Explicit async contract?"}
  C -->|No| D["429"]
  C -->|Yes| Q{"Bounded queue and deadline?"}
  Q -->|Durably accepted| E["202 + job ID"]
  Q -->|No space| F["429 / 503"]
  E --> W["Consumer with controlled actual execution"]
```

Queuing is not a universal alternative to rejection; clients must know whether an operation is pending. A payment cannot safely be both acknowledged as completed and silently queued. Define idempotency, expiration, delivery guarantee, status polling, cancellation, retry handling and DLQ.

## Client behavior

Respect server hints and distinguish 429 from 503. Bound attempts and elapsed deadline, add jitter, retry only safe/idempotent operations. Do not queue indefinitely on the client. Never expose raw rate-limit identity or secret values in debug fields. Monitor client-side retry traffic separately.

**Interview answer:** “For quota exhaustion I return 429 with a documented Retry-After if possible. For a dependency outage causing an unknown decision I return a distinct service failure or activate a controlled fallback.”


---

# Deep dive — API responses, retry negotiation and async handling

## 1. Denial and dependency failure are distinct

Suppose a user has a fixed window allowance of 100 calls/min. They have already admitted 100. An authoritative quota check for call 101 is a definite denial. The gateway sends HTTP 429 and does not forward. This is useful for the user because they can interpret a stated quota and wait for capacity.

Now suppose the quota store times out before the system learns whether call 101 is permitted. The gateway has no evidence that quota is exceeded. Returning a misleading definite “quota exceeded” makes troubleshooting difficult and can hide a limiter outage. Our generic API uses a separate service-unavailable response (for example 503) unless an explicitly defined bounded fallback can produce another decision. An actual gateway's default dependency failure response may vary; configure and test it. For example, the documented Envoy global HTTP rate-limit filter's failure-deny behavior may produce 500, so a public 503 contract needs an appropriate adapter or configuration.

A downstream service that is overloaded even though an individual user is below their quota may choose a 503 load-shedding response. A shared service-level rate *policy* may instead use 429. What matters is a documented contract and observable reason, not a universal mapping for every situation.

## 2. A concrete response conversation

```http
HTTP/1.1 429 Too Many Requests
Content-Type: application/json
Cache-Control: no-store
Retry-After: 15
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 0

{"error":"rate_limit_exceeded","retry_after_seconds":15}
```

Here the limit and remaining fields are illustrative nonstandard fields. RFC 6585 defines 429 and permits Retry-After; RFC 9110 defines Retry-After as delay-seconds or an HTTP date. Avoid claiming that legacy X-prefixed fields have universal units or standard behavior. Some providers return a reset epoch, other APIs use a delay. Follow the actual API documentation. Avoid conflicting or inconsistent headers.

In a fixed 60-second window starting at 10:00:00, if the request arrives at 10:00:45.2, wait=14.8s. A delta-seconds header of 15 is conservative. If the algorithm is sliding log, calculate when enough active events expire; the window may not reset at a fixed minute boundary. For token bucket, calculate the missing credit divided by refill. For an approximate counter, use a conservative meaningful estimate or omit a hint if not reliable.

When several independent limits apply, there is no universal scalar “remaining”. A user may have four user credits but zero tenant credits. If you expose a value, identify the corresponding documented binding policy or use the most restrictive meaningful quota for the request type. Do not disclose another tenant's traffic count or internal state.

## 3. Client logic: obey a minimum, spread retries, preserve deadline

```mermaid
flowchart TD
    A["Client sends safe request"] --> B{"Response"}
    B -->|"Success"| OK["Finish"]
    B -->|"429 / retryable temporary failure"| R{"Attempts and deadline remain?"}
    B -->|"Permanent / unsafe"| E["Return failure"]
    R -->|No| E
    R -->|Yes| W["Calculate backoff + randomized delay<br/>respect minimum server hint"]
    W --> D{"Enough remaining time for another call?"}
    D -->|No| E
    D -->|Yes| A
```

The client must distinguish “retryable” from “safe to retry.” A GET is usually safe in HTTP semantics, though misdesigned APIs can have side effects. A POST payment without idempotent operation identity must not be repeated simply because it timed out. If the network lost the response, the payment may have already committed. The business idempotency design in section 15 handles that scenario. Admission retries are also separately subject to ambiguous outcomes in Redis.

A client has a 3-second remaining deadline and receives Retry-After: 15. Sleeping for 15s and trying again is not consistent with that deadline. Return a failure to the caller or move work to an explicitly asynchronous workflow if permitted by product semantics. The smallest delay alone is not enough; reserve time for the next attempt's execution and for response delivery.

## 4. Synchronous versus asynchronous operations

If the rate limiter cannot accept an operation now, placing it in a queue is only legitimate when the API supports an asynchronous contract. Consider generation jobs or notification dispatch. Client sends POST job. Gateway authenticates, checks entitlement and queue capacity, and stores the accepted operation durably with an ID. Return 202 after durable acceptance. The response can include a status URL or job reference. A worker later executes under an independent dispatch limit and updates job status. Repeated submission should be deduplicated if it is unsafe. The queue is finite and job expiry/cancellation are explicit.

For synchronous reads or payment operations, silently enqueueing without an acknowledgement protocol can cause the client to time out and retry, producing duplicated work or side effects. If the queue is full or deadline cannot be met, reject early. If a job was accepted, do not later tell the client it was never accepted simply because a response timed out. Reconciliation and status polling help resolve uncertainty.

## 5. Verification matrix

| Case | Expected public behavior | Backend call? |
|---|---|---|
| Within all required quotas | Return real backend result | Yes |
| Confirmed individual quota denial | 429 + documented hint if known | No |
| Sensitive route decision unavailable | Defined service error/fail closed | No |
| Read route fallback grants safely | Return backend result, degraded decision observable | Yes |
| Incoming request identity invalid | Auth/validation response | No |
| Async job durably accepted | 202 + job ID | Later worker |
| Async queue full | Documented 429 or 503 by reason | No new job |

Test this at integration level. An algorithm unit test may say false, but an incorrect gateway branch could still forward. The new HTTP lab verifies both the returned status and local simulated upstream execution count.

**Interview answer:** “I separate definite quota denial from an unknown decision. I expose a meaningful 429 and Retry-After where available, implement an explicit unavailable outcome, and ensure blocked requests never hit the backend. Clients respect waiting hints and overall deadlines. Async acceptance is a durable queue contract, not a hidden wait in a synchronous request.”

Next: [14 — Retries](14-retry-mechanisms.md).
