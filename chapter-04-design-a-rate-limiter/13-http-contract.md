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

Next: [14 — Retries](14-retry-mechanisms.md).
