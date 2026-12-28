# 06 — Sliding Window Log

## Goal

Guarantee no more than L accepted attempts in any rolling W-second interval during correct, uninterrupted enforcement. Instead of one aggregate counter, retain each accepted timestamp. At time t, the relevant rolling interval is (t−W, t]. This guide uses **accepted attempts only**, not rejected ones.

```mermaid
flowchart TD
    A["Incoming request at time t"] --> B["Remove timestamps ≤ t - W"]
    B --> C["Count remaining timestamps"]
    C --> D{"Count < L?"}
    D -->|Yes| E["Append unique request timestamp<br/>admit"]
    D -->|No| F["Reject; oldest expiry is retry hint"]
```

## Worked example (L=3, W=60s)

| Arrival | Relevant stored times after cleanup | Decision | After decision |
|---|---|---|---|
| 10:00:01 | — | Allow | :01 |
| 10:00:20 | :01 | Allow | :01, :20 |
| 10:00:40 | :01, :20 | Allow | :01, :20, :40 |
| 10:00:50 | :01, :20, :40 | Reject | No insertion |
| 10:01:00 | :01, :20, :40 | Reject | No insertion |
| 10:01:01 | :20, :40 | Allow | :20, :40, 10:01:01 |

At 10:01:01 first accepted entry is exactly 60 seconds old and excluded by the chosen interval. There is no calendar-minute reset. The next slot becomes available when the oldest valid accepted entry expires. This is not a reservation; another request may consume it first.

```mermaid
flowchart LR
   P1["10:00:01<br/>Accepted"] --> P2["10:00:20<br/>Accepted"]
   P2 --> P3["10:00:40<br/>Accepted"]
   P3 --> R1["10:01:00<br/>Reject: 3 valid"]
   R1 --> R2["10:01:01<br/>Expire first, admit"]
```

## Redis representation

Sorted set key per scope; score is authoritative timestamp in milliseconds, member is unique admission-attempt ID (not necessarily the business idempotency key). Identical timestamps can occur; using just the timestamp as member would overwrite events and undercount. A duplicate delivery of the same admission RPC is a separate concern; define deduplication/ambiguous retry semantics.

```redis
ZADD rl:demo 1000 req-001
ZADD rl:demo 1020 req-002
ZADD rl:demo 1060 req-003
ZREMRANGEBYSCORE rl:demo -inf 1020
ZCARD rl:demo
```

The example uses abstract time values only; a 40-unit window at 1060 expires scores ≤1020. In production use consistent units and a trusted clock. [Atomic Lua example](labs/redis/sliding_log.lua) prunes, counts, admits and sets TTL together. TTL is renewed on accepted events for at least W; denial need not prolong a key. Avoid reading from stale replicas for authoritative checks.

## Python implementation

```python
from collections import deque
log = deque()

def allow(now):
    while log and log[0] <= now - 60:
        log.popleft()
    if len(log) >= 3:
        return False
    log.append(now)
    return True
```

Assumes monotonic request arrival times; deque holds timestamps in order. Per request amortized O(1) locally (each timestamp inserted and removed once); worst-case one request cleans O(L) entries. In Redis sorted sets insertion O(log N), count O(1), pruning O(log N + M) where M removed entries, N existing entries. Memory O(L) for accepted-only storage at a single scope under the enforced limit. Storing denied attempts could grow without that bound.

## Failure considerations

- Key eviction or primary state loss erases recent history and weakens quota correctness.
- Timestamp collisions, unit mismatches, clock skew, and partial operations can cause false admission/rejection.
- A large pruning batch or hot key can increase state-store P99.
- Logs are costly at high quotas and many active identities.
- Strict rolling quota still allows L requests to arrive together after idle; use a concurrency limit if burst costs are high.

**Why choose it?** Exact rolling accounting for sensitive/security quotas when bounded memory fits. **Why avoid it for a broad high-volume approximate quota?** It retains a record per accepted request rather than aggregated counts.


---

# Deep dive — exact rolling accounting: timeline, sorted sets and invariants

## 1. What “sliding” means mathematically

