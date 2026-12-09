# 15 — Interview Question Bank (SRE + DevOps)

Rapid-fire revision. Cover the answer, say yours out loud, then compare.

## Fundamentals

| # | Question | Answer in brief |
|---|----------|-----------------|
| 1 | What happens when you type a URL? | DNS (caches → resolver → root → TLD → authoritative) → TCP → TLS → HTTP → server → response → render. Name what fails at each step. |
| 2 | DNS vs IP? | DNS is the service that maps names to IPs; an IP is the address. |
| 3 | How does DNS TTL affect failover? | Clients keep using cached answers until TTL expires; use 30–60 s on failover records or anycast global LBs. |
| 4 | Redundancy vs failover vs HA? | Spare ready / switching to it / redundancy + automatic failover. |
| 5 | When is a single server fine? | MVPs, internal tools, low traffic, downtime tolerated. |

## Web tier and load balancing

| # | Question | Answer in brief |
|---|----------|-----------------|
| 6 | Why separate web and data tiers? | Enables horizontal web scaling with one source of truth; isolation; security; independent scaling. |
| 7 | Vertical vs horizontal? | Bigger box (simple, limited, SPOF, restarts) vs more boxes (needs LB + stateless, no ceiling). |
| 8 | HPA vs VPA? | Number of pods vs pod resource requests (restart). Don't drive both from the same metric. |
| 9 | How does an LB detect failure? | Health checks; removes after N failures; detection takes interval × threshold. |
| 10 | L4 vs L7? | IP/port fast forwarding vs HTTP-aware routing, TLS termination, retries. |
| 11 | Is the LB a SPOF? | Managed LBs are distributed multi-AZ; self-hosted → redundant pair + floating IP. |
| 12 | Two servers at 70% CPU — safe? | No. One fails → 140% on the other → cascading failure. Plan N+1. |
| 13 | Zero-downtime deploy? | Rolling with readiness + connection draining, or blue/green switch; canary analysis. |
| 14 | Shallow vs deep health checks? | Liveness shallow; readiness checks critical deps without failing all pods on a slow shared dep. |

## Data tier

| # | Question | Answer in brief |
|---|----------|-----------------|
| 15 | Autoscaled app → DB fell over. Why? | Connection explosion; use poolers, pool limits, cap replicas. |
| 16 | SQL vs NoSQL? | By access pattern + consistency: transactions/relations → SQL; key lookups at huge scale → NoSQL. |
| 17 | Primary dies — walk through. | Detect → promote best replica → fence old → repoint endpoint → reconnect → add replica; async may lose seconds (RPO). |
| 18 | Async vs sync replication? | Fast with possible loss vs slower with no loss. |
| 19 | User sees stale data after update. | Replication lag; read-your-writes routing; delete cache key on write. |
| 20 | Is replication a backup? | No; mistakes replicate. Use PITR backups. |
| 21 | Multi-AZ vs read replica (RDS)? | HA sync standby with auto failover vs async read scaling. |
| 22 | Split brain? | Two primaries accepting writes; prevent with quorum + fencing. |
| 23 | Replication vs sharding? | Copies (reads, HA) vs pieces (writes, storage). |
| 24 | Choose a shard key? | High cardinality, even spread, in most queries, no time hotspot. |
| 25 | Why is mod N resharding painful? | 4→5 moves ~80% of keys; consistent hashing moves ~1/N. |
| 26 | One hot shard? | Hot key / skew: cache, replicas, isolate key, reshard. |
| 27 | Cross-shard reporting? | CDC/ETL into a warehouse; avoid scatter-gather in OLTP. |

## Cache and CDN

