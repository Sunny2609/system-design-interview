# 07 — Sliding Window Counter (Weighted Two-Window Estimate)

## Why a hybrid?

Fixed windows are memory efficient but have a sharp reset. Sliding logs eliminate that boundary problem using detailed history at a memory cost. Sliding window counter stores the current and previous aligned counters and estimates overlap, reducing boundary bursts while using O(1) state per scope. It is not exact.

## Core example

Window W=60 seconds, limit L=7. Previous window (10:00–10:01) has 5 accepted requests. Current (10:01–10:02) has 3. Time now 10:01:18. The rolling interval is 10:00:18 to 10:01:18.

```mermaid
flowchart LR
    subgraph P["Previous window · 60 seconds · count 5"]
      A["First 18s<br/>outside"] --> B["Last 42s<br/>70% overlap"]
    end
    subgraph N["Current window · 60 seconds · count 3"]
      C["Elapsed 18s<br/>all 3 accepted here"] --> D["Future 42s"]
    end
    B --> C
    B -.-> E["Rolling window estimate"]
    C -.-> E
```

Let e be seconds elapsed in current window, P previous count, C current count:

    f = e / W
    weight = 1 - f
    E = C + P × weight

Calculation: 18/60 = 0.3; weight = 0.7; E = 3 + 5×0.7 = 6.5.

Do **not** multiply current count by 30%. All current requests received so far belong to the rolling window. We don't know what portion of previous requests are in its last 42 seconds; multiplication estimates it.

## Rounding and admission

Two reasonable but different policies:
- Floor before admission: allow if floor(E) < L. At 6.5, floor=6; one request is admitted, resulting estimate 7.5. This matches the illustrative convention studied earlier.
- Unrounded projected estimate: allow if E+cost ≤ L. At 6.5 with cost=1, reject. This is the default in the supplied lab; an option reproduces the floor policy.

Neither policy provides a strict actual rolling guarantee because previous request distribution is unknown.

## Decay and window rotation

If P=100, C=0, elapsed 0, 15, 30, 45, 59 seconds respectively estimates 100, 75, 50, 25, 1.67. At the next aligned boundary, prior current becomes previous; current resets to zero. A gap of two or more windows means both relevant counters may start at zero.

```mermaid
flowchart TD
    A["Read current window ID"] --> B{"Same as stored?"}
    B -->|Yes| D["Use stored P and C"]
    B -->|Advanced one window| C["P = old C; C = 0"]
    B -->|Skipped ≥2 windows| F["P = 0; C = 0"]
    C --> E["Calculate overlap"]
    F --> E
    D --> E
    E --> G{"Projected estimate ≤ limit?"}
    G -->|Yes| H["Increment C atomically"]
    G -->|No| I["Reject"]
```

## Accuracy limitation

Previous window contains 100 requests. Half overlaps the rolling window. Estimate previous contribution = 50.
- Uniformly distributed: actual contribution could be about 50.
- All requests in first half: actual contribution 0. Overestimate by 50; legitimate calls may be rejected.
- All requests in last half: actual contribution 100. Underestimate by 50; extra work may reach backend.

These are intentionally extreme cases. Approximation quality depends on traffic distribution. Use finer subwindows or exact log when needed; more buckets consume more state.

## Python and Redis

```python
elapsed = now % window
weight = 1 - elapsed / window
estimate = current + previous * weight
allowed = estimate + 1 <= limit
```

The code alone does not manage counters. Full [local model](labs/python/limiters.py) handles rotation and locking. [Redis Lua script](labs/redis/sliding_counter.lua) stores a window ID plus two counts in a single hash, uses server time, rotates and updates atomically. A two-string-key alternative uses consistent window IDs and the same Redis Cluster hash tag for both keys.

TTL must preserve previous state into the next interval; approximately 2W is conservative from last update. TTL of W from first insertion can delete a counter too early. If using window-specific keys, set expiry after the end of the following window; if fast-expiring a single state key, avoid resetting newer state accidentally. O(1) time and O(1) state.

## SRE follow-ups

- Clock skew shifts window ID and overlap; use synchronized clocks or store authority time and handle backward movement explicitly.
- Policy changes from fixed to sliding have different semantics: migration may temporarily over/under-admit.
- Redis hot keys are not solved merely by adding shards; a single key stays on one shard.
- Watch expected-vs-observed rejection patterns; use sampled exact logs offline to evaluate approximation errors without putting user IDs into metric labels.

**30-second answer:** “I maintain previous and current counters and weight the previous count by overlap with the rolling interval. This avoids a hard boundary reset using constant state, but it assumes a distribution of arrivals and cannot guarantee exact rolling enforcement.”


---

