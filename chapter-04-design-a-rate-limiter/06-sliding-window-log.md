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

Next: [07 — Sliding window counter](07-sliding-window-counter.md).
