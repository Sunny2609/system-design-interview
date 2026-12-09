# 12 — Database Scaling and Sharding

## The problem

Data keeps growing and the database is overloaded. Replication ([05](05-database-replication.md)) spread **reads**, but:
- **All writes** still go to **one primary**.
- **Every server holds all the data** — eventually it won't fit on one machine.

| | Replication | Sharding |
|---|-------------|----------|
| Does | Makes full **copies** | Splits data into **pieces** |
| Scales | Reads + availability | Writes + storage |
| Each server holds | All data | Only its piece |

In practice you use **both**: each shard has its own primary + replicas.

## Option 1: vertical scaling (scale up)

Add CPU/RAM/disk to the DB server. Very large instances exist (cloud DBs with terabytes of RAM), and well-known sites have run on a single primary for years.

Drawbacks: a hard hardware limit, still a SPOF, and very expensive at the top end.

> **Senior answer — try these before sharding, in order:**
> 1. Fix slow queries, add indexes
> 2. Cache ([06](06-cache.md))
> 3. Read replicas ([05](05-database-replication.md))
> 4. Vertical scaling
> 5. Move non-relational data to NoSQL; archive old data
> 6. **Then** shard
>
> Sharding is powerful but operationally expensive — say why you need it.

## Option 2: sharding (horizontal scaling)

Split one large database into smaller **shards**:
- Every shard has the **same schema**.
- Each row lives in **exactly one** shard.

> **School analogy:** 40,000 students, 4 registers with identical columns. Register = roll number mod 4. Need roll 13? 13 mod 4 = 1 → open register 1 directly; never search the other three.

```mermaid
flowchart TD
    H["Shard function<br/>user_id mod 4"]
    H -- "0" --> S0[("Shard 0<br/>users 0, 4, 8, 12 …")]
    H -- "1" --> S1[("Shard 1<br/>users 1, 5, 9, 13 …")]
    H -- "2" --> S2[("Shard 2<br/>users 2, 6, 10, 14 …")]
    H -- "3" --> S3[("Shard 3<br/>users 3, 7, 11, 15 …")]
```

User 13 logs in → 13 mod 4 = 1 → query goes straight to Shard 1. Each shard holds a quarter of the data and takes a quarter of the writes.

## The sharding key (partition key) — the most important decision

The sharding key is the column(s) that decide where a row lives. It must **distribute data evenly** and let queries go to **one** shard.

| Key | Verdict | Why |
|-----|---------|-----|
| `user_id` | Good | High cardinality, even spread, most queries are per user |
| `tenant_id` (B2B SaaS) | Good, watch whales | Natural isolation; very large tenants may need their own shard |
| `country` | Bad | One country's shard dwarfs the rest |
| `created_at` | Bad | All of today's writes hit one shard (hot shard) |
| `gender` / `status` | Very bad | Only a few values → only a few usable shards |

Also check: do most queries **include** the key? Shard by `user_id` but query by `email` → every query hits all shards (scatter-gather).

## Challenge 1: resharding

Needed when a shard fills up from growth, or shards fill unevenly (**shard exhaustion**). It means changing the shard function and **moving data**.

With `user_id mod N`, going from 4 → 5 shards moves about **80% of all rows**:

| user_id | mod 4 | mod 5 | Moves? |
|---------|-------|-------|--------|
| 4 | 0 | 4 | yes |
| 5 | 1 | 0 | yes |
| 6 | 2 | 1 | yes |
| 20 | 0 | 0 | no |

**Consistent hashing** (Chapter 5) moves only about **1/N** of the data when a shard is added. (Run `labs/sharding_demo.py` to see both.)

## Challenge 2: celebrity / hotspot key

Data is spread evenly, but **traffic** isn't. A celebrity's posts get millions of reads, all on one shard, which overloads while others idle.

Fixes: give hot keys a **dedicated shard** (and split further if needed), **cache** hot data, add **read replicas** for that shard.

## Challenge 3: joins and denormalization

Joins across shards are slow and complex. Workaround: **denormalize** — copy the needed fields into the row so one shard answers the query.

Example: copy product name and price into each `orders` row at purchase time. Trade-off: duplicated data (often acceptable — orders should show the price paid).

Cross-shard analytics ("total revenue") → stream data via CDC/ETL into a warehouse (BigQuery, Redshift, ClickHouse) instead of querying every shard.

## Design after sharding

```mermaid
flowchart TD
    LB["Load balancer"] --> WS["Stateless web servers"]
    WS --> C["Cache"]
    WS --> SH0[("Shard 0<br/>primary + replicas")]
    WS --> SH1[("Shard 1<br/>primary + replicas")]
    WS --> SH2[("Shard N<br/>primary + replicas")]
    WS --> NS["NoSQL<br/>(non-relational data)"]
    WS --> Q["Queue"] --> WK["Workers"]
```

Some non-relational functionality (sessions, activity feeds, likes) moves to **NoSQL** to further reduce load on the relational DB.

## DevOps / SRE lens

| Tool | Notes |
|------|-------|
| Vitess | MySQL sharding (built at YouTube), runs on Kubernetes |
| Citus | Sharded PostgreSQL |
| MongoDB, Cassandra | Sharding built in |
| DynamoDB | The **partition key** is a shard key — a bad one causes hot-partition throttling even when total capacity is fine |

Operational load that comes with sharding:
- Monitor **per shard** (QPS, latency, size); averages hide a hot shard.
- Backups, restores and schema migrations run **per shard**.
- Cross-shard transactions are hard; design to avoid them (sagas when unavoidable).

## AI-infra angle

Large vector databases are sharded, usually by tenant or collection. Training datasets are sharded so many GPUs read in parallel.

## Interview questions

1. **The DB can't keep up with writes.** Optimize queries/indexes, batch writes, scale up, move non-relational data out, then shard on a good key. Replicas don't fix write load.
2. **One shard at 90% CPU, others at 20%.** Hot shard: uneven key or hot key. Cache it, add replicas, isolate the hot key, or reshard with consistent hashing.
3. **Why is adding a shard hard with mod N?** Changing N remaps ~80% of keys (4→5); consistent hashing moves ~1/N.
4. **How do you choose a shard key?** High cardinality, even spread, present in most queries, no time-based hotspots.

## 30-second interview answer

> "Replication scales reads but not writes or storage, so once I've exhausted indexing, caching, replicas and vertical scaling, I shard. I pick a high-cardinality key like user_id so data spreads evenly and most queries hit one shard. The hard parts are resharding — mod N moves most data, so I'd use consistent hashing — hot keys like celebrities, which I isolate and cache, and cross-shard joins, which I avoid by denormalizing and sending analytics to a warehouse."

⬅️ [11](11-logging-metrics-automation.md) · ➡️ [13 — Final architecture](13-final-architecture.md)
