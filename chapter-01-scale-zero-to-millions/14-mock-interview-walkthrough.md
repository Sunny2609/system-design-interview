# 14 — Mock Interview: "Design a web app that scales from zero to 10 million users"

> Rehearse this **out loud with a 45-minute timer**. **I** = interviewer, **C** = candidate (you). Draw as you speak.

---

## 0:00–0:06 · Requirements

**I:** Design the backend for a consumer web + mobile app. Start small and scale it to millions of users.

**C:** Before drawing, a few questions:
- Web and mobile both? *(Yes.)*
- Core features for today? *(User profiles, a product catalog, orders, photo uploads with filters.)*
- Target scale? *(10M daily active users within two years.)*
- Read vs write? *(Mostly reads.)*
- Latency and availability? *(p99 < 300 ms for page APIs, 99.9%+ availability.)*
- Global? *(India first, then Southeast Asia.)*
- Anything involving money? *(Orders, yes.)*

**C writes two lists:**

| Functional | Non-functional |
|------------|----------------|
| Sign up / log in | 10M DAU |
| Browse catalog | Read-heavy (~9:1) |
| Place orders | p99 < 300 ms |
| Upload photos + filters | 99.9%+ availability, multi-region later |
| | Orders need strong consistency |

---

## 0:06–0:10 · Estimation

**C:** Assume ~20 requests per user per day.
- 10M × 20 = **200M requests/day** ≈ 200M / 86,400 ≈ **2,300 QPS average**, **~7,000 QPS peak** (3×).
- 9:1 → **~6,300 read QPS, ~700 write QPS** at peak.
- If ~10% of requests write ~1 KB: 20M × 1 KB ≈ **20 GB/day** ≈ **7 TB/year**, ~**22 TB/year** with 3× replication.
- Hot data (profiles, sessions): 10M × ~2 KB ≈ **20 GB** → fits comfortably in a small Redis cluster.
- If one stateless API server handles ~1,000 QPS: 7 servers at peak + N+2 headroom, across 3 AZs → **~12 servers**.

**C:** "These numbers tell me: the web tier must scale horizontally, reads need caching and replicas, and 700 write QPS fits one strong primary for now — sharding is a later concern."

---

## 0:10–0:14 · API and data model

```
POST /v1/auth/login            -> session cookie / token
GET  /v1/products?cursor=...    -> paginated catalog
GET  /v1/users/{id}             -> profile
POST /v1/orders                 -> header: Idempotency-Key
POST /v1/photos                 -> returns job_id (async)
GET  /v1/photos/{job_id}        -> status / result URL
```

Tables: `users(id PK, …)`, `products(id PK, …)`, `orders(id PK, user_id, items, price_at_purchase, status)`, `photo_jobs(id PK, user_id, status, result_url)`.

**C:** "Orders use an idempotency key so retries never double-charge."

---

## 0:14–0:24 · High-level design (evolve it step by step)

**C draws and narrates:**

1. "Day one: one server with DNS. **Weakness:** single point of failure; disk loss loses data; deploys mean downtime."
2. "Separate the DB so many web servers can share one source of truth."
3. "Add a load balancer, public IP in front, servers on private IPs, health checks for failover."
4. "Make the web tier **stateless**: sessions in Redis, photos in S3. Now autoscaling works."
5. "DB is now the SPOF and read bottleneck → primary + replicas across AZs; writes to primary, reads to replicas."
6. "Redis cache-aside in front of the DB for profiles and catalog."
7. "CDN for images, JS, CSS."
8. "Photo filters go through a queue to workers so they don't slow page APIs."

```mermaid
flowchart TD
    U["Users"] --> DNS["DNS"]
    U --> CDN["CDN"]
    U --> LB["Load balancer"]
    LB --> W["Stateless web servers<br/>(autoscaled, 3 AZs)"]
    W --> R["Redis<br/>cache + sessions"]
    W --> P[("Primary DB")]
    W --> RR[("Read replicas")]
    P -. "replicate" .-> RR
    W --> Q["Queue"] --> WK["Photo workers"] --> S3["S3"]
```

**C (walks one request):** "Ramesh opens a product page: DNS gives the LB IP; the LB picks a healthy server; the server reads his session from Redis, checks the cache for the product, misses, reads a replica, fills the cache, returns JSON. Images load from the CDN edge in his city."

---

## 0:24–0:40 · Deep dives (interviewer picks; be ready for all)

**I:** The primary database fails. What happens?
**C:** "A failover manager (e.g., RDS Multi-AZ or Patroni) detects it, promotes the most up-to-date replica, fences the old primary to avoid split brain, and the app reconnects via a DNS endpoint/proxy. With async replication we might lose a few seconds of writes — for orders I'd use a synchronous standby so RPO ≈ 0. Replication isn't backup, so we keep point-in-time recovery too."

**I:** The cache cluster restarts during peak.
**C:** "Cold cache sends everything to the DB. I'd run Redis replicated across AZs, rate-limit DB fallbacks, coalesce requests for hot keys, warm the cache gradually, and add TTL jitter to avoid synchronized expiry."

**I:** A user updates their profile and still sees the old one.
**C:** "Replication lag — the write went to the primary, the read hit a replica. Route that user's reads to the primary for a few seconds after a write, and delete the cache key on write."

**I:** We grow to 50,000 write QPS.
**C:** "One primary won't hold that. After indexing, batching and scaling up, I'd shard on user_id with consistent hashing so adding shards moves only ~1/N of data. I'd watch for hot keys and keep cross-shard analytics in a warehouse via CDC."

**I:** We expand to Southeast Asia.
**C:** "Deploy the same stack in a second region via Terraform and GitOps; GeoDNS routes users to the nearest region; replicate data across regions; keep each region with enough headroom to absorb the other's traffic; short DNS TTLs; regular DR drills to verify RTO/RPO."

---

## 0:40–0:45 · Reliability, operations, wrap-up

**C:**
- **SLOs:** 99.9% of API requests succeed under 300 ms over 28 days; error budget ≈ 40 min/month; burn-rate alerts.
- **Observability:** centralized structured logs, golden-signal metrics per tier, tracing, business metric "orders/minute".
- **Deploys:** canary with automated analysis and rollback, region by region.
- **Failure-mode table:** (points to the table from [13](13-final-architecture.md)).
- **Bottlenecks next:** write scaling (sharding), hot keys, cross-region consistency for orders.
- **For v1 I'd cut:** multi-region and sharding — add them when numbers demand.

---

## After the mock: score yourself

Use the rubric in [00-interview-framework.md](00-interview-framework.md). Write down the one question you answered worst and practise it tomorrow.

⬅️ [13](13-final-architecture.md) · ➡️ [15 — Question bank](15-interview-question-bank.md)
