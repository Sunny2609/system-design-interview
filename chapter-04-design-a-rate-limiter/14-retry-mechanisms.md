# 14 — Retry Storms, Exponential Backoff and Jitter

## Retry storm, with numbers

Backend capacity 10k RPS; fresh traffic 15k RPS. Assume all rejected requests retry exactly next second forever; 10k admissions every second; no deadline or backoff.

| Second | Fresh | Retried | Offered | Rejected |
|---:|---:|---:|---:|---:|
| 1 | 15,000 | 0 | 15,000 | 5,000 |
| 2 | 15,000 | 5,000 | 20,000 | 10,000 |
| 3 | 15,000 | 10,000 | 25,000 | 15,000 |
| 4 | 15,000 | 15,000 | 30,000 | 20,000 |
| 5 | 15,000 | 20,000 | 35,000 | 25,000 |
| 6 | 15,000 | 25,000 | 40,000 | 30,000 |

```mermaid
flowchart LR
    A["Overload / failure"] --> B["429, 503 or timeout"]
    B --> C["Immediate client retries"]
    C --> D["More offered load"]
    D --> A
```

Retries can increase gateway and Redis load even if the limiter protects the backend. Identify triggering failure separately from retry amplification.

## Capped exponential backoff

For retry index n starting at 0:
    cap_n = min(max_delay, base_delay × 2^n)
Base=1s, cap=30s gives 1, 2, 4, 8, 16, 30. Cumulative scheduled waiting after four failed retries is 1+2+4+8=15s (not including call execution). A deadline and max attempts must still bound total time.

Without jitter, thousands of clients that fail together retry at the same instants. This is synchronized retry pressure, often called a thundering herd.

```mermaid
sequenceDiagram
  participant A as Client A
  participant B as Client B
  participant G as Gateway
  A->>G: request at t0
  B->>G: request at t0
  G-->>A: 429
  G-->>B: 429
  Note over A,B: Identical 1-second timer
  A->>G: retry at t1
  B->>G: retry at t1
  Note over A,G: Another synchronized wave
```

## Full jitter

Sample U(0, cap_n); for cap=8s, clients sample different waits, e.g. 2.3s, 5.1s and 7.8s. Randomness smooths expected retry arrivals but does not guarantee no collisions. When server sends Retry-After, honor it as a minimum, then optionally add jitter to prevent a synchronized wave at expiry. Check the overall deadline before sleeping.

```python
import random

def retry_delay(attempt, retry_after=None):
    cap = min(30, 2 ** attempt)
    return max(0, retry_after or 0) + random.uniform(0, cap)
```

This simple policy adds jitter after the server minimum; other policies may use max(server minimum, jitter) but can cluster clients at the minimum. [Retry lab](labs/python/retry_policy.py) simulates this without real network calls. Production HTTP clients must parse date/seconds, respect request deadline and cancellation, limit attempts, avoid unsafe retries, and coordinate retry layers.

## Retry amplification

Three layers independently make at most three *total* attempts per operation (1 original + 2 retries). Worst-case downstream attempts per original call = 3×3×3=27; five layers = 243. This is cumulative work, not necessarily simultaneous RPS.

```mermaid
flowchart TD
    A["1 original request"] --> G["Gateway: 3 attempts"]
    G --> S["Service: 3 × 3 = 9 attempts"]
    S --> D["Dependency client: 9 × 3 = 27 attempts"]
```

Coordinate retries at the most appropriate layer, propagate deadlines and use a retry budget. If original traffic 10k RPS and retry allowance=10% of original arrivals in a window, permit about 1k additional retry attempts per second on average under that window contract (burst details depend on budget algorithm).

## Status-based decisions

| Status/error | Guidance |
|---|---|
| 400 / 403 | Generally do not retry unchanged |
| 401 | Refresh credentials if permitted, then bounded retry |
| 404 | Generally not; eventual consistency workflows may differ |
| 429 | Honor quota hint, bounded safe retry |
| 500 / 502 / 503 / 504 / timeout | May be transient, but retry only if safe and within budget |

A timeout is ambiguous: the operation may already have succeeded. See [15](15-idempotency-and-resilience.md).

**SRE troubleshooting:** split original and retry requests, inspect status and route, look for policy rollouts, check whether clients honor Retry-After, mitigate via retry budget/circuit breaker and restore load gradually.


