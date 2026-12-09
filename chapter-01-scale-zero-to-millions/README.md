# Scaling From Zero to Millions of Users — System Design Notes (SRE / DevOps / AI Infra lens)

> Study notes and interview playbook for **"Scale from zero to millions of users"** (Chapter 1 of *System Design Interview – An Insider's Guide, Vol. 1* by Alex Xu), rewritten in my own words and extended with **SRE, DevOps, Kubernetes, and AI-infra** perspectives.
>
> Goal: be able to design, draw, and defend this system **on paper in a 45–60 minute FAANG / MAANG system design round**.

---

## The one-picture summary

```mermaid
flowchart LR
    U["Users<br/>(web + mobile)"] --> DNS["GeoDNS"]
    U --> CDN["CDN<br/>(static assets)"]
    U --> LB["Load balancer"]
    LB --> W1["Web server 1<br/>(stateless)"]
    LB --> W2["Web server N<br/>(stateless)"]
    W1 --> C["Cache<br/>(Redis)"]
    W2 --> C
    W1 --> DB["Sharded DB<br/>(primary + replicas<br/>per shard)"]
    W2 --> DB
    W1 --> S["Session store<br/>(NoSQL / Redis)"]
    W1 --> Q["Message queue"]
    Q --> WK["Workers"]
    OBS["Logging · Metrics ·<br/>Monitoring · Automation"] -.-> W1
    OBS -.-> DB
```

*The whole stack above is deployed in **every data center / region**, and data is replicated between regions.*

---

## How the design evolves (the story you tell in an interview)

Every step exists because the previous design had a specific weakness. Learn the **"weakness → fix"** chain, not a list of boxes.

| # | Step | Weakness it fixes | File |
|---|------|-------------------|------|
| 0 | Interview framework | How to drive a 45–60 min round | [00-interview-framework.md](00-interview-framework.md) |
| 1 | Single server | Starting point | [01-single-server.md](01-single-server.md) |
| 2 | Separate the database | App and DB fight for resources; can't add web servers | [02-separate-database.md](02-separate-database.md) |
| 3 | Vertical vs horizontal scaling | One machine has hard limits and is a SPOF | [03-vertical-vs-horizontal-scaling.md](03-vertical-vs-horizontal-scaling.md) |
| 4 | Load balancer | Web server is a SPOF and gets overloaded | [04-load-balancer.md](04-load-balancer.md) |
| 5 | Database replication | Database is a SPOF; reads overload one DB | [05-database-replication.md](05-database-replication.md) |
| 6 | Cache | Repeated DB reads are slow and expensive | [06-cache.md](06-cache.md) |
| 7 | CDN | Static files travel far; origin overloaded | [07-cdn.md](07-cdn.md) |
| 8 | Stateless web tier | Sessions in server memory block autoscaling | [08-stateless-web-tier.md](08-stateless-web-tier.md) |
| 9 | Multiple data centers | A whole region can fail; global users are far away | [09-multi-data-center.md](09-multi-data-center.md) |
| 10 | Message queue | Slow work couples and slows the web tier | [10-message-queue.md](10-message-queue.md) |
| 11 | Logging, metrics, automation | Can't see or operate a large system by hand | [11-logging-metrics-automation.md](11-logging-metrics-automation.md) |
| 12 | Database sharding | One primary can't hold all writes or all data | [12-database-sharding.md](12-database-sharding.md) |
| 13 | Final architecture + summary | Putting it all together | [13-final-architecture.md](13-final-architecture.md) |
| 14 | Full mock interview script | Rehearse the 45-min answer | [14-mock-interview-walkthrough.md](14-mock-interview-walkthrough.md) |
| 15 | Interview question bank | SRE + DevOps follow-ups with answers | [15-interview-question-bank.md](15-interview-question-bank.md) |
| — | Hands-on lab | See LB, stateless sessions, failover, queue, sharding | [labs/](labs/README.md) |

---

## Core concepts glossary (read first)

| Term | Meaning in one line |
|------|---------------------|
| **SPOF** | Single point of failure: a part whose failure stops the whole system |
| **Redundancy** | Keeping a spare copy ready (like a home inverter) |
| **Failover** | Switching to the spare when the main one fails (the inverter turning on) |
| **High availability (HA)** | Redundancy + automatic failover |
| **Web tier** | Servers that accept requests and run app code |
| **Data tier** | Servers that store data (databases) |
| **Stateless** | A server keeps no user data between requests; any server can serve anyone |
| **Replication** | Full synced **copies** of the same data (scales reads, gives HA) |
| **Sharding** | Splitting data into **pieces** across servers (scales writes and storage) |
| **TTL** | How long a cached answer (DNS, cache, CDN) stays valid |
| **RPO / RTO** | How much data loss / how much downtime is acceptable |

---

## How to use this repo

1. Read files **00 → 13** in order. Each one has: problem → concept → diagram → real-world DevOps/SRE mapping → failure modes → AI angle → interview questions.
2. After each file, **close it and redraw the diagram on paper** from memory.
3. Rehearse **[14-mock-interview-walkthrough.md](14-mock-interview-walkthrough.md)** out loud with a 45-minute timer.
4. Run the **[lab](labs/README.md)** to see load balancing, stateless sessions, failover, a queue and sharding actually work.
5. Use **[15-interview-question-bank.md](15-interview-question-bank.md)** for rapid-fire revision.

## Companion reading

| Topic | Also read |
|-------|-----------|
| Scalability, HA, redundancy | *Solutions Architect's Handbook* (3rd ed.) Ch 2 |
| n-tier, cache patterns, HA DB pattern | Same book, Ch 4 |
| Stateless vs stateful, queues, pub/sub | Same book, Ch 5 |
| DNS routing, LB, autoscaling, edge | Same book, Ch 6 |
| RPO/RTO, replication, DR strategies | Same book, Ch 8 |
| Deep theory (replication, partitioning) | *Designing Data-Intensive Applications* (Kleppmann), Ch 5–6 |
| SLOs, monitoring, incident response | Google *Site Reliability Engineering* + *SRE Workbook* (free at sre.google) |

---

## Push this repo to GitHub

```bash
cd system-design-zero-to-millions
git init
git add .
git commit -m "Chapter 1: scale from zero to millions of users"
git branch -M main
git remote add origin https://github.com/<your-username>/system-design-zero-to-millions.git
git push -u origin main
```

(Create an empty repo with the same name on GitHub first, without a README.)

---

> **Note:** These are personal study notes. All explanations and diagrams are my own; for the original material, read the book.
