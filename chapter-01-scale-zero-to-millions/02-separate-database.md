# 02 — Separate the Database (Web Tier + Data Tier)

## The problem

On one server, the app and the database compete for CPU, RAM and disk. Worse: **you cannot add a second web server**, because each server would have its own database and the data would split.

```mermaid
flowchart LR
    subgraph Wrong["Wrong: each server has its own DB"]
        S1["Server 1 + DB 1<br/>Ramesh's order is here"]
        S2["Server 2 + DB 2<br/>Ramesh's order is NOT here"]
    end
    U["Ramesh's next request"] --> S2
```

> **Restaurant analogy:** one person takes orders, cooks, *and* keeps the account book at home. Split the work: waiters (web tier) take orders; one shared account book (data tier) holds the truth. Hire more waiters any time — they all write in the same book.

## The fix

Split into two tiers:
- **Web tier** — servers that accept web/mobile requests and run app code.
- **Data tier** — a separate database server that stores the data.

```mermaid
flowchart LR
    U["Users"] --> DNS["DNS"]
    U --> W["Web server<br/>(web tier)"]
    W -- "read / write / update" --> DB[("Database<br/>(data tier)")]
    DB -- "return data" --> W
```

## Why separating matters

| Benefit | Meaning | Real-world example |
|---------|---------|--------------------|
| **Horizontal scaling becomes possible** (most important) | Many web servers share **one source of truth** | Kubernetes app pods → one RDS instance |
| Different resource needs | Web = CPU; DB = RAM + fast disk | Compute-optimized nodes for app, memory-optimized + SSD for DB |
| Independent scaling | Scale web without touching the DB | HPA: 5 → 50 pods; DB unchanged |
| Failure isolation | App memory leak doesn't crash the DB | Pod restarts; data safe |
| Security | DB hidden in a private subnet | Only app SG allowed on port 5432/3306 |

## New problems this introduces

- **Network hop** between app and DB (~0.5 ms in the same AZ).
- **Connection limits:** autoscaled pods each open connections → DB hits `max_connections`. Use a pooler (PgBouncer, RDS Proxy).
- **Backups** must be planned for the DB server.
- **The database is still a SPOF** → fixed later by replication ([05](05-database-replication.md)).

> ⚠️ Separating the DB is about **scaling and isolation**, not recovery. Say: "The DB is still a single point of failure; I'll fix that with replication."

## Which database? SQL vs NoSQL

```mermaid
flowchart TD
    Q["How will data be accessed?"] --> A{"Transactions, joins,<br/>strong consistency?<br/>(money, orders, inventory)"}
    A -- yes --> SQL["Relational DB<br/>Postgres / MySQL"]
    A -- no --> B{"Simple key lookups at<br/>huge scale, flexible schema,<br/>massive data?"}
    B -- yes --> NOSQL["NoSQL"]
    B -- no --> SQL
```

| Type | Examples | Good for |
|------|----------|----------|
| Relational (SQL) | PostgreSQL, MySQL, Oracle | Default choice; tables, joins, ACID transactions |
| Key-value | Redis, DynamoDB | Sessions, cache, carts |
| Wide-column | Cassandra, HBase | Huge write volume: chat, IoT, time series |
| Document | MongoDB, CouchDB | Flexible JSON documents |
| Graph | Neo4j | Relationships: social graph, fraud |

**Consider NoSQL when** you need super-low latency, data has no relations, you only serialize/deserialize data, or you store massive amounts of data.

> **Senior tip:** choose by **access pattern**, not by "NoSQL is fast". PostgreSQL also stores JSON (JSONB).
>
> Tools you already run are databases too: **etcd** (key-value, Kubernetes state), **Prometheus** (time series), **Elasticsearch** (search/document).

## Interview questions

1. **Why separate the DB from the app server?** So the web tier can scale horizontally against a shared source of truth; plus different resource needs, failure isolation and security. Trade-off: network latency, one more component to run.
2. **We autoscaled the app and the database fell over. Why?** Each new pod opened connections; pods ×10 → connections ×10 → `max_connections` exceeded. Fix: connection pooler, pool size limits, cap max replicas to DB capacity.
3. **SQL or NoSQL?** Start from access patterns and consistency. Transactions/relations → SQL. Key lookups at huge write volume → NoSQL. Give a concrete example.

## 30-second interview answer

> "If the app and DB share one server and I add a second server, each has its own database and data splits — a user's order is on server 1 but their next request lands on server 2. So I separate a web tier and a data tier. Any number of web servers talk to one shared database, the single source of truth. That enables horizontal scaling, isolates failures and lets me lock the DB in a private subnet. The DB is still a SPOF, which I'll fix with replication."

⬅️ [01](01-single-server.md) · ➡️ [03 — Vertical vs horizontal scaling](03-vertical-vs-horizontal-scaling.md)
