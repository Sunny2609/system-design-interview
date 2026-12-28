# 03 — Token Bucket

## Mental model

A bucket contains credits called tokens. A token normally represents permission to admit one request (or a defined amount of work). Tokens accumulate at a fixed configured rate up to a maximum bucket capacity. Requests consume tokens. Insufficient tokens result in rejection or explicit waiting, depending on policy.

Two independent settings: bucket capacity B and refill rate r tokens/second. A full bucket of 10 tokens with r = 2/s permits a burst of 10; under continuous demand, long-run admitted work approaches 2/s.

```mermaid
flowchart TD
    F["Refill: 2 tokens/sec"] --> B["Bucket<br/>Max 10 tokens"]
    R["Request costs 1 token"] --> C{"Enough tokens?"}
    B --> C
    C -->|Yes| A["Consume 1 → admit"]
    C -->|No| N["Reject / retry later"]
```

## Formula

At time t, last update s, available tokens q:

    new_tokens = min(B, q + r × max(0, t - s))

If new_tokens ≥ request_cost, subtract the cost and allow. Persist both new token balance and refill timestamp. Otherwise reject. A lazy refill avoids a timer for each identity; calculate elapsed time on demand. Clamp backward clock movement or use a suitable authoritative clock. In a distributed implementation, use a stable time authority and ensure update is atomic.

## Walkthrough (B=5, r=2/s, cost=1, starts full)

| Time (s) | Event | Tokens before consumption | Tokens after | Result |
|---:|---|---:|---:|---|
| 0 | Burst of 5 | 5 | 0 | All five allowed |
| 0 | Request 6 | 0 | 0 | Reject |
| 0.25 | Request 7 | 0.5 | 0.5 | Reject |
| 0.50 | Request 8 | 1 | 0 | Allow |
| 2.00 | Request 9 | 3 | 2 | Allow |
| 10.00 | Request 10 | 5 (capped) | 4 | Allow |

If q = 0.5 and cost=1, earliest availability absent competition is (1−0.5)/2 = 0.25 s. Round HTTP Retry-After up to whole seconds if expressing delta-seconds.

## What is the bound?

Over an interval of duration T seconds, a full starting bucket allows up to B + rT units of work, subject to integer/cost accounting. Therefore r=100/60 and B=100 does **not** enforce a hard rolling 100/min. It permits up to about 200 units over a 60-second interval. Token bucket is excellent for burst tolerance, not strict rolling quotas.

## Python decision, explained

```python
tokens = min(capacity, tokens + rate * elapsed)
if tokens >= cost:
    tokens -= cost
    allowed = True
else:
    allowed = False
```

The first line accounts for accrued credit but never exceeds capacity. The check is the quota decision. The subtraction reserves credit. See [runnable models](labs/python/limiters.py) for per-instance locking and controllable time, and [Redis token bucket](labs/redis/token_bucket.lua) for one-key atomic state. Floating arithmetic introduces small numerical errors; integer microtokens are another option for carefully bounded precision.

## State, complexity and SRE implications

A hash can hold remaining tokens and last update time per identity/rule. Expected O(1) operations and O(1) state per scope. Use a TTL covering time to refill from empty (B/r), with margin; eviction or early expiry recreates a full bucket and grants excess credit. If rate is zero, define a non-refilling policy separately rather than divide by zero. Reject costs above maximum capacity; they can never be satisfied. Changes to capacity/refill policy need migration semantics.

### When to choose

- Public reads with legitimate bursts; API clients with average rate contracts.
- Weighted cost policies: a heavy export may cost more tokens than a lightweight read.
- Local emergency fallback and hierarchical policing (under an explicit quota trade-off).

### Where it is a poor fit

- Exact rolling quota requirements.
- Backends that cannot absorb a short burst; combine with concurrency limits or a shaper.

## Interview follow-ups

**Why two parameters?** Rate controls long-run throughput, capacity controls immediate burst.
**Why lazy refill?** No periodic work proportional to all idle users.
**How would you keep requests fair?** Scope buckets per identity/tenant; add a distinct global budget.
**What if Redis fails?** Endpoint-specific fail-closed, or bounded local bucket based on safe total capacity. Do not silently recreate an unlimited bucket.
**Why weight requests?** RPS treats cheap and expensive work equally; weighted credits are a first approximation of resource cost.

Next: [04 — Leaky bucket](04-leaky-bucket.md).