Unlike an aligned minute, a rolling-minute policy means that at an arbitrary time t the limiter counts the admitted attempts during the previous W seconds. Here the interval is (t−W,t], open on the left and closed on the right. An event at t−W exactly has expired; an event at t exactly belongs to the active interval. Under a fixed healthy clock and complete retained state, the acceptance condition for unit-cost calls is the number of still-valid accepted requests plus one must be ≤ L.

Imagine a window of sixty seconds drawn on a timeline. As time moves by one second, the whole range moves one second. It does not jump sixty seconds at a time. Instead of a single aligned counter, this algorithm retains individual timestamps in the window. A new call moves the cutoff and makes older timestamps irrelevant. We can delete them on demand.

## 2. Worked trace using non-round timestamps

Choose limit L=4 and W=60 seconds. Store only *accepted* attempts for this exercise.

| New attempt time | Expiry cutoff t−60 | Active accepted timestamps before decision (after prune) | Decision | Active log after |
|---:|---:|---|---|---|
| 1 | −59 | [] | allow | [1] |
| 4 | −56 | [1] | allow | [1,4] |
| 40 | −20 | [1,4] | allow | [1,4,40] |
| 59 | −1 | [1,4,40] | allow | [1,4,40,59] |
| 60 | 0 | [1,4,40,59] | deny | unchanged |
| 61 | 1 | [4,40,59] | allow | [4,40,59,61] |
| 63 | 3 | [4,40,59,61] | deny | unchanged |
| 64 | 4 | [40,59,61] | allow | [40,59,61,64] |
| 100 | 40 | [59,61,64] | allow | [59,61,64,100] |

At t=60 the aligned minute changed, but all four previous calls remain valid. A fixed counter would reset and permit a call. At t=61 event 1 is just old enough to leave our interval, permitting exactly one new call. At t=63 the oldest active event is 4; next possible slot is at 64 if no one else uses it. At t=100 event 40 expires.

Notice that denied events were not appended. The current log has at most L entries in this accepted-only model. Some abuse policies intentionally count attempts, including denied ones, which changes state size and semantics. If you log an attacker's unlimited denied requests, the state store can grow in proportion to attack volume. Define whether lockout should extend after denied attempts and choose a bounded representation for that policy.

```mermaid
flowchart LR
    A["t=60: cutoff 0<br/>1,4,40,59 remain"] --> B["deny; 4 active"]
    B --> C["t=61: cutoff 1<br/>remove 1"]
    C --> D["allow 61<br/>4,40,59,61"]
    D --> E["t=64: remove 4<br/>admit 64"]
```

## 3. Why Redis Sorted Set (ZSET)?

The storage operations needed are: remove every event whose timestamp is ≤ cutoff, count active events, add a new event, and find the earliest relevant expiry. A Redis sorted set stores unique members ordered by numerical scores. Use the timestamp as score and a unique admission event ID as member. Multiple events can have the same score; uniqueness is by member. If the member itself is only the timestamp, calls arriving in the same millisecond can replace one another and be undercounted.

For example, in a lab namespace:

```redis
ZADD rl:lab:log 1000 req-A
ZADD rl:lab:log 1000 req-B
ZADD rl:lab:log 25000 req-C
ZRANGE rl:lab:log 0 -1 WITHSCORES
ZCARD rl:lab:log
```

Both A and B are distinct events, so the count is three. At t=61,000ms with W=60,000ms, cutoff is 1000ms. The correct pruning command for our left-open convention is:

```redis
ZREMRANGEBYSCORE rl:lab:log -inf 1000
ZCARD rl:lab:log
```

It removes both A and B. Only C remains. Use a dedicated disposable lab key for demonstration. A production limiter cannot execute prune/count/add as separate independent client commands: another client can interleave during the decision.

## 4. Atomic script walkthrough and timing

The included script in labs/redis/sliding_log.lua accepts a key, integer limit, window in milliseconds, and unique attempt ID. Redis calls TIME, converts seconds and microseconds to milliseconds, and uses its primary's current time to derive the cutoff. It detects an obvious backwards-clock situation by comparing now to newest accepted event. It prunes expired entries, counts the set and rejects duplicate active member IDs as an ambiguous outcome. If there is available capacity it adds the member and sets PEXPIRE to W. A denied request need not refresh expiry because the stored events can naturally age out. This keeps retention bounded.