---

# Deep dive — retry amplification, jitter and budgets

## 1. How a retry storm becomes a positive feedback loop

A service ordinarily receives 8,000 original calls per second. A downstream database slows, causing 25% of initial calls to time out. If each failed call is retried immediately once, the next offered wave can include 2,000 extra attempts, giving roughly 10,000 first-plus-retry attempts/s during steady conditions. The extra workload may cause more timeouts. This toy calculation assumes one immediate retry wave and unchanged originals; a real system has overlapping deadlines, varying success probabilities and possibly several waves.

Imagine a different simplified system with 15k fresh calls/s and capacity for only 10k attempts/s, and every rejected call retries the next second indefinitely. First second rejects 5k. Next second receives 20k, rejects 10k. Third receives 25k, rejects 15k. More retries can therefore increase offered load even when the underlying capacity remains unchanged. This is a recurrence, not a precise queue simulator; it illustrates positive feedback. As resource saturation worsens, capacity can fall, making real incidents even harder. If rate limiting protects the backend, the rejected calls still create traffic to the gateway and possibly Redis. A cheap local prefilter and client retry limits can protect the decision infrastructure itself.

## 2. Exponential backoff derived

Let base delay b=1 second and max delay cap=30 seconds. For retry index n starting at 0, upper delay d_n=min(30, 1×2^n).

| Retry # | n | Upper delay | Cumulative deterministic wait |
|---:|---:|---:|---:|
| 1 | 0 | 1 | 1 |
| 2 | 1 | 2 | 3 |
| 3 | 2 | 4 | 7 |
| 4 | 3 | 8 | 15 |
| 5 | 4 | 16 | 31 |
| 6 | 5 | 30 | 61 |

This shows a hidden danger even with backoff. If the client deadline is 10 seconds, the fourth retry cannot wait until the cumulative 15 seconds. Actual calls also consume time, so merely capping delay does not enforce the request deadline. Set both a finite total attempt count and an end-to-end deadline. A returned server hint can exceed max local backoff; in that case do not reduce the server minimum simply to fit your cap. If you cannot wait, stop.

## 3. Why deterministic backoff is insufficient by itself

Consider 1,000 clients receiving 503 at t=0. With identical deterministic waits, all first retries occur at roughly t=1, all next retries at t=3, and so on. The backend may temporarily recover between waves but gets hit simultaneously again. A jitter strategy randomizes delay to spread arrivals.

With full jitter, select a value uniformly from 0 to min(cap,b×2^n). At the fourth retry upper bound 8s, illustrative samples across clients could be 0.6, 3.4, 7.2, 2.1 and 5.8s. The expected jitter delay is half the cap for a uniform distribution. No randomness guarantees zero collisions; it reduces their concentration statistically. Equal jitter variants reserve part of the delay and randomize the remainder. Decorrelated variants use previous delays in their recurrence. You do not need to memorize multiple versions to answer well; explain which formula you implement and how it respects server hints.

If all clients receive Retry-After:15, randomizing in the interval [0,15] violates the server's indicated minimum. A straightforward policy waits at least 15 and adds jitter on top. This may increase latency, but preserves the server hint and spreads retry arrivals. Another policy takes the maximum of a sampled backoff and the minimum, which can concentrate many requests at exactly the minimum if it dominates; choose and document intentionally.

```mermaid
sequenceDiagram
    participant A as Client A
    participant B as Client B
    participant C as Client C
    participant G as Gateway
    A->>G: request
    B->>G: request
    C->>G: request
    G-->>A: 429, Retry-After=15
    G-->>B: 429, Retry-After=15
    G-->>C: 429, Retry-After=15
    Note over A,G: A waits 15+0.3s
    A->>G: retry at 15.3
    Note over B,G: B waits 15+1.2s
    B->>G: retry at 16.2
    Note over C,G: C waits 15+2.0s
    C->>G: retry at 17.0
```

## 4. Retry amplification across layers

Suppose gateway retries service A up to two additional attempts, A retries B up to two additional attempts, and B retries its database up to two additional attempts. Each layer can make three attempts total. In the worst case, one original operation generates 3×3×3=27 downstream attempts. If the requirement says “three retries”, that means four attempts, so the worst case becomes 4³=64. Differentiate retries and total attempts. The total number of downstream attempts is not necessarily concurrent, but it consumes throughput and deadline.