| # | Question | Answer in brief |
|---|----------|-----------------|
| 28 | Cache-aside flow? | Check cache → miss → DB → store with TTL → return. |
| 29 | TTL too short / too long? | Constant DB reloads / stale data. |
| 30 | Cache stampede? | Hot key expires, mass misses hit DB; coalescing, TTL jitter, stale-while-revalidate. |
| 31 | Cache cluster down? | DB overload; replicated cache, DB rate limiting, gradual warm-up. |
| 32 | Hit ratio dropped 95% → 60%? | Key format change in deploy, TTL change, evictions, node restart. |
| 33 | Redis vs Memcached? | Data structures, persistence, replication vs simple multi-threaded strings. |
| 34 | CDN miss vs hit? | First request at an edge fetches from origin and caches for TTL; later requests served at edge. |
| 35 | Old site after deploy? | Stale CDN; invalidate now; hashed asset names + no-cache index.html permanently. |
| 36 | CDN provider down? | Multi-CDN with DNS failover, or origin fallback if it can absorb load. |
| 37 | `/*` invalidation overloaded origin? | Edge-level stampede; invalidate narrowly; origin shield. |
| 38 | Secure S3 behind CloudFront? | Private bucket, Origin Access Control, HTTPS, WAF, signed URLs. |

## Stateless, multi-region, queues

| # | Question | Answer in brief |
|---|----------|-----------------|
| 39 | Users logged out after every deploy? | Sessions in pod memory; move to Redis/DynamoDB or JWT. |
| 40 | Why stateless for autoscaling? | Scale-in would log users out; scale-out servers couldn't serve existing users. |
| 41 | Problems with sticky sessions? | Session loss on failure, uneven load, painful scaling/deploys. |
| 42 | Deployment vs StatefulSet? | Interchangeable pods vs stable identity + persistent storage. |
| 43 | Redis sessions vs JWT? | Instant revocation vs no shared store with short-lived tokens. |
| 44 | Three multi-DC challenges? | Traffic redirection, data synchronization (hardest), consistent test/deploy. |
| 45 | Region fails — walk through. | Health checks → DNS/global LB shift (TTL delay) → headroom absorbs → promote DB → RPO loss → fail back. |
| 46 | Second region also died after failover? | No capacity headroom; plan N+1 regionally; shed load. |
| 47 | How do you prove DR works? | Game days measuring real RTO/RPO. |
| 48 | Active-active vs active-passive? | Fast failover, costly, write conflicts vs cheaper, slower, standby must be tested. |
| 49 | Why a message queue? | Decouple slow work; independent scaling; failure isolation; buffer spikes. |
| 50 | What does "decoupled" mean? | Components connected via a buffer so each scales and fails independently. |
| 51 | Duplicate emails sent? | At-least-once delivery; idempotent processing / dedupe keys. |
| 52 | Poison messages? | Retry N times → dead-letter queue + alert. |
| 53 | Queue keeps growing? | Compare produce vs consume rates; worker errors, DLQ, dependency latency; scale workers safely. |
| 54 | SQS vs Kafka? | Simple jobs vs ordered, replayable streams with many consumers. |
| 55 | Autoscale workers on? | Queue depth / oldest-message age via KEDA, with a max cap. |

## Observability and operations

| # | Question | Answer in brief |
|---|----------|-----------------|
| 56 | Why centralize logs? | Pods die with logs; search, retention, correlation across hundreds of servers. |
| 57 | What do you page on? | User-facing symptoms and SLO burn rate, each with a runbook. |
| 58 | Define an SLO for this app. | 99.9% of requests succeed under 300 ms over 28 days; ~40 min budget; burn-rate alerts. |
| 59 | Golden signals? | Latency, traffic, errors, saturation. |
| 60 | Incident response order? | Detect → mitigate first → communicate → root cause later → blameless postmortem. |

## AI-infra follow-ups

| # | Question | Answer in brief |
|---|----------|-----------------|
| 61 | How to load-balance LLM inference? | Least outstanding requests / queue depth / KV-cache usage, not round robin. |
| 62 | Where to keep chat history? | DB/Redis, not inference server memory. |
| 63 | Autoscale GPU inference on? | Queue depth, KV-cache utilization or TTFT, with warm pools (slow GPU scale-up). |
| 64 | Multi-region AI concerns? | Regional GPU capacity, pre-staged model weights, data residency. |
| 65 | LLM serving SLIs? | Time to first token, inter-token latency, queue time, error rate, tokens/s. |

⬅️ [14](14-mock-interview-walkthrough.md) · 🏠 [README](README.md)
