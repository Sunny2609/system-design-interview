# 03 — Vertical vs Horizontal Scaling

## Definitions

```mermaid
flowchart LR
    subgraph V["Vertical scaling (scale up)"]
        v1["Small server"] --> v2["Bigger server<br/>more CPU / RAM"]
    end
    subgraph H["Horizontal scaling (scale out)"]
        h1["Server"]
        h2["Server"]
        h3["Server"]
        h4["Server"]
    end
```

| | Vertical (scale up) | Horizontal (scale out) |
|---|---------------------|------------------------|
| How | Add CPU / RAM / disk to the same machine | Add more machines |
| Simplicity | Very simple | Needs load balancer + stateless app |
| Limit | Hard hardware ceiling | Practically unlimited |
| Failure | Still one machine → **SPOF** | Others keep serving |
| Cost at the top end | Very expensive | Commodity machines |
| Change | Often needs a **restart** (downtime) | Add/remove without downtime |

> **Shop analogy:** vertical = make one employee stronger (there's a limit, and if they're sick the shop closes). Horizontal = hire more employees (one on leave, others cover).

## When to use which

- **Low traffic, early stage:** vertical is fine — simplicity wins.
- **Databases:** vertical scaling goes surprisingly far (a single strong primary plus replicas). Sharding is hard, so scale up first.
- **Large, user-facing web tier:** horizontal, always.

## The remaining problem

Users still hit **one web server directly**. If it goes offline, the site is down. If too many users arrive, responses slow or connections fail.

**Next fix:** a load balancer → [04](04-load-balancer.md).

## DevOps / SRE lens

| Concept | Your world |
|---------|-----------|
| Vertical | Bigger EC2 instance type (t3.large → m5.4xlarge), Kubernetes **VPA**, bigger RDS class |
| Horizontal | Auto Scaling Group, Kubernetes **HPA**, more replicas |
| Hidden cost of vertical | Resizing an instance or VPA updating requests usually **restarts** it |
| Pre-requisite for horizontal | The app must be **stateless** ([08](08-stateless-web-tier.md)) |

⚠️ Don't run HPA and VPA on the **same metric** (e.g., CPU) for the same workload — they fight each other.

## AI-infra angle

- **Vertical:** a bigger GPU (more memory) is sometimes mandatory — model weights + KV cache must fit in GPU memory, or you must split the model across GPUs (tensor parallelism).
- **Horizontal:** more model replicas behind a router to serve more users.

## Interview questions

1. **When is vertical scaling the right call?** Early stage, or for databases where sharding is complex. Many companies run one large primary for years — with a failover plan.
2. **HPA vs VPA?** HPA changes the **number** of pods; VPA changes each pod's **CPU/memory requests** (restarts pods). Don't drive both from the same metric.
3. **Why is horizontal scaling preferred for large systems?** No hard ceiling, no single point of failure, cheaper commodity hardware, and changes without downtime.

## 30-second interview answer

> "Vertical scaling adds CPU and RAM to one machine — simple, but it has a hard limit, it's still a single point of failure, and resizing usually means downtime. Horizontal scaling adds more machines, which removes the ceiling and the SPOF but needs a load balancer and a stateless app. For the web tier I scale horizontally; for the database I scale vertically first and shard only when I must."

⬅️ [02](02-separate-database.md) · ➡️ [04 — Load balancer](04-load-balancer.md)