# Deep dive — sliding-window mathematics, approximation error and production implementation

## 1. Combine two counters by deriving the weights

We want the memory advantage of fixed counters with a rolling-looking decision. Instead of retaining each request, retain the previous aligned count P and the current aligned count C. Let W be 60 seconds. If current time is 18 seconds into the new window, a rolling interval of length W consists of all elapsed seconds of the current interval, plus W−18=42 seconds of the previous interval.

```text
Previous aligned window          Current aligned window
|-----------------------------|-----------------------------|
0                            60                            120
         ^ interval starts              ^ now = 78
         18                              78

Previous overlap = 60 - 18 = 42 seconds
Current overlap  = 78 - 60 = 18 seconds
Total overlap    = 60 seconds
```

The exact number of earlier events in those 42 seconds is unknown. If we approximate previous arrivals as uniformly distributed, the fraction expected in the overlap is 42/60 = 0.70. Thus P × 0.70 is our estimated previous contribution. All current requests have been accepted after the beginning of the current interval, and all those events are within the rolling window. They are counted in full, so:

```text
elapsed   = now % W
weight    = (W - elapsed) / W
estimated = current + previous * weight
```

This derivation is important. A common error is multiplying current count by elapsed/ W too. There is no need to estimate current contribution: the counter already contains only calls in those elapsed seconds. Multiplying again discards known valid requests.

## 2. Follow actual decisions under two rounding policies

Assume L=7, W=60; five calls admitted in the previous window and three already in the current window at t=78. Estimate = 3+5×42/60=6.5.

Policy A floors the usage estimate before admission. floor(6.5)=6, less than 7, so it allows the next call, leading to current=4 and estimated usage=7.5. Policy B compares the projected *unrounded* estimate. 6.5+1=7.5>7, so it denies. Both are well-defined approximations. Policy B is conservative relative to the estimated count; it still cannot guarantee strict actual rolling behavior.

Let's hold P=5, C=3 without new admitted calls and inspect the next decision as time progresses.

| Elapsed e | Previous weight | Estimated prior contribution | Total E | Projected E+1 | Projected policy |
|---:|---:|---:|---:|---:|---|
| 0 | 1 | 5 | 8 | 9 | deny |
| 12 | 0.8 | 4 | 7 | 8 | deny |
| 18 | 0.7 | 3.5 | 6.5 | 7.5 | deny |
| 24 | 0.6 | 3 | 6 | 7 | allow |
| 36 | 0.4 | 2 | 5 | 6 | allow |
| 48 | 0.2 | 1 | 4 | 5 | allow |
| 59 | 1/60 | 0.08333 | 3.08333 | 4.08333 | allow |

These are isolated snapshots with C held fixed. An actual admitted call at e=24 increments C, so future estimates must include it. This is why the table illustrates the formula rather than an execution trace with all listed calls attempted.

A projected policy may estimate the earliest time for cost c using:
```text
C + P * (1 - e/W) + c <= L
when P > 0:
e >= W * (1 - (L - C - c)/P)
```
If the threshold lies beyond W, wait for rotation and recompute. If P=0, the current count cannot decay within the aligned window. Do not return an exact Retry-After from this formula if multiple policies may bind, if the next-window state changes, or if time semantics are uncertain. State what the hint means for the approximation.

## 3. Construct underestimation and overestimation counterexamples

At e=30 seconds, previous count P=100 and current count C=0. Estimated previous contribution is 50. Consider two histories that have the identical saved counters:

- History early: all 100 previous calls arrived at e.g. t=0.1. At current time t=90, rolling interval starts at 30; none of those calls belong. Exact rolling count is 0, estimate 50. A conforming new call can be rejected earlier than necessary.
- History late: all 100 previous calls arrived at t=59.9. At t=90, all 100 are still inside the rolling interval. Exact rolling count is 100, estimate 50. If L=100, projected admission can permit 50 new calls in this snapshot even though an exact rolling log would permit none.

These two histories have the same state in a two-counter algorithm. No rearrangement of those two numbers can know which history occurred. This is the information-loss trade-off. If the previous count is P and overlap weight w, the real contribution can be any integer from 0 to P depending on timestamps. Estimate wP is a model. Potential underestimation in the extreme is (1−w)P and overestimation is wP. Observed errors may be far smaller under smooth traffic, but coordinated bursts invalidate the uniform-arrival approximation.

How could we improve without storing every timestamp? Maintain smaller time bins, for example 10 bins of 6 seconds for a 60-second horizon, plus whichever partially overlapped bin is needed for your convention. Count complete bins exactly and estimate or bound the partial bin. The uncertainty concentrates in the partially included bin rather than a full minute. Memory increases from constant two counters to O(number of retained bins), update and read costs may increase, and bin boundaries still matter. If the contract is hard rolling correctness and no over-admission is acceptable, use exact event history or a deliberately conservative scheme with understood false rejections.

