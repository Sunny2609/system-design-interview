# 10 — Redis, State Model, TTL and Atomicity

## Why Redis for this use case?

Frequent short-lived quota operations need low latency, shared visibility, state expiry and atomic transitions. Redis is often suitable because native strings, hashes and sorted sets support these operations. A relational database can enforce transactions and durable state but may cost more for high-frequency ephemeral updates. Benchmark; disk-backed stores are not automatically incapable, and Redis is not inherently reliable simply because it is fast.

| Algorithm | Typical Redis state |
|---|---|
| Token bucket | Hash: balance + last timestamp |
| Fixed window | Integer string per scope/window or hash with window ID + count |
| Sliding log | Sorted set of unique request events, timestamp score |
| Sliding counter | Hash: window ID + current + previous |
| Queue-based leaky | Bounded queue and coordinated worker schedule (not just a counter) |

Redis key example: rl:{tenantA:userHash:balance}:fixed:12345. Braces may serve as a Redis Cluster hash tag when operations need co-located keys. A hash tag deliberately placing everyone in the same slot can create a hotspot. Never put raw tokens or credentials in keys.

## Learn the commands

```bash
redis-cli SET rl:demo 0 EX 60
redis-cli INCR rl:demo
redis-cli GET rl:demo
redis-cli TTL rl:demo
redis-cli EXPIRE rl:demo 60
redis-cli MEMORY USAGE rl:demo
```

TTL in seconds: nonnegative means remaining time, -1 means existing key has no expiry, -2 means missing key. Commands above are manual local demonstrations, not a safe sequence for the live limiter. A separately called EXPIRE can be skipped if the caller crashes after INCR, leaving an unintended key. Refreshing TTL on every attempt can transform intended fixed-window semantics if key expiry defines the window.

## Race condition example

Limit 5, state 4. Three pods read 4 concurrently, all allow and increment. Final count 7.

```mermaid
sequenceDiagram
  participant A as Pod A
  participant B as Pod B
  participant R as Redis
  A->>R: GET count → 4
  B->>R: GET count → 4
  A->>R: INCR → 5
  B->>R: INCR → 6
  Note over A,B: Both accepted based on stale read
```

Atomicity means a complete decision transition executes without interleaving from competing commands on that Redis primary. Lua or an appropriately designed transaction can enforce it. MULTI/EXEC groups commands but does not alone make a prior external GET-and-branch safe; WATCH with retry is another choice. Lua scripts should be short and bounded because their execution blocks other commands on that server. Atomic scripts do not automatically roll back already executed writes on a later runtime error, so validate arguments before mutations.

```mermaid
sequenceDiagram
  participant A as Limiter A
  participant B as Limiter B
  participant R as Redis primary
  A->>R: Script: read 4, admit, store 5
  R-->>A: Allow
  B->>R: Script: read 5, deny
  R-->>B: Deny
  Note over R: No other command interleaves in one script
```

See [Redis lab](labs/README.md) for Lua examples. For fixed window an alternative INCR-and-check policy counts denied calls but avoids over-admission with consistent keying; still solve expiry atomically. Multi-key scripts in a cluster need keys in the same slot; atomicity across shards is a separate design issue.

## Expiry choices

| State | Retain until |
|---|---|
| Fixed per-window | End of relevant aligned interval (plus margin if needed) |
| Sliding log | At least W after last accepted entry |
| Two-window counter | Previous counter no longer affects current, typically up to 2W |
| Token bucket | Natural full-refill time or longer, respecting initial-balance policy |

Deleting state prematurely grants fresh allowance or discards needed history. Failure to expire keys grows memory. Eviction due to pressure is different from intended expiry; both remove state but only expiry should preserve quota semantics.

## Operational guardrails

Use a dedicated logical service or appropriately isolated cluster, network restrictions, TLS/authentication where supported, least-privileged credentials and timeouts. Avoid raw PII in keys/logs. No unbounded per-request scans. Monitor evictions, capacity, connections, command/script latency, hot keys, and failover lag. A noeviction policy can avoid silent counter eviction but might reject writes on capacity exhaustion; handle errors with the defined policy.

```bash
# Read-only diagnostics for a controlled environment
redis-cli INFO memory
redis-cli INFO stats
redis-cli INFO clients
redis-cli SLOWLOG GET 10
redis-cli LATENCY LATEST
redis-cli MEMORY USAGE 'rl:demo'
redis-cli TTL 'rl:demo'
redis-cli --scan --pattern 'rl:demo*'
```

Avoid KEYS * or full scans during an incident; even SCAN requires rate/budget control and may need per-shard handling.

## Ambiguous execution

Client sends script, Redis updates, network reply is lost. Retrying blindly can charge twice. If duplicate accounting is unacceptable, design request-identity deduplication with bounded expiry and atomicity, or treat timeouts as unknown and use conservative fallback. Business idempotency and limiter admission idempotency are separate. Local locking cannot prevent races across pods. Failover/replication and multi-region consistency will be explored next session.


