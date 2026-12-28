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


---

# Deep dive — calendar windows, Redis keys, and correctness at boundaries

## 1. Define the exact time interval

A fixed window begins at an aligned boundary. Let the time source be Unix seconds and W=60 seconds. If t=125 seconds, floor(125/60)=2. Window 2 covers [120,180). At t=179.999 the call is still in window 2. At exactly t=180 it belongs to window 3. Each aligned window has a distinct count, independent of the previous one.

An aligned window differs from a TTL starting with the first user's request. Suppose first request at 10:00:45, W=60. An aligned policy resets at 10:01:00, whereas a first-request anchored bucket lasts until 10:01:45. Both are implementable, but they produce different client behavior and retry timestamps. If you use a per-window key and set its TTL to W from first use, that key can remain beyond its relevant window without affecting the next decision, provided the next decision uses a different key. If you rely on a single key and expiry to define the window, the same TTL determines the actual semantics. Do not conflate the two designs.

## 2. Simulate 5 calls per minute and the edge-of-window problem

| Time | Window ID | Count before | Allow? | Count after |
|---:|---:|---:|---|---:|
| 10.0 | 0 | 0 | yes | 1 |
| 20.0 | 0 | 1 | yes | 2 |
| 35.0 | 0 | 2 | yes | 3 |
| 40.0 | 0 | 3 | yes | 4 |
| 59.9 | 0 | 4 | yes | 5 |
| 59.95 | 0 | 5 | no | 5 |
| 60.0 | 1 | 0 | yes | 1 |
| 60.1 | 1 | 1 | yes | 2 |

For accepted-only counting, denial leaves the counter unchanged. Now consider a more extreme pattern: no calls in the preceding part of window 0, then all five at t=59.9; all five next calls at t=60.1. The counter for each individual aligned window meets the policy. Yet during an elapsed interval of 0.2 seconds ten calls were admitted.

```mermaid
flowchart LR
    A["Window 0<br/>0 ≤ t &lt; 60"] --> B["59.9s: 5 accepted"]
    B --> C["60.0s: reset boundary"]
    C --> D["60.1s: 5 accepted"]
    D --> E["10 admitted across 0.2 seconds"]
```

Why at most roughly twice L in a rolling interval of duration W? Any such interval overlaps at most two aligned windows in a nonzero-length way. Each can contain at most L admitted events under normal enforcement. This is a structural weakness, not a concurrency bug. Atomic Redis operations prevent excess within each aligned window but cannot fix the policy's boundary burst. If the requirement explicitly says aligned quota, the behavior is correct. If backend protection needs smoother arrival, use a separate burst guard or a different algorithm.

## 3. Local implementation with cleanup

The production model needs identity-keyed state. Start with a single user for simplicity:

```python
def allow(now, stored_window, count, limit=5, window=60):
    current = int(now // window)
    if current != stored_window:
        stored_window, count = current, 0
    if count >= limit:
        return False, stored_window, count
    return True, stored_window, count + 1
```

The function first derives the window ID. It rotates state when the window changes. The count comparison and increment must belong to the same state transition when threads or replicas share the quota. In the supplied Python model a lock serializes single-process calls. With many identities, map stable descriptors to state records and remove inactive records. A process-level map alone is not the authority when traffic moves between pods.

## 4. Redis state layouts and their trade-offs

**Approach A — one string per window:** key rl:user9:read:window:2, value 4. At rollover use window:3. Old window keys expire automatically. INCR modifies one string atomically. If you increment every attempt and grant only when the returned count ≤L, concurrent calls cannot read the same old count and grant twice at that key. Rejected attempts continue increasing the count, which affects header semantics and may eventually risk counter bounds under extreme abuse. If you count only admitted requests, inspect/check/increment together via a script.

Setting expiry separately creates an issue. The following sequence is not sufficient for accepted-only accounting:

```text
GET counter
if counter < limit:
    INCR counter
    EXPIRE counter 60
    allow
```

Two readers can both see 4 and both allow a request when L=5. And a process crash between initialization and expiry may leave keys indefinitely. Combine the appropriate read/check/write and TTL in a script. If you use a per-window key, ensure every caller computes the same window using trusted time. Clock disagreement can split usage across two window keys around the boundary.

**Approach B — one hash per scope:** key rl:user9:read:fixed. Fields window_id and count. A script calls Redis TIME, derives the aligned window, rotates stored count when needed, checks the limit, then updates and sets safe TTL. This is the teaching script included in the repository. It keeps the state in one key and centralizes time on the primary. It still needs a defined response to clock regression and failover. Bound window durations to sensible implementation-supported values. Use stable policy IDs; a careless change in the key grants fresh quota.

```mermaid
sequenceDiagram
    participant A as Limiter A
    participant B as Limiter B
    participant R as Redis authority
    Note over A,R: Same identity; count=4, limit=5
    A->>R: EVAL atomic window check
    R->>R: read 4, admit, store 5
    R-->>A: allow, remaining 0
    B->>R: EVAL atomic window check
    R->>R: read 5, reject
    R-->>B: deny
```

## 5. Retry hint calculation

For aligned windows, next boundary time = (floor(t/W)+1)×W. Minimum wait assuming no other policy is binding equals boundary−t. At t=125.2, W=60 and quota exhausted, next boundary=180, wait=54.8 seconds. A delta-seconds Retry-After header should use a whole second, rounding up to 55. Clients may add jitter after the minimum delay, and another concurrent request may use capacity by the time retry occurs. Do not promise a reserved slot.

If two policies bind, one resets in 55 seconds and another resets in 120 seconds, the single-policy hint of 55 does not guarantee all policies will pass. Decide whether to return the maximum of known blocking-policy waits (when knowable), a best-effort estimate, or omit a misleading hint. Dynamic resource shedding cannot necessarily predict an exact recovery time.

## 6. Failure and load testing

Create four tests before deploying:
1. L simultaneous accepted calls and one denied call in the same fixed window.
2. Last representable timestamp before the boundary and exact timestamp at the boundary.
3. Ten concurrent callers when only one slot remains; exactly one may be allowed under healthy state.
4. Idle expiry and recreation: the counter must reset only when the policy says it can.

Add a traffic test concentrated at boundaries. Do not test solely uniformly spaced calls; the boundary defect appears only with concentrated arrivals. Also test what happens when policy count decreases mid-window, when an expiry command fails, and when a replica loses state. The difference between an aligned reset and an unexpected state loss should be visible in monitoring.

**Interview response:** “The fixed-window counter gives us constant-size state and a simple aligned budget. It is appropriate if the contract is defined per exact calendar interval. I use atomic updates and an expiry policy that preserves relevant state. Its boundary behavior can admit two adjacent windows' quotas within a very short interval, so I would choose another algorithm for exact rolling fairness or apply a distinct protective burst cap.”

Next: [06 — Sliding window log](06-sliding-window-log.md).
