# 04 — Load Balancer

## The idea

A load balancer **spreads incoming traffic across a pool of web servers** (the load-balanced set). Users talk only to the load balancer; servers are hidden on private IPs.

> **Bank analogy:** the receptionist sends each customer to a free counter. If a counter closes, the receptionist stops sending people there. Customers never need to know how many counters exist.

```mermaid
flowchart TD
    U["Users"] --> DNS["DNS<br/>mysite.com → 88.88.88.1"]
    U -- "public IP 88.88.88.1" --> LB["Load balancer"]
    LB -- "private IP 10.0.0.1" --> S1["Server 1"]
    LB -- "private IP 10.0.0.2" --> S2["Server 2"]
```

## How it works

1. DNS now returns the **load balancer's public IP**, not a web server's IP.
2. Users connect to the load balancer. Web servers are **not reachable from the internet**.
3. The load balancer talks to servers over **private IPs** (reachable only inside the network) → better security, one guarded entry door.

## What it solves

| Before | After |
|--------|-------|
| Server dies → site down | **Failover:** traffic goes to the healthy server; add a replacement later |
| Too much traffic → slow / failing | **Scale:** add servers to the pool; LB starts sending them traffic automatically |

## How does the LB know a server is down? Health checks

```mermaid
sequenceDiagram
    participant LB as Load balancer
    participant S1 as Server 1
    participant S2 as Server 2
    loop every few seconds
        LB->>S1: GET /healthz
        S1-->>LB: 200 OK
        LB->>S2: GET /healthz
        S2--xLB: timeout (x3)
    end
    Note over LB,S2: S2 marked unhealthy, removed from pool
    Note over LB,S1: all traffic now goes to S1
```

Detection is not instant: e.g., 10 s interval × 3 failures ≈ 30 s during which some requests may fail. Client retries soften this.

## Load-balancing algorithms

| Algorithm | How | Best when |
|-----------|-----|-----------|
| Round robin | Take turns | Requests are similar in cost |
| Least connections / least outstanding requests | Send to the least busy | Request durations vary (e.g., LLM inference) |
| IP hash / consistent hashing | Same client → same server | Per-server cache or affinity |

## L4 vs L7

| | L4 (transport) | L7 (application) |
|---|----------------|------------------|
| Sees | IP + port | HTTP path, headers, cookies |
| Can do | Fast TCP/UDP forwarding | Path routing, TLS termination, retries |
| Examples | AWS NLB, IPVS, Maglev | AWS ALB, Nginx, Envoy, HAProxy |

## Is the load balancer itself a SPOF?

Managed LBs (ALB, GCP LB) are distributed across many machines and zones. If you self-host Nginx/HAProxy, run **two** (active-passive with a floating IP via keepalived, or active-active behind DNS/anycast).

## The remaining problem

The web tier now has redundancy and failover. The **data tier still has one database** — no failover, no redundancy.

**Next fix:** database replication → [05](05-database-replication.md).

## DevOps / SRE lens

| Concept | Your world |
|---------|-----------|
| Load balancer | AWS ALB/NLB, GCP LB, Nginx, HAProxy, Envoy |
| Load-balanced set | Target group; Kubernetes Service endpoints |
| Health check | ALB health check path; Kubernetes **readiness probe** |
| Add servers | Auto Scaling Group; HPA |
| Public vs private | LB in public subnet; EC2/pods in private subnets |

**Real incidents worth mentioning:**
- **Shallow health check lies:** `/healthz` returned 200 while the DB connection was broken → LB kept sending traffic to a broken pod. Readiness should check critical dependencies — but not so strictly that a slow shared DB marks **every** pod unhealthy at once.
- **Errors during deploys:** pods killed with requests in flight. Fix: **connection draining** (ALB deregistration delay; K8s `preStop` hook + `terminationGracePeriodSeconds`).
- **Capacity:** two servers at 70% CPU is unsafe — if one dies the other gets 140% → cascading failure. Plan **N+1**.

## AI-infra angle

LLM requests vary from 1 s to 60 s. Round robin overloads some GPU servers while others idle. Route on **least outstanding requests / queue depth / KV-cache usage**, and consider prefix-aware routing for cache hits.

## Interview questions

1. **A web server dies. What happens?** Health checks fail, LB removes it, remaining servers take the load. A few requests fail during detection; retries and short intervals reduce that.
2. **Shallow vs deep health checks?** Liveness: shallow (is the process alive). Readiness: check critical dependencies, but avoid making all pods unhealthy when a shared dependency is slow.
3. **ALB or NLB?** ALB for HTTP routing, TLS termination, path rules. NLB for extreme throughput, TCP/UDP, static IPs.
4. **Zero-downtime deploy behind an LB?** Rolling: new instance passes health checks before getting traffic; old one is deregistered and drained, then stopped. Or blue/green: switch the LB to a fully ready new set.

## 30-second interview answer

> "I put a load balancer in front with a public IP and keep web servers on private IPs. The LB health-checks each server; if one fails it stops sending traffic there, and if traffic grows I add servers and the LB uses them automatically. That gives the web tier redundancy and automatic failover. The LB itself is managed and multi-AZ. What's left is the single database, which I'll fix with replication."

⬅️ [03](03-vertical-vs-horizontal-scaling.md) · ➡️ [05 — Database replication](05-database-replication.md)
