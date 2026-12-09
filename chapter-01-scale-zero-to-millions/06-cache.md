# 06 — Cache

## The idea

Every page load triggers database queries. A **cache** keeps the results of expensive or frequent reads **in memory** so the next request is served much faster and the database does less work.

> **Shop analogy:** the warehouse (database) has everything but is slow to reach. Fast-selling items (bread, milk) sit on the counter (cache). Ask for bread → handed over instantly (hit). Ask for something rare → fetched from the warehouse, and kept on the counter if it starts selling (miss).

Database query: milliseconds or more. Redis GET: ~1 ms or less.

## Cache tier benefits

1. Better performance.
2. Less load on the database.
3. The cache tier scales independently.

## The flow (cache-aside)

```mermaid
flowchart TD
    R["Request arrives at web server"] --> C{"Key in cache?"}
    C -- "yes: cache hit" --> H["Return data from cache"]
    C -- "no: cache miss" --> D["Query database"]
    D --> S["Store result in cache with TTL"]
    S --> RET["Return data"]
```

| Term | Meaning |
|------|---------|
| Cache hit | Found in cache (fast) |
| Cache miss | Not in cache; had to go to the DB (slow) |
| Hit ratio | % of requests served from cache — the #1 cache metric |

> **Naming note:** when the **application** checks the cache and fills it on a miss, most engineers call this **cache-aside**. In **read-through**, the cache layer/library loads from the DB itself. Saying "cache-aside" is the more precise answer.

```bash
# Redis equivalent of a typical cache API
SET user:12 "John" EX 3600   # store for 1 hour (TTL)
GET user:12
TTL user:12                  # seconds left
```

## Caching strategies

| Strategy | Flow | Use when |
|----------|------|----------|
| Cache-aside | App reads cache → miss → DB → fill cache | Default; read-heavy |
| Read-through | Cache library loads from DB on miss | Same, logic inside cache layer |
| Write-through | Write cache and DB together | Cache must always be fresh |
| Write-behind | Write cache, flush to DB later | Very high write rate, some loss acceptable |
| Write-around | Write DB only; cache on read | Written data is rarely read soon |

## Five considerations

1. **When to cache:** data read often, changed rarely. Cache lives in RAM — a restart wipes it. **Never** keep the only copy of important data in a cache.
2. **Expiration (TTL):** too short → constant DB reloads; too long → stale data.
3. **Consistency:** DB write and cache update are not one transaction, so they can diverge (harder across regions). Rule of thumb: on update, **delete** the cache key (don't update it); the next read refills it.
4. **Failure:** one cache server is a **SPOF**. Run multiple nodes across AZs/DCs; over-provision memory for headroom.
5. **Eviction when full:** **LRU** (least recently used, most common), **LFU** (least frequently used), **FIFO**.

## Failure modes interviewers love

| Problem | What happens | Fix |
|---------|--------------|-----|
| **Cache stampede / thundering herd** | Hot key expires; 10,000 requests miss at once and hit the DB | Request coalescing (single-flight/lock), **TTL jitter**, stale-while-revalidate |
| **Cold cache** | Cache restarts empty; all traffic hits the DB | Warm gradually; rate-limit DB fallback |
| **Hot key** | One key (celebrity profile) overloads one Redis node | Local in-process cache; replicate the key |
| **Cache penetration** | Requests for keys that don't exist always miss | Cache negative results briefly; bloom filter |
| **Stale data** | Update failed to invalidate cache | Delete-on-write, always set a TTL, CDC-based invalidation |

## Design so far

```mermaid
flowchart TD
    U["Users"] --> LB["Load balancer"]
    LB --> S1["Server 1"]
    LB --> S2["Server 2"]
    S1 --> C["Cache (Redis)"]
    S2 --> C
    S1 -- "write" --> P[("Primary")]
    S1 -- "read on miss" --> R[("Replica")]
    P -. "replicate" .-> R
```

## DevOps / SRE lens

| Concept | Your world |
|---------|-----------|
| Cache server | Redis, Memcached, ElastiCache, Memorystore |
| Multiple nodes + failover | Redis Sentinel, Redis Cluster, ElastiCache Multi-AZ |
| Eviction | `maxmemory-policy allkeys-lru` |
| Alerts | Hit ratio drop, evictions rising, memory > 80–90%, latency, connection errors |

**Redis vs Memcached:** Memcached = simple multi-threaded string cache. Redis = data structures, persistence, replication, clustering, pub/sub. Most new systems pick Redis.

## AI-infra angle

- **Response / semantic cache:** cache answers to repeated or similar prompts to avoid expensive GPU calls.
- **KV cache** in LLM serving is a different thing: attention state kept in GPU memory during generation. Don't mix the two in an interview.

## Interview questions

1. **The cache cluster went down.** All traffic hits the DB → possible overload. Prevent with replicated cache nodes, rate limiting in front of the DB, gradual warm-up, graceful degradation.
2. **Hit ratio dropped from 95% to 60%.** Check deploys that changed key formats, TTL changes, evictions from memory pressure, node restarts; watch DB load rising.
3. **Cache and DB disagree.** Failed invalidation or race. Delete-on-write, always TTL, CDC invalidation for critical data.
4. **Store sessions in a cache?** Common and fine — but enable replication/persistence, or every user logs out when it fails.

## 30-second interview answer

> "I add a Redis cache using cache-aside: check the cache, on a miss read the DB and store the result with a TTL. It cuts latency and DB load. I invalidate by deleting keys on writes, add TTL jitter and request coalescing to prevent stampedes, and run Redis replicated across AZs so it isn't a SPOF. I alert on hit ratio, evictions and memory."

⬅️ [05](05-database-replication.md) · ➡️ [07 — CDN](07-cdn.md)
