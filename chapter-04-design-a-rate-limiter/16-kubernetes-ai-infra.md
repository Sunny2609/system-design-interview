# 16 — DevOps, Kubernetes and AI Infrastructure Lens

## HPA is supply; rate limiting is demand

Assume ten ready backend pods sustain 1,000 RPS each under test. Traffic jumps from 8k to 50k RPS. At t=0 only 10k capacity exists. Scheduling, node provisioning, image pulls, startup, JIT/warm-up and readiness all add delay. HPA may scale toward 50+ replicas, but existing pods and DB are vulnerable in the meantime.

```mermaid
flowchart TD
    U["Spike: 50k RPS"] --> G["Gateway admission guard"]
    G -->|Bounded admitted traffic| B["Ready backend pods"]
    G -->|Excess| R["429 / 503"]
    M["HPA: demand / saturation metric"] --> S["Create pods"]
    S --> W["Startup + readiness"]
    W --> B
    B -. "Measured healthy capacity" .-> G
```

Adaptive budgets must be conservative, smoothed and based on tested capacity plus downstream constraints. HPA should not blindly use rejected traffic as an instruction to scale without resource economics. Use readiness, PDBs, topology spread, controlled rollouts and connection draining. Liveness should avoid restarting every limiter replica because of a shared Redis failure. Readiness semantics should match whether the replica can still serve a defined fallback. Pool connections; scaling gateway replicas can create a Redis connection storm.

## Deployment choices

| Layer | Candidate examples (not interchangeable configuration) |
|---|---|
| Cloud edge | Cloud WAF / load balancer rules |
| Kubernetes L7 | Envoy-based gateway, NGINX, Kong or service mesh policy |
| Global decision | Custom service + Redis; verify specific gateway integration |
| Storage | Managed Redis-compatible service or carefully operated cluster |
| Monitoring | Prometheus/Grafana, OpenTelemetry |
| CI/CD | CI validation + GitOps, progressive rollout |

See [illustrative rules](examples/rate-limit-rules.yaml). These notes do not assume an exact provider implementation nor supply a deployable Kubernetes manifest without a chosen gateway and policy schema.

## AI/ML platform interview angle

A GPU inference request is not homogeneous. A small prompt with short generation can cost little; a long context and long generation can occupy KV cache and compute far longer. A flat 100 RPS quota can admit too much work.

```mermaid
flowchart LR
    C["Tenant request"] --> T{"Weighted token / quota budget"}
    T --> Q{"Queue age / depth cap"}
    Q --> I{"GPU concurrency + memory guard"}
    I --> M["Model serving replicas"]
    M --> O["Streaming output / usage settlement"]
    T -->|Denied| R["429"]
    Q -->|Full| S["503 / 429"]
    I -->|Unavailable| S
```

Use per-tenant request and work-unit quota (estimated prompt+max output tokens, model cost weights), global model admission, concurrency/KV-capacity guards, bounded queue age and deadline-aware scheduling. Reserve estimated credits then reconcile actual usage where required; handle cancellation and unknown output length. Fairness between small and large requests may require separate classes. Protect embeddings, training submissions and inference separately. GPU autoscaling is often slower because model loading and scarce resources impose warm-up and provisioning constraints.

Metrics: TTFT (time to first token), end-to-end request latency, inter-token latency, generated tokens/s, queue age, active sequences, GPU utilization, memory pressure and quota rejection by model/tenant tier (bounded labels). Do not rely solely on GPU utilization; queuing may be the first symptom.

**NVIDIA-style practice question:** “Design admission for a shared inference service.” Explain heterogeneous cost, tenant isolation, batching trade-offs, memory guarding, quota policy and graceful rejection. This is a practice scenario, not a reported interview question.

Next: [17 — Observability](17-observability.md).
