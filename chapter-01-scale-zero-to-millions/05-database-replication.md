# 05 — Database Replication (and Redundancy, Failover, HA)

## First: redundancy vs failover

> **Home inverter analogy:** the inverter + battery installed in your house = **redundancy** (a spare ready). The inverter switching on by itself when power goes = **failover** (switching to the spare). A diesel generator someone must start by hand = **manual failover** (minutes of darkness).

| Term | Meaning |
|------|---------|
| Redundancy | A spare copy is ready |
| Failover | Switching to the spare when the main fails |
| High availability (HA) | Redundancy + **automatic** failover |

No redundancy → no failover is possible.

| | Web tier (after [04](04-load-balancer.md)) | Data tier (before replication) |
|---|---------------------|-------------------|
| Redundancy | ✅ multiple servers | ❌ one database |
| Failover | ✅ LB health checks | ❌ nothing to fail over to |
| HA | ✅ | ❌ |

## The idea

Keep **one primary** (formerly "master") and **several replicas** (formerly "slaves"). Use *primary/replica* in interviews.

- **Primary:** handles all **writes** (insert, update, delete).
- **Replicas:** receive a copy of every change and serve **reads**.
- Most apps read far more than they write (one Instagram post, thousands of views), so you run more replicas than primaries.

> **Classroom analogy:** only the teacher writes on the board (primary). Students copy into notebooks (replicas). Anyone can read from any notebook; to change something, go to the teacher.

```mermaid
flowchart TD
    W["Web servers"] -- "writes" --> P[("Primary DB")]
    W -- "reads" --> R1[("Replica 1")]
    W -- "reads" --> R2[("Replica 2")]
    W -- "reads" --> R3[("Replica 3")]
    P -. "replication" .-> R1
    P -. "replication" .-> R2
    P -. "replication" .-> R3
```

> **Replicas are not independent databases.** They are synced copies of the same data. The primary is still the single source of truth — this is different from the "each server has its own DB" mistake in [02](02-separate-database.md).

## Benefits

1. **Performance** — reads spread across replicas run in parallel; the primary isn't loaded by reads.
2. **Reliability** — if one server is destroyed, data survives elsewhere. *(Only if replicas are in different AZs/regions.)*
3. **High availability** — the site keeps working if one database goes offline.

## What happens when a database fails

```mermaid
flowchart TD
    F{"Which DB failed?"}
    F -- "a replica" --> R["Reads go to other replicas<br/>(or to the primary if it was the only one)<br/>then add a new replica"]
    F -- "the primary" --> P["Promote the most up-to-date replica<br/>to primary, fence the old primary,<br/>repoint the app, add a new replica"]
    P --> L["Async replication:<br/>last few writes may be lost<br/>(RPO > 0)"]
```

- **Replica fails (easy):** reads move to healthy replicas; no data is lost.
- **Primary fails (hard):** promote a replica. In production the replica may be **behind**, so the newest writes can be missing and need recovery.

## Async vs sync replication

| | Asynchronous | Synchronous |
|---|--------------|-------------|
| Write acknowledged | Immediately, copy sent later | After replica confirms |
| Write latency | Low | Higher |
| Primary dies | Last writes may be lost | No data loss |
| Typical use | Read replicas | HA standby (e.g., RDS Multi-AZ), payments |

**Replication lag** = how far a replica is behind. Classic bug: user updates their name (write → primary), refreshes (read → replica), sees the **old** name.
**Fix (read-your-writes):** route that user's reads to the primary for a few seconds after a write.

## Design so far

```mermaid
flowchart TD
    U["Users"] --> DNS["DNS"]
    U --> LB["Load balancer"]
    LB --> S1["Server 1"]
    LB --> S2["Server 2"]
    S1 -- "write" --> P[("Primary")]
    S2 -- "write" --> P
    S1 -- "read" --> R[("Replica")]
    S2 -- "read" --> R
    P -. "replicate" .-> R
```

## DevOps / SRE lens

| Concept | Your world |
|---------|-----------|
| Primary + replicas | RDS read replicas, Postgres streaming replication, MySQL binlog replication |
| Standby + auto failover | RDS Multi-AZ, Aurora, Cloud SQL HA |
| On Kubernetes | CloudNativePG, Zalando Postgres Operator, Patroni |

- **Monitor replication lag:** `pg_stat_replication` (Postgres), `Seconds_Behind_Source` (MySQL), `ReplicaLag` (RDS). Alert on it.
- **Never hardcode the primary IP.** Use a DNS endpoint or a proxy (RDS Proxy, PgBouncer, ProxySQL) that follows failover; keep DNS TTL short; add reconnect + retry logic.
- **Split brain:** if the old primary comes back still thinking it's primary, two primaries accept writes and corrupt data. Failover tools **fence** the old primary.
- **RPO** = acceptable data loss; **RTO** = acceptable downtime.

> ⚠️ **Replication is not a backup.** A bad `DELETE` or corruption replicates to every replica instantly. You still need **backups + point-in-time recovery (PITR)**.

## AI-infra angle

RAG systems read from vector databases far more than they write new documents — the same "write once, read from many replicas" pattern applies.

## Interview questions

1. **The primary died. Walk me through it.** Detection → promote the most up-to-date replica → fence the old primary → repoint via DNS endpoint/proxy → app reconnects → add a new replica. Async may lose the last few seconds (RPO).
2. **User updated their profile but sees old data.** Replication lag; read-your-writes routing, monitor and reduce lag.
3. **Can replication replace backups?** No — mistakes replicate too. Use PITR backups.
4. **RDS Multi-AZ vs read replica?** Multi-AZ = HA, synchronous standby, automatic failover, not for reads. Read replica = read scaling, asynchronous, promotion is a separate action.

## 30-second interview answer

> "I add replication: one primary takes all writes, several replicas in other AZs serve reads. That spreads read load and gives the data tier redundancy. If a replica dies, reads move to the others. If the primary dies, a replica is promoted, the old primary is fenced, and the app follows a DNS endpoint to the new primary. With async replication I may lose a few seconds of writes, so I monitor lag. Replication doesn't protect against bad deletes, so I keep point-in-time backups too."

⬅️ [04](04-load-balancer.md) · ➡️ [06 — Cache](06-cache.md)