---

# Deep dive — shared mutable state, atomicity and bounded correctness

## 1. Start with the race, not with a command name

A gateway fleet has four pods and a user is allowed five calls per aligned minute. If each pod tracks its own local counter, the user can potentially be admitted twenty times in that aligned minute. Sticky sessions are not a reliable quota fix: it can change during scaling, failures, or balancing, and it does not handle all identity scopes well. Moving mutable state into a shared store removes the independent-budget defect.

But a shared store does not automatically remove a read-check-update race. At request A and B with one remaining slot, both may issue GET independently and see 4. Both decide in their local process that 4<5. Each increments. Redis INCR itself is atomic, so the counter becomes six, but the two local grant decisions already happened. The error is in the compound transition. To enforce a single invariant the check and mutation need to be serialized together at the state authority.

```mermaid
sequenceDiagram
    participant A as Pod A
    participant R as Redis
    participant B as Pod B
    A->>R: GET
    R-->>A: 4
    B->>R: GET
    R-->>B: 4
    A->>A: decide allow
    B->>B: decide allow
    A->>R: INCR
    R-->>A: 5
    B->>R: INCR
    R-->>B: 6
    Note over A,B: Both admitted; one too many
```

An INCR-only design can fix this for an attempts-counting counter by making the returned incremented count the decision: grant if count≤L; deny otherwise. Rejected attempts consume an increment and the result counts *attempts*, including rejected ones. This differs from a policy that counts accepted calls only. It still requires correct expiry initialization and handling. Algorithms with refill, prune, two-counter weighting or multi-field state generally need a compound atomic transition.

## 2. Compare transaction mechanisms

| Mechanism | Useful for | Pitfall |
|---|---|---|
| Atomic standalone command | Simple increment, set with expiration | No implicit atomicity across multiple round trips |
| Pipeline | Reduced RTT for several commands | Pipeline alone does not give conditional check/update isolation |
| MULTI/EXEC | Group commands without interleaving | A GET performed before the transaction may still be stale |
| WATCH + MULTI/EXEC | Optimistic conditional update | Conflict aborts; repeated retries under hot key increase load |
| Lua script (EVAL/EVALSHA) | Execute read/check/write server-side | Blocking while script runs; validate before mutation; no rollback guarantee |
| Local application lock | Thread safety inside process | Cannot serialize independent replicas |

Redis script atomicity means other commands do not interleave on that Redis server while the script executes. It does not mean the write is replicated synchronously to every possible future authority. It does not imply exactly-once effects across network timeouts. If a Lua script mutates state and then encounters a runtime error, preceding effects can remain. Validate policy bounds, data types and arguments before writes where possible.

For scripts, production clients often use cached script SHA and evaluate by hash to avoid transmitting the entire script on each request. Handle a missing cached script through a controlled reload/fallback, when execution is known not to have occurred. A script transport timeout is different: it may already have executed. Treat that as unknown and avoid uncontrolled repeat. A script cache can be cleared; a deployment/failover may require reload. Maintain script version and argument compatibility alongside state schema.

## 3. Key layout in a real service

Design readable, scoped, bounded keys. A possible convention is:
```text
rl:v1:{t3:u17:balance}:counter
rl:v1:{t3:u17:login}:log
rl:v1:{t3:catalog}:bucket
```
The stable prefix supports targeted inspection and namespace isolation. The hash tag between braces is useful when related keys need to be in the same Redis Cluster slot. If all keys use the same tag, that destroys sharding. If policies must atomically update multiple keys, those keys generally must be co-located for a cluster single-shard script. Co-locating each user with a global key is not scalable when many users are on different shards. For today's design, use single-key atomic state and define how independent policies consume quota; deeper cross-key consistency belongs to the distributed follow-up.

Do not use an email address, token or arbitrary raw URL as the key. Choose a stable canonical identifier or approved pseudonym. Use namespace isolation, TLS/authentication and least-privilege connection controls where supported. Budget identity cardinality. Even an exact counter algorithm with O(1) state per scope has O(N) overall state, so an attacker creating many new random identities can fill memory. Apply an early source guard for unknown identities and bound admitted new scopes. Do not log all key names with secrets or sensitive customer identifiers.

## 4. Explain expiration precisely

A key's TTL has two roles: remove inactive runtime state to bound memory, and preserve relevant history for correctness. Derive it from the algorithm's state lifetime, rather than setting one default TTL for every rate limit. For a window-specific counter the end-of-window interval defines when it becomes irrelevant; for a two-window model one previous interval is still needed; for a log, the newest accepted event should remain until W after that event; for a token bucket, absence should be equivalent to a naturally restored initial balance under the chosen idle policy.

