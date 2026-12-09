# 13 — Final Architecture and Chapter Summary

## The full design (per region)

```mermaid
flowchart TD
    U["Users<br/>(web + mobile)"] --> DNS["GeoDNS"]
    U --> CDN["CDN<br/>static assets"]
    U --> LB["Load balancer<br/>(multi-AZ)"]
    subgraph Region["Region / data center"]
        LB --> W1["Web server"]
        LB --> W2["Web server"]
        LB --> W3["Web server (autoscaled)"]
        W1 --> C["Cache cluster<br/>(Redis)"]
        W2 --> C
        W1 --> SS["Session store / NoSQL"]
        W1 --> DB0[("Shard 0<br/>primary + replicas")]
        W2 --> DB1[("Shard 1<br/>primary + replicas")]
        W3 --> DBN[("Shard N<br/>primary + replicas")]
        W1 --> Q["Message queue"]
        Q --> WK["Workers"]
        WK --> OBJ["Object storage"]
    end
    TOOLS["Logging · Metrics · Tracing ·<br/>Alerting · CI/CD · IaC"] -.-> Region
    Region <-. "cross-region replication" .-> R2["Region 2<br/>(same stack)"]
```

## The evolution in one chain

```mermaid
flowchart LR
    A["Single server"] --> B["Separate DB"]
    B --> C["Load balancer +<br/>many web servers"]
    C --> D["DB replication"]
    D --> E["Cache"]
    E --> F["CDN"]
    F --> G["Stateless<br/>web tier"]
    G --> H["Multiple<br/>data centers"]
    H --> I["Message queue"]
    I --> J["Observability +<br/>automation"]
    J --> K["Sharding"]
```

| Step | Weakness it removes | One-line reason |
|------|---------------------|-----------------|
| Separate DB | Can't add web servers; resource contention | Shared source of truth enables horizontal scaling |
| Load balancer | Web server SPOF, overload | Health checks + spreading traffic |
| Replication | DB SPOF, read overload | Copies for failover and read scaling |
| Cache | Repeated slow DB reads | Memory is much faster than disk + network |
| CDN | Far-away static files, origin load | Serve files from the nearest edge |
| Stateless tier | Sessions block autoscaling | Any server can serve any request |
| Multi-DC | Region failure, global latency | Geo-routing + failover |
| Queue | Slow work couples tiers | Async, independent scaling |
| Observability + automation | Can't operate at scale by hand | See, alert, deploy safely |
| Sharding | One primary can't hold all writes/data | Split data across servers |

## Summary checklist

- [ ] Keep the web tier **stateless**
- [ ] Build **redundancy at every tier**
- [ ] **Cache** as much as is safe
- [ ] Support **multiple data centers**
- [ ] Serve static assets from a **CDN**
- [ ] Scale the data tier by **sharding** (after cheaper options)
- [ ] Split tiers into **independent services**
- [ ] **Monitor** everything and **automate** operations

**SRE additions (this is where you stand out):**
- [ ] Define **SLOs** and use error budgets to make decisions
- [ ] Know every component's **failure mode and mitigation**
- [ ] **Test DR** regularly with game days
- [ ] Roll out changes **progressively** (canary, region by region)

## Failure-mode table (draw this in every interview)

| Component fails | Impact | Detection | Mitigation |
|-----------------|--------|-----------|------------|
| One web server | A few requests fail | LB health check, 5xx | N+1 replicas, retries |
| Whole AZ | ~1/3 capacity lost | Zonal SLIs | Spread across 3 AZs, headroom |
| Load balancer | Total outage | External probes | Managed multi-AZ LB / redundant pair |
| Primary DB | Writes fail | Replication heartbeat | Automated failover, fencing, DNS endpoint |
| Replica | Fewer read paths | Replica health, lag | Other replicas / primary |
| Cache cluster | DB overload | Hit-ratio drop, DB QPS spike | Replicated cache, warm-up, DB rate limit |
| Session store | Mass logout | Error rate | Replicated, Multi-AZ |
| CDN | Slow / failed assets | Edge error rate | Multi-CDN, origin fallback |
| Queue | Async work stalls | Oldest-message age | Replicated queue, producer buffering |
| Hot shard | One shard overloaded | Per-shard metrics | Cache, isolate hot key, reshard |
| Whole region | Regional outage | Global health checks | GeoDNS failover, cross-region replication |
| Bad deploy | Errors on new version | Canary analysis | Automatic rollback |
| Bad config push | Possibly global outage | Config canary | Stage config like code, region by region |

## Five-minute verbal walkthrough (practice this daily)

> "I'd start with a single server and DNS. To scale the web tier I separate the database, then put a load balancer in front of multiple stateless web servers so I can autoscale. The database becomes the bottleneck and a SPOF, so I add a primary with replicas for failover and read scaling, and a Redis cache in front of it. Static assets move to a CDN. Sessions move to a shared store so the web tier is truly stateless. For global users and regional failures I deploy to multiple regions with GeoDNS and cross-region replication, keeping headroom in each region. Slow work goes through a message queue to workers that scale on queue depth. I add centralized logs, golden-signal metrics, tracing and SLO-based alerts, with CI/CD and infrastructure as code. Finally, when one primary can't handle the writes, I shard on user_id, using consistent hashing to make resharding cheap and caching to handle hot keys."

⬅️ [12](12-database-sharding.md) · ➡️ [14 — Mock interview walkthrough](14-mock-interview-walkthrough.md)
