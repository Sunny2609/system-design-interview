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

Next: [08 — Algorithm selection](08-algorithm-selection.md).