Suppose one million identities arrive once every sixty seconds and a two-window TTL is mistakenly 24 hours. Old scopes can accumulate, memory grows and future writes may fail or evict active state. Conversely, a log with W=60s but TTL=10s may forget a full quota after ten seconds. That is an early-grant correctness defect rather than simple resource cleanup.

Eviction is not equivalent to intended expiry. A state key evicted under memory pressure may still be active. Recreating it as empty or full can produce extra admissions. An eviction policy is therefore part of the correctness analysis. A dedicated capacity-protected store with noeviction avoids deleting live keys to make room, but write operations can fail when memory reaches its limit. You still need a bounded failure policy. Monitoring alone is reactive; test memory exhaustion in staging and understand client handling of out-of-memory errors.

## 5. Operational Redis inspection

Use approved credentials, connection context and a disposable key in local practice. The commands below illustrate evidence gathering; avoid executing a destructive change on live state.

```bash
redis-cli INFO memory
redis-cli INFO stats
redis-cli INFO replication
redis-cli INFO clients
redis-cli SLOWLOG GET 10
redis-cli MEMORY USAGE 'rl:lab:counter'
redis-cli TTL 'rl:lab:counter'
redis-cli TYPE 'rl:lab:counter'
redis-cli HGETALL 'rl:lab:counter'
```

INFO memory can show used memory and allocator signals; stats includes cumulative event counters such as evictions. Look at rates and changes over the incident rather than raw cumulative counts alone. TTL may return -1 for a key with no expiration, -2 for a missing key. If your script is supposed to apply expiry, a sampled active key with no TTL is evidence worth examining. SLOWLOG helps inspect server command execution duration; its absence of slow entries does not rule out network, connection-pool or client-side queueing. HGETALL is suitable for a known small hash, not for unbounded arbitrary structures. Avoid KEYS or unbounded scans on a busy cluster. Sample known keys, use bounded scanning in authorized environments and measure impact.

## 6. What a Redis failure can mean

Separate the following cases:

**Connection refused before sending the request.** It may be known that no mutation occurred. A bounded retry to the appropriate authority might be possible if deadline and retry budget permit.

**Timeout after sending bytes.** The server may have completed the mutation and the reply may have been lost. Retrying the admission decision can double-charge the caller; failing open may add unknown admissions. The behavior must be documented per policy. A short-lived request-deduplication record can resolve some ambiguities but adds memory, expiry and state coordination. Business idempotency is separate.

**Primary failover.** Default Redis replication is asynchronous. A new primary may not contain the newest increments or debits. Even WAIT acknowledges replica receipt under its semantics without converting the cluster into a strongly consistent consensus system. Use Redis documentation and deployment settings to evaluate durability, and never imply script atomicity alone ensures correctness across failover. Sensitive policies may require conservative degradation or a stronger authoritative store.

**Clock change.** Wall clock can jump around NTP correction or failover to a host with different time. A forward jump can expire history or create credits prematurely, a backwards jump can freeze or duplicate windows. A single Redis TIME source improves consistency among clients routing to it, but is not guaranteed monotonic across failures. Detect regressions where possible, bound accepted time changes according to policy, and test failover. Do not unconditionally recreate a full bucket upon detecting clock trouble.

**Client overload.** Connection pool exhaustion produces timeouts even when Redis CPU is normal. Scale and cap connections carefully. Gateway HPA can multiply pools if each pod opens 100 connections. Monitor pool wait separately from Redis command time.

## 7. Example of retry semantics as a correctness policy

Suppose a sensitive account limit is five attempts. Redis has count four. Script executes and records count five, but RPC reply is lost. A second script with the same logical attempt may return denial; the client could see a false denial even though the quota was charged by the first invocation. Depending on policy, either count such attempted admission and return an unavailable outcome, or design an atomic admission-deduplication record. Do not blindly decrement the counter on timeout: the original mutation might not have occurred or other requests may have consumed capacity in between. For financial effects, use durable idempotency and transactional accounting, separate from the limiter's ephemeral state.

## 8. Technical answer to a “Redis Cluster” challenge

Explain that key distribution spreads independent subject state. A single large tenant or global limit can remain concentrated. Monitor per-shard utilization and key traffic skew, not just fleet average. If global enforcement is strict, there must be some coordination of that budget; sharding other keys does not make a single counter parallel. For preliminary mitigation, use local protective guards and per-tenant isolation. A more sophisticated disjoint budget allocator trades utilization and responsiveness against communication frequency. That is the next design deep dive, not solved by a Redis product name.

Primary references for these mechanics: [Redis INCR](https://redis.io/docs/latest/commands/incr/), [EVAL](https://redis.io/docs/latest/commands/eval/), [replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/), [eviction](https://redis.io/docs/latest/develop/reference/eviction/).

Next: [11 — Capacity planning](11-capacity-planning.md).