Redis commands executed by one script run atomically relative to other commands at that primary. A script that errors after doing a write does not automatically undo that write; be careful with validation and mutation order. In this case an error after pruning expired entries does not restore expired state, which is acceptable under the chosen interval. It is not a general distributed transaction.

If the limit has been reduced from L=10 to L=4, with n=7 active accepted events, the earliest possible next admission requires at least four active events to expire (7→3). The relevant sorted-set rank is n−L=3 in zero-based indexing. Taking the expiry of only the first event would be misleading. The provided script calculates that rank's expiry. With a unit-cost policy, retry time = max(0, selected_timestamp+W−now). Again this is a hint, not a reservation.

## 5. Complexity and the memory cost in operational terms

Locally, with timestamps supplied in nondecreasing order, a deque offers O(1) append and O(1) removal per expired event. Pruning m events in one call costs O(m), but each accepted event is appended and removed once, giving amortized constant work per event. In Redis, sorted-set insertion costs O(log N) in the general representation, and range removal costs O(log N + M) for M removed entries. Counting via ZCARD is O(1). Some small sorted sets use compact representations; actual time and bytes depend on encoding and member sizes. Benchmark the commands on realistic keys rather than assuming a particular internal encoding.

Memory is proportional to retained individual events under accepted-only accounting. With 200,000 active scopes, each averaging 30 accepted events in the last minute, we maintain 6,000,000 event records. If the measured *effective* per-entry cost were 96 bytes (separate from per-key overhead), event storage alone would be 576 MB decimal. Add per-key overhead, buffers and headroom. If 10% of scopes have 500 events each because their policy tier is higher, a single average occupancy assumption may conceal skew. Size from tier-specific distribution and peak occupancy.

There is also a pruning-latency risk. After an inactive period before TTL expiry, one request may trigger removal of many entries. Even in a script that uses efficient range removal, a huge set can take time and block other Redis work while the script executes. Bound policy limits, member sizes and active cardinality, inspect p99 script latency and test mass expiry patterns. For security routes with small strict quotas this memory cost is often modest relative to the correctness benefits.

## 6. Prove the normal-operation invariant

Suppose before an attempted admission the sorted set contains exactly the accepted timestamps in the chosen interval. The script removes timestamps outside it. If the number of survivors is ≥L, it does not admit. If survivors <L, adding a single event produces at most L records. By induction, with accurate monotonic time, complete retained state, unique attempt IDs, and serialization, every accepted history satisfies the rolling bound.

What invalidates the proof?
- Two requests read the same pre-admission log and both append without serialized checks.
- An event is overwritten because its member ID is not unique.
- Redis deletes or loses relevant state before the event reaches its natural expiry.
- A policy boundary or key change resets usage.
- Time jumps forward, pruning events that should remain; time moves backwards and previously pruned events cannot be restored.
- The caller exceeds policy by bypassing the decision layer.

This is why “exact” must be tied to an enforcement model. Exact algorithmic logic cannot compensate for missing data after asynchronous failover.

## 7. Production debugging example

A login policy is supposed to permit three attempts in sixty seconds. A synthetic authenticated test with unique IDs sees six admits over five seconds across three gateway replicas. Start by checking whether each request maps to the same descriptor and hits the same Redis primary. Inspect a sampled key's cardinality after each synthetic request. Validate time units and whether sorted-set members are unique (a proxy may accidentally reuse request ID on several distinct admissions). Trace atomic script versus separated commands, and inspect any state resets or evictions during the test. If this is a real sensitive route with possible over-admission, temporarily tighten or fail closed under incident control while a validated fix is rolled out. Verify an alternating-pod concurrency test and both exact expiry boundaries. No production keys should be deleted to “reset and see”.

**Senior answer:** “I use a sorted set for strict rolling quotas when bounded state is affordable. I store each accepted event with a unique member and an authoritative timestamp. The atomic operation prunes, counts and inserts. The exactness proof assumes complete state and one serialized authority, so I explicitly consider replication loss and eviction. If the policy has small limits, such as an account attempt guard, this cost can be a good trade-off.”

Next: [07 — Sliding window counter](07-sliding-window-counter.md).
