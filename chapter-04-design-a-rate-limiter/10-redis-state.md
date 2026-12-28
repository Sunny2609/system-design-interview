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

Next: [11 — Capacity planning](11-capacity-planning.md).
