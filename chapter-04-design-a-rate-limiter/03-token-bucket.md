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


---

# Deep dive — deriving the algorithm, proving its behavior, and implementing it

## 1. Why two parameters, not just requests per second?

Imagine a mobile app making ten API requests when a user opens a dashboard. The user waits between these dashboard visits. A rule of two requests per second implemented as a strict per-second counter forces the other eight calls to be delayed or rejected even when the backend could easily absorb the short spike. Setting the maximum to ten per second permanently might be too generous if thousands of users do so continuously. Token bucket separates an immediate burst allowance (capacity B) from a sustainable rate (refill r). You can independently decide how much idle credit is retained and how quickly it is restored.

We want B=10 and r=2 tokens/second. Initially q=10. An admissible request of cost one transfers one credit out of the bucket. After an interval of 0.5 seconds, one new credit accrues. A bucket cannot retain more than ten credits even after hours of no traffic. This caps burst allowance and keeps state bounded.

The common drawing suggests a background timer depositing tokens. That is one implementation, but at one million active subjects, running one timer per subject is wasteful. Instead store only q and s (last accounting timestamp). At each call, calculate how many tokens would have accumulated between s and current authoritative time t. Never increase beyond B. If the incoming cost c fits the balance, debit c. Update the accounting time so the same elapsed interval is never counted twice. If the request is denied, you still account for any refill and advance the timestamp.

```mermaid
sequenceDiagram
    participant C as Client
    participant L as Limiter
    participant R as Bucket state
    C->>L: Request (cost 1, trusted scope)
    L->>R: Read q and s
    R-->>L: q=0.25, s=10.0s
    L->>L: t=10.5; accrue 1; q=1.25
    L->>L: debit 1; remaining=0.25
    L->>R: Save q=0.25, s=10.5
    L-->>C: Admit
    Note over L,R: One atomic transition in the real shared store
```

## 2. Work through an exact burst trace

Assume B=4, refill r=2/s, starts full, no time moves between calls with the same timestamp. Use real numbers for clarity.

| Request | Time (s) | Prior balance | Elapsed | Refilled balance capped | Cost | Decision | Remaining |
|---|---:|---:|---:|---:|---:|---|---:|
| A | 0.00 | 4 | 0 | 4 | 1 | allow | 3 |
| B | 0.00 | 3 | 0 | 3 | 1 | allow | 2 |
| C | 0.00 | 2 | 0 | 2 | 2 | allow | 0 |
| D | 0.20 | 0 | 0.20 | 0.40 | 1 | deny | 0.40 |
| E | 0.40 | 0.40 | 0.20 | 0.80 | 1 | deny | 0.80 |
| F | 0.50 | 0.80 | 0.10 | 1.00 | 1 | allow | 0.00 |
| G | 1.75 | 0.00 | 1.25 | 2.50 | 2 | allow | 0.50 |
| H | 10.00 | 0.50 | 8.25 | 4.00 | 4 | allow | 0.00 |

At request D, the balance is 0.4, the deficit is 0.6, and the minimum theoretical wait for cost one is 0.6/2 = 0.3 seconds. E arrives too early. F arrives exactly when the credit is available. The denial did not consume one token and did not discard accumulated fraction. With a numeric representation that introduces tiny floating-point errors, a request at an exact boundary may be denied because q is computed as 0.999999999. Use fixed-point arithmetic where the contract requires reliable repeatable rounding, and test the boundary with exact units. Never introduce a large undocumented epsilon that grants appreciable extra capacity.

## 3. Derive the total-admission bound

During an interval of duration T, the bucket contains at most B credit at the beginning. During that interval it can acquire at most rT additional credit. No work is admitted without deducting credits. Therefore the total admitted work during that interval is bounded by B + rT. Discarded credits when the bucket is full can only lower the actual admitted work.

Example: a bucket configured with B=60 and r=1/s might admit a burst of 60 and then another 60 over the next minute. It should not be advertised as a strict “60 requests in any rolling minute.” Its intended semantics are a steady sustainable rate of one per second and an immediate burst up to sixty when full.

The upper bound is an envelope; endpoint inclusivity, discrete units and exact timestamps can change the attainable integer count by one. The important systems conclusion is that capacity contributes a separate burst term. If a backend can safely process ten outstanding requests at once, a burst capacity of 1,000 may be dangerous even when the steady rate is fine. Use a separate concurrency guard and measured headroom.

## 4. Design a fixed-point implementation (Python reasoning)

Represent the bucket using integer microcredits, for example 1 token = 1,000,000 units. Store the last timestamp in integer microseconds and a refill rate expressed in compatible units. When rates are fractional, represent the rate as a rational pair, and keep a remainder if required to avoid systematic truncation. Clamp balance to capacity; if clamped, discard the fractional surplus consistently. Use an atomic transition around reading, computing, and updating. Bound parameters so multiplication cannot exceed the numeric precision of the implementation. Redis Lua commonly works with double-precision numbers, so “integer-looking” calculations still have representation limits.