For a simple single-layer model with original RPS λ and independent per-attempt failure probability p, at most three attempts, expected attempts per original is 1+p+p². If p=0.2, amplification=1.24; 10k originals can yield ~12.4k attempts/s in a stable simplified model. If p=1 the cap is three. Real correlated overload invalidates the independent probability assumption; this example is mathematical intuition, not a production forecast.

The better policy is to choose which layer owns retries in a call chain. A gateway may not know whether an internal business operation is idempotent. The service owning that operation may have better knowledge and can retry safely under a propagated deadline. Multiple retry layers should not each blindly spend the full budget.

## 5. Retry budgets

A budget constrains additional retries relative to primary work or a configured allowance. Suppose the service receives 10,000 original attempts/s and the retry budget is 10% of originals under its stated time window. Illustrative sustained extra retries at most 1,000/s, so the workload cannot grow to three times original rate merely because every call fails. The number accumulated and permitted in a burst depends on implementation.

One implementation is a token bucket specifically for retry permits. Refill based on a configured safe rate or observed original-request volume, with an upper bound and modest burst. The first attempts use the primary admission policy; retries must also obtain a retry permit. Another implementation maintains an interval budget using original and retry counts. If the budget is exhausted, return the last meaningful failure rather than adding more load. A global budget can couple customers, so consider fairness by priority or tenant. When traffic is very low, define a minimum or maximum policy rather than dividing blindly by zero.

If the service becomes completely unavailable, spending the retry budget at the same rate indefinitely may still be wasteful. Circuit breakers can stop dependency calls for a cooldown while allowing bounded health probes. Combined controls:
- Retry policy decides whether and when another attempt is useful and safe.
- Retry budget bounds retry load.
- A circuit breaker reduces traffic to a dependency showing persistent failure.
- Rate/concurrency limits protect the healthy portion of the system.
- Cancellation and deadlines avoid doing work after the caller no longer cares.

## 6. Example client pseudo-code with correct accounting

```python
def call_with_policy(call, deadline, max_attempts, safe, budget):
    attempt = 0
    while attempt < max_attempts:
        if clock() >= deadline:
            raise DeadlineExceeded()
        attempt += 1
        result = call(timeout=remaining_timeout(deadline))
        if result.ok or not result.retryable or not safe:
            return result
        if attempt >= max_attempts:
            return result
        backoff = min(30, 1 * (2 ** (attempt - 1)))
        delay = result.minimum_wait + random_uniform(0, backoff)
        if clock() + delay >= deadline:
            return result
        if not budget.try_take():
            return result
        sleep(delay)
```

This is explanatory pseudo-code; functions and exception types are placeholders. A real implementation handles transport exceptions, parses HTTP Retry-After dates carefully, reserves time for the next call, honors cancellation and avoids a tight loop if the clock or SDK misbehaves. Budget reservation/refund needs defined semantics if a retry is cancelled before making the attempt. The included retry lab demonstrates delay and deadline calculations locally. The HTTP lab has simple request outcomes for testing a client.

## 7. Diagnose in production

At 10:15 a peak begins. Original traffic remains about 8k/s, while retry traffic rises to 24k/s, gateway CPU spikes, decision RPC pool queues, Redis latency and backend 503s rise. Distinguish the trigger (perhaps a database slowdown) from the amplifier (retries). Trace clients and layers using attempt-count metadata and bounded classifications. Check which layer retries which response, whether Retry-After is being honored, whether all clients wake at one reset, and whether deadlines are inherited.

Mitigation sequence: contain excess attempts with a bounded retry budget, backoff/jitter if an SDK or policy can be safely changed, isolate expensive traffic and shed noncritical load, then restore downstream health. If a recent retry-policy release caused amplification, roll it back through the appropriate process. Verify fresh vs retry traffic ratio, admitted backend throughput, p99 decision latency, user success and backlog age. Do not declare the issue solved merely because total RPS drops; it can drop because legitimate users gave up.

References for further reading: [Google SRE — handling overload](https://sre.google/sre-book/handling-overload/), [cascading failures](https://sre.google/sre-book/addressing-cascading-failures/), [AWS Builders' Library — retries and jitter](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/).

Next: [15 — Idempotency and resilience](15-idempotency-and-resilience.md).