## 4. Window rotation and missed windows

The state hash must include the window identifier, not just two counts. Suppose at t=59.9 the state is id=0, previous=0, current=5. At t=60.0 a new request maps to id=1; rotate previous=5, current=0. At t=120.0, if the last request was in window 0 and no request occurred in window 1, the difference is two windows: neither old counter is relevant, so both are zero. Rotating old current into previous when a window has been skipped would overcount expired traffic.

```mermaid
flowchart TD
    R["Read stored ID, P, C"] --> I["Compute ID from authoritative current time"]
    I --> C{"Compare IDs"}
    C -->|"same"| U["Use P and C"]
    C -->|"advanced by 1"| N["P = old C; C = 0"]
    C -->|"advanced by 2+"| Z["P = 0; C = 0"]
    C -->|"clock moved back"| X["Defined error or safe clock policy"]
    U --> M["Calculate weighted usage"]
    N --> M
    Z --> M
    M --> D{"projected usage ≤ limit?"}
    D -->|Yes| A["Increment C"]
    D -->|No| B["Leave C unchanged"]
    A --> S["Save state + safe TTL"]
    B --> S
```

Retain each aligned window's count until it no longer contributes as a previous window. At W=60, window id 100 can contribute throughout window 101. A naïve TTL of 60 seconds from its creation near the beginning of window 100 can delete it just as window 101 begins. Using per-window keys with expiration at the end of the following window, or a single hash with sufficiently conservative idle retention such as 2W from update, avoids that specific error. Do not reset both counters solely because a pod restarted.

## 5. Integer cross-multiplication in Redis

For the projected policy, compare the estimated usage including the new call to L. Rather than rounding a fractional Redis/Lua return and subsequently comparing it, multiply both sides by W:

```text
(C + cost) * W + P * (W - elapsed) <= L * W
```

For e=18, C=3, P=5, cost=1, W=60, L=7:
left = 4×60 + 5×42 = 450; right = 420; deny.
For e=24, left = 4×60 + 5×36 = 420; exactly equal so allow.

The script labs/redis/sliding_counter.lua uses integer-valued millisecond arithmetic and a guarded range for the multiplication to reduce rounding ambiguity. Lua numerical representation has precision limits, so cap input range and test extreme values. The script stores id, previous, current and last timestamp in a hash. All reads and writes occur together on the authority. It returns the post-decision estimate as a decimal string for human inspection. The original floor policy is available in the Python model for comparison, while the Lua script implements projected comparison. This is an intentional choice, not an unnoticed inconsistency.

## 6. Capacity example, fully derived

Suppose active scope count is 100,000 and each scope has an average 50 accepted calls in the last minute. This represents around 5M live event entries. At 100 effective bytes/entry, a log would use 500MB *of event storage* plus applicable key overhead. If we assume two counter records per scope at 100B each, then 100,000×2×100=20MB. The ratio for these assumptions is 25×. If one hash stores id, P and C (and optional timestamp), actual memory differs from a model with two separately named keys. Measure representative hashes and sets using MEMORY USAGE and aggregate occupancy. Always distinguish bytes, KB, MB and GiB and account for replication.

For the earlier worst-case example, one million scopes each storing 100 records equals 100M entries, at 100B ≈10GB. Two records each at 100B gives 200MB. This is a hypothetical storage envelope. If all one million scopes really produced 100 admissions in sixty seconds, accepted throughput averages 1.67M RPS, unlike a 50k-RPS regional exercise. Keep those scenarios separate.

## 7. Senior SRE troubleshooting and answer

After a policy deployment, the dashboard shows conforming users receive 429 even with low observed traffic. Compare the previous/current counters, effective rule version, current window ID, timestamp source and expected overlap. Then replay the same sampled trace with a timestamp log and the stated approximation. Look especially for previous count carried across skipped windows, milliseconds mixed with seconds, rounding-policy changes, or TTL that resets state prematurely. If the observed discrepancy is inherent to estimated semantics, discuss the appropriate tolerance with product owners. If an implementation mistake changed the contract, roll back and test the transition.

**Interview response:** “The two-counter model replaces timestamp history with constant-size state. I calculate C+P(1−e/W) by deriving the overlap. It reduces memory but does not know the previous events' distribution. I state whether I floor or compare projected estimated usage. I rotate state correctly over idle gaps, preserve relevant counts until the next window finishes, and execute the entire transition atomically. For a strict rolling contract, I choose an exact log or another mechanism that can prove its bound.”

Next: [08 — Algorithm selection](08-algorithm-selection.md).