A simple educational alternative for a fixed rate of 2 tokens/s and microseconds is:

```python
MICRO = 1_000_000

def decision(balance, last_us, now_us, capacity, cost):
    if now_us < last_us:
        raise ValueError("clock regressed")
    accrued = 2 * (now_us - last_us)
    balance = min(capacity * MICRO, balance + accrued)
    needed = cost * MICRO
    allowed = balance >= needed
    if allowed:
        balance -= needed
    return allowed, balance, now_us
```

For the chosen rate, two microcredits accrue for each microsecond. This illustrative function is deliberately specific to that rate; a generalized implementation needs correct scaling and overflow limits. In a single process, call it under a lock. With multiple replicas it must execute where the authoritative state is serialized. The repository's Redis Lua example implements a general numeric rate, using Redis time. The Python model has a simpler interface for experimentation.

## 5. Redis model and safe expiry

State might look like this:

```text
key = rl:{tenantA:user9:read}:token
hash:
  tokens = 0.50
  last   = 101750  # milliseconds on a consistent clock
```

Both fields are necessary. Storing only the balance would not reveal elapsed time. Storing only last time would lose the cost of recent requests. Redis script logic retrieves both, refills, checks cost, persists the remaining balance, updates the timestamp and computes a safe expiry. Expiry should not recreate a full bucket while it would still be partially depleted. A conservative idle retention time at least B/r seconds from the final state update permits the bucket to naturally refill fully before it is deleted. Example B=60, r=2/s ⇒ retention 30 seconds or more; add an operational margin as needed. If quota starts empty, this expiry/recreation policy needs redesign because recreation would have different semantics.

Lua execution serializes state changes at one primary. Suppose q=1 and two requests arrive on different limiter replicas. If both read q=1 before either persists 0, both may allow. With one script, first debits 1, second observes the new balance, and it denies unless enough time has passed. The state is shared and the check/update becomes indivisible relative to other commands. A local Python lock cannot provide this across pods. If Redis fails over and loses the update, the new authority may see q=1 again, so the normal guarantee must be qualified.

A missing Redis reply is ambiguous: the script may already have debited the token. If an admission RPC is retried automatically, the same logical attempt could be charged twice. For protective quotas, this may be acceptable if documented and bounded. For billed credits, use a stronger idempotent reservation and accounting mechanism.

## 6. Failure cases and debugging

| Symptom | Evidence to collect | Why it may happen | Corrective direction |
|---|---|---|---|
| Bursts exceed configured steady rate | Plot arrivals in short and long windows; inspect capacity and refill | Burst B is intentionally separate | Reduce burst if measured backend cannot absorb it |
| Balance never recovers | Last update and time units; validated refill | Seconds/milliseconds mixed; bad rate; clock regression | Fix units, test deterministic boundaries |
| Sudden extra credits after deployment | Compare state keys and policy migration | Key version changed or expired too early | Preserve compatible state; explicit migration |
| Extra grants across pods | Parallel call trace and shared-key identity | Local state or split read/check/write | Shared atomic transition |
| Huge tenant delays others | Per-tenant work and shard load | One global key or large tenants' bursts | Hierarchical quota and resource guards |

A practical triage should ask whether observed traffic exceeds the documented token-bucket envelope before calling it a correctness defect. If the observed rolling-minute total exceeds the refill rate × minute but stays within the burst-plus-refill envelope, the algorithm may be operating as specified. If it exceeds even that bound, inspect clock, state-loss, race and key consistency.

## 7. Interview follow-up with numerical selection

**Question:** “Design for 600 steady requests per minute, with a burst of 20. What are the parameters?”

Set r=600/60=10 tokens/s and B=20 for unit costs. If full, 20 may be accepted immediately; after depletion, one new unit is accrued every 0.1 seconds. Over sixty seconds the envelope permits 620 units. If the stated requirement is actually no more than 600 in every rolling minute, this bucket alone does not meet it. Ask whether a separate exact or approximate rolling quota is required. If the service latency changes and completion capacity drops below ten/s, the bucket is not a health detector; use a dynamic capacity guard.

**Question:** “Would you always use it for AI inference?”

Use the token bucket for tenant-level work admission, but r and B represent estimated work, not necessarily network requests. A model-serving service has bounded concurrent sequences and GPU memory. Even a tenant with credits can be denied if no safe resource slot exists. The platform needs to budget cost, cap generation and queue age, and handle cancellations. This is a useful place to explain why two different admission axes coexist.

Next: [04 — Leaky bucket](04-leaky-bucket.md).
