# 05 — Fixed Window Counter

## Concept

Divide time into aligned W-second windows. Maintain one counter per identity and policy for the current window. Allow a request if admitting it keeps the count within the limit L. A new aligned window starts with a new counter.

```mermaid
flowchart LR
   A["10:00:00–10:00:59<br/>Window A, limit 5"] --> B["10:01:00–10:01:59<br/>Window B, limit 5"]
   B --> C["10:02:00–10:02:59<br/>Window C, limit 5"]
```

## Rules and math

    window_id = floor(unix_timestamp / W)
    key = (rule_id, identity, window_id)

Use half-open time windows [start, end); 10:01:00 belongs to the next window. Store an accepted request count (alternative policies count attempts including denied requests). Increment atomically when admitted. Expire keys after they no longer affect decisions. For a fixed minute, expiry can be aligned to the window end, with margin if clocks differ; the key name already prevents stale windows from being used.

| Time | Counter before → after | Decision |
|---|---|---|
| 10:00:05 | 0 → 1 | Allow |
| 10:00:10 | 1 → 2 | Allow |
| 10:00:20 | 2 → 3 | Allow |
| 10:00:30 | 3 → 4 | Allow |
| 10:00:40 | 4 → 5 | Allow |
| 10:00:45 | 5 → 5 | Reject |
| 10:01:00 | 0 → 1 (new key) | Allow |

## Fundamental weakness: boundary burst

Take a 5/min quota with five requests arriving at 10:00:59.900, then five at 10:01:00.100.

```mermaid
flowchart LR
    A["Window A<br/>5 admitted just before boundary"] --> X["10:01:00<br/>counter resets"]
    X --> B["Window B<br/>5 admitted just after boundary"]
    A -.-> W["One 200 ms interval<br/>10 admissions"]
    B -.-> W
```

Each aligned minute has at most 5 admitted requests. Nevertheless, 10 are admitted in around 200 ms. Any rolling W-length interval can overlap two aligned windows, so up to 2L requests are possible. This is **not** a bug if the contract is explicitly an aligned quota. It is a mismatch if the requirement is a strict rolling quota.

## Basic Python

```python
window = int(now // 60)
key = (user_id, window)
count = counters.get(key, 0)
if count < 5:
    counters[key] = count + 1
    allowed = True
else:
    allowed = False
```

The dictionary demonstrates the idea, not a production store. Clean old windows and synchronize concurrent checks. [Python lab](labs/python/limiters.py) keeps just the current window for one scope.

## Redis and race condition

```text
rl:{tenant-user-rule}:fixed:100 = 5
rl:{tenant-user-rule}:fixed:101 = 1
```

INCR is atomic, but separate GET → comparison → INCR is not collectively atomic. If three workers observe 4 when limit=5, they might all admit. Use [atomic Redis script](labs/redis/fixed_window.lua); its check, increment and aligned expiration are in one script. The lab script stores window ID and count in a single hash and derives both from Redis server time; the string-per-window model above is an alternative. A simple INCR-then-check variant can also enforce admission, but denied attempts increase the counter and header behavior needs care.

```mermaid
sequenceDiagram
    participant A as Pod A
    participant B as Pod B
    participant R as Redis
    A->>R: GET = 4
    B->>R: GET = 4
    A->>R: INCR → 5
    B->>R: INCR → 6
    Note over A,B: Both made the allow decision from 4
```

## Trade-offs and SRE operations

O(1) time and O(1) active state per scope with cleanup. Ideal for aligned daily/monthly quotas, inexpensive broad guards and simple implementations. Not suitable if precise rolling admission is mandatory. Does not smooth traffic; L requests may all be admitted at the same instant. Monitor boundary 429 patterns, latency, Redis counters/expiry, and downstream saturation. A separate per-second cap may reduce bursts but does not magically enforce a strict rolling-minute limit.

**Interview answer:** “Fixed window uses a counter for each aligned interval. It is cheap but permits a double burst across adjacent windows. If the requirement means any rolling minute, I would use a sliding log or an acceptable approximation.”

Next: [06 — Sliding window log](06-sliding-window-log.md).
