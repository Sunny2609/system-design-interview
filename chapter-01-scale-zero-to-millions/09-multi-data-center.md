# 09 — Multiple Data Centers (Multi-Region)

## The idea

Users are now spread across countries and cities. To improve **availability** and **latency**, run the full stack in **more than one data center (DC) / region**.

> **Cloud kitchen analogy:** a food brand runs kitchens in Mumbai and Hyderabad. Mumbai orders go to the Mumbai kitchen, Chennai orders to Hyderabad. If the Mumbai kitchen shuts down, Hyderabad takes **all** orders — but only if (1) someone redirects orders, (2) Hyderabad has Mumbai's customer data and pending orders, and (3) both kitchens follow the same menu. Those are exactly the three challenges below.

## Normal operation: GeoDNS

**GeoDNS** returns a **different IP depending on the user's location**, so each user reaches the nearest DC.

```mermaid
flowchart TD
    G["GeoDNS<br/>(location-based answers)"]
    MU["Mumbai users"] -- "ask DNS" --> G
    CU["Chennai users"] -- "ask DNS" --> G
    MU --> DC1["DC 1: Mumbai<br/>LB · web · cache · DB"]
    CU --> DC2["DC 2: Hyderabad<br/>LB · web · cache · DB"]
    DC1 <-. "data replication" .-> DC2
```

## Failover: one DC goes down

All traffic is redirected to the healthy DC.

```mermaid
sequenceDiagram
    participant U as Mumbai users
    participant G as GeoDNS + health checks
    participant M as DC 1 Mumbai
    participant H as DC 2 Hyderabad
    Note over M: 10:00 major outage
    G->>M: health check
    M--xG: failed (repeatedly)
    Note over G: 10:01 stop answering with Mumbai IP
    U->>G: What is the IP?
    G-->>U: Hyderabad IP
    U->>H: 10:02–10:05 traffic shifts (as DNS TTLs expire)
```

Two things the basic diagram hides:
1. **DNS TTL delays failover.** With a 5-minute TTL, some clients keep hitting the dead DC for up to 5 minutes. Keep failover records at 30–60 s, or use anycast global load balancers (no TTL wait).
2. **The surviving DC must have capacity.** Two DCs at 70% each → one fails → the survivor gets 140% → it fails too (full outage). Each DC needs headroom to carry everything, or very fast autoscaling plus load shedding.

## The three challenges

| # | Challenge | Problem | Fix | Tools |
|---|-----------|---------|-----|-------|
| 1 | **Traffic redirection** | Who sends users to the right DC, and away from a dead one? | GeoDNS / global LB + health checks | Route 53 latency/geo/failover routing, GCP Global LB, AWS Global Accelerator, Cloudflare |
| 2 | **Data synchronization** *(hardest)* | After failover, the user's data may not exist in the other DC | Replicate data across DCs (usually async) | Aurora Global DB, DynamoDB Global Tables, S3 CRR, Kafka MirrorMaker |
| 3 | **Test and deployment** | DCs drift to different versions/configs; failover changes behavior | Automated, identical deployments; test in every location | Terraform modules, Argo CD ApplicationSets, CI/CD |

**Why data sync is hardest:** the other two are solved with tooling; data always forces a trade-off between speed and consistency.

> **Priya's lost order:** Priya (Chennai) orders at 10:00:00 in Hyderabad. Async replication runs ~2 s behind. Hyderabad fails at 10:00:01; Priya is sent to Mumbai, which never received her order — it looks "missing". That's **RPO > 0** across regions.

**Deploy safely:** never deploy to all regions at once. Region-by-region (wave) rollouts limit the **blast radius** of a bad release.

## Active-active vs active-passive

| | Active-active | Active-passive |
|---|---------------|----------------|
| Normal day | All DCs serve traffic | One serves, one on standby |
| Failover | Fast (already running) | Slower (standby warms up) |
| Cost | Higher | Lower |
| Hard part | Write conflicts if both regions accept writes | Standby must be tested regularly or it fails when needed |

DR strategy ladder (cheapest → fastest recovery): **backup & restore → pilot light → warm standby → multi-site (active-active)**.

## Why decouple next?

> "To scale further, decouple components so they can be scaled independently."

**Coupled** = tied together: to scale one part you must scale both; if one stalls, the other stalls.
**Decoupled** = connected through a buffer (a queue), so each side scales and fails on its own. Explained fully in [10](10-message-queue.md).

## SRE lens

- Run **DR drills / game days**: actually drain a region and measure real RTO and RPO. An untested DR plan is not a plan.
- Monitor replication lag between regions; alert before it threatens the RPO.
- Keep infra identical with Terraform; detect drift.

## AI-infra angle

- GPU capacity differs by region and is often scarce — route inference to regions **with GPU capacity**, not just the nearest one.
- Pre-stage **model weights** (many GB) in every region; otherwise failover waits for huge downloads.
- **Data residency** laws (e.g., India's DPDP Act) can restrict which region user prompts may be processed in, which constrains failover targets.

## Interview questions

1. **A whole region fails. Walk through it.** Health checks fail → DNS/global LB shifts traffic (TTL delay) → survivor scales or uses headroom → promote DB replica there → accept RPO loss for async → later reconcile and fail back.
2. **We failed over and the second region also died.** Insufficient capacity headroom. Plan N+1 at the region level; shed load early.
3. **How do you know DR works?** Scheduled game days that measure RTO/RPO against targets.
4. **Keep two regions consistent in infra and code?** Same Terraform modules with per-region variables, GitOps, same image, region-by-region rollout.
5. **Route 53 failover setup?** Health checks on each region's endpoint, latency/failover routing policy, short TTL.

## 30-second interview answer

> "I run the stack in two regions and use GeoDNS to send users to the nearest one. If a region fails, health checks shift traffic to the other — after the DNS TTL, so I keep it short. The three challenges are traffic redirection, data synchronization and consistent deployments. Data is the hardest: I replicate across regions, usually async, so I accept a small RPO. Each region keeps enough headroom to absorb the other's traffic, and we test it with regular DR drills."

⬅️ [08](08-stateless-web-tier.md) · ➡️ [10 — Message queue](10-message-queue.md)
