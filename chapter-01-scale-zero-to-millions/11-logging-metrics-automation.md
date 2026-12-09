# 11 — Logging, Metrics, Monitoring and Automation

## The idea

On a small site with a few servers, these are good practice. At scale they are **essential** — you cannot see, debug or operate hundreds of moving parts by hand.

```mermaid
flowchart LR
    subgraph Sys["Running system"]
        A["Web servers"]
        B["Workers"]
        C["DB / cache / queue"]
    end
    A --> L["Logs<br/>(what happened)"]
    B --> L
    C --> M["Metrics<br/>(how much / how fast)"]
    A --> M
    A --> T["Traces<br/>(where time went)"]
    L --> O["Dashboards + alerts"]
    M --> O
    T --> O
    O --> AU["Automation<br/>(CI/CD, IaC, runbooks)"]
```

## 1. Logging

Error logs reveal problems. You can read logs per server, or — at scale — ship them to a **central** system for search.

- 50 pods, one is failing → running `kubectl logs` on each is hopeless; pods that died took their logs with them.
- Ship with Fluent Bit / Vector → **Loki, Elasticsearch/OpenSearch, CloudWatch, Datadog**.
- Use **structured logs** (JSON) with a request/trace ID so one request can be followed across services.
- Control cost: retention tiers, sampling debug logs, dropping noise.

## 2. Metrics

| Level | Examples | Tools |
|-------|----------|-------|
| Host | CPU, memory, disk I/O | node_exporter, CloudWatch |
| Aggregated / tier | DB tier latency, cache hit ratio, queue depth | Prometheus + Grafana |
| Business | Daily active users, retention, revenue, orders/minute | Business dashboards |

What SREs add on top:
- **Golden signals** per service: **latency, traffic, errors, saturation**. (RED for services: rate, errors, duration. USE for resources: utilization, saturation, errors.)
- **Alert on symptoms, not causes:** page on "5% of users get errors" or "SLO burning fast", not on "CPU 80%".
- **Business metrics are great alarms:** "orders per minute dropped 50%" often catches problems before any technical alert.
- **Cardinality:** never put user IDs or request IDs in metric labels.

## 3. Traces

When one request crosses 10 services, a **distributed trace** (OpenTelemetry → Jaeger / Tempo) shows which hop was slow. **Logs + metrics + traces** are the three pillars of observability.

## 4. SLIs, SLOs and error budgets

```mermaid
flowchart LR
    SLI["SLI<br/>good events / total events"] --> SLO["SLO<br/>target, e.g. 99.9% over 28 days"]
    SLO --> EB["Error budget<br/>0.1% ≈ 40 min / month"]
    EB --> POL["Policy<br/>budget burnt → freeze features,<br/>fix reliability"]
```

- Example SLI: requests that succeed **and** finish under 300 ms ÷ all requests.
- **Burn-rate alerts:** page when the budget is being consumed fast (e.g., 14.4× over 1 h), ticket when slow (e.g., 1× over 3 days).

## 5. Automation

As the system grows, automate everything repeatable:
- **Continuous integration:** every check-in is built and tested automatically, catching problems early.
- **Continuous delivery:** automated deploys with canaries and automatic rollback (Argo CD, Argo Rollouts, Spinnaker).
- **Infrastructure as code:** Terraform / Pulumi so every region is identical and reviewable.
- **Runbooks as code:** common fixes (restart, scale, failover) scripted and triggered safely.

> Interview tip: quantify your own wins — "we cut deploy time from 2 hours to 15 minutes" or "we reduced pages by 60% by moving to SLO burn-rate alerts".

## Incident management (what interviewers expect from an SRE)

1. **Detect** (SLO alert) → 2. **Mitigate first** (rollback, failover, drain, scale) → 3. **Communicate** (incident commander, status updates) → 4. **Root cause later** → 5. **Blameless postmortem** with owned action items.

## AI-infra angle

- GPU metrics via **DCGM exporter**: utilization, memory, temperature, ECC/XID errors.
- LLM serving SLIs: **time to first token (TTFT)**, **inter-token latency**, queue time, tokens/second, error rate.
- Model quality drifts silently — add evaluation and drift monitoring, not just uptime.

## Interview questions

1. **Why centralize logs?** Pods die with their logs; manual search across hundreds of servers is impossible; need retention, search and correlation.
2. **What do you alert on?** User-facing symptoms and SLO burn rate, with runbooks; dashboards (not pages) for causes like CPU.
3. **Define an SLO for this web app.** 99.9% of requests succeed in under 300 ms over 28 days; error budget ≈ 40 minutes; burn-rate alerting.
4. **How do you deploy safely at scale?** CI tests → canary (1% → 10% → 50% → 100%) with automated analysis on SLIs → automatic rollback → region-by-region rollout.

## 30-second interview answer

> "At this scale I centralize structured logs, collect golden-signal metrics per tier plus business metrics like orders per minute, and add distributed tracing. I define SLOs and alert on burn rate rather than CPU. Everything is automated: CI on every commit, canary deploys with automatic rollback, and infrastructure as code so every region is identical."

⬅️ [10](10-message-queue.md) · ➡️ [12 — Database sharding](12-database-sharding.md)
