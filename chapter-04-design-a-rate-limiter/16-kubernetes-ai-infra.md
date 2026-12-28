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


---

# Deep dive — deploy, scale and operate the limiter on Kubernetes

## 1. A concrete deployment model

Imagine an existing Kubernetes-based API platform. The cloud edge sends traffic to a gateway Deployment. It proxies to backend Services using authenticated IDs and route metadata. A separate rate-limiter Deployment exposes an internal ClusterIP Service. A managed Redis-compatible deployment or dedicated in-cluster state system stores quota data. The limiter replicas themselves do not own durable user quota state, aside from explicitly degraded local guards. They own read-only policy snapshots, connection pools, logs and decision RPC handling.

```mermaid
flowchart TD
    LB["External LB"] --> G["Gateway Deployment across zones"]
    G --> GS["Internal limiter Service"]
    GS --> L1["Limiter pod AZ A"]
    GS --> L2["Limiter pod AZ B"]
    GS --> L3["Limiter pod AZ C"]
    L1 --> R[("Redis primary/shards")]
    L2 --> R
    L3 --> R
    R -.-> RR[("Redis replica in separate failure domain")]
    G -->|"allowed original request"| B["Backend Service"]
    B --> P["Application pods"]
    O["Prometheus / traces"] -.-> G
    O -.-> L1
    O -.-> P
    C["Versioned configuration"] -.-> L1
    C -.-> L2
    C -.-> L3
```

The gateway is one enforcement point. There may also be a coarse edge layer to protect gateway capacity and in-process concurrency guards at the backend. Network access to the Redis service and decision RPC should be limited to authorized workloads. Manage credentials with your chosen secret-management system; do not place them in plain-text rate policy files. Kubernetes NetworkPolicy support depends on the networking implementation. Set resource requests/limits based on load testing, define topology placement and ensure enough nodes survive planned failure domains.

## 2. Why HPA cannot replace admission control

Suppose ten pods are ready and can each serve 1,000 RPS within SLO under a known request mix. Traffic jumps from 8k to 50k RPS. Kubernetes HPA observes metrics and calculates desired replica count, but new replicas do not serve immediately. Scheduling, node availability, image pulls, startup, readiness, cache warming and GPU model loading can delay the capacity. If all requests are admitted during that delay, the existing pods receive up to five times their measured workload.

A rate policy can constrain demand immediately. If the safe target is 8k RPS, it initially admits close to that target and rejects some excess, retaining headroom. When new replicas become ready and dependencies can tolerate higher traffic, an approved capacity-aware policy can gradually raise admission. Do not independently scale rate limiter pods and assume their local limits aggregate to a fixed global number. If every pod uses an emergency fallback of 1,000/s, ten pods grant 10k/s, twenty grant 20k/s. The budget must be allocated or sized for a maximum participant count.

Similarly, HPA may react to CPU, memory or external/custom metrics. If the limiter successfully sheds traffic, backend CPU might remain stable rather than showing the full latent demand, so autoscaler metrics may need to incorporate eligible demand and protection state. But rejected RPS includes abusive or quota-exhausted traffic and should not blindly cause unlimited scaling. Use workload-aware signals, bounds, and cost limits.

## 3. Readiness, liveness and rollout behavior

For a decision service, liveness should primarily detect whether the process is stuck or unable to recover internally. If it simply fails whenever Redis is unreachable, a Redis outage can cause all pods to restart simultaneously, increasing reconnection pressure. Readiness communicates whether the instance can receive traffic under its defined operating contract. If the instance has a safe fallback, it may remain ready but must expose degraded status; if it cannot safely decide, fail readiness or return a controlled unavailable result according to traffic strategy. Be careful that marking every pod unready removes the entire Service and can produce different client errors.

For a rollout, define minimum healthy service capacity, max unavailable, adequate surge budget, PodDisruptionBudget where appropriate for voluntary disruptions, zone spreading and connection draining. PDBs do not stop involuntary node/zone failures. HPA and rollout configuration must preserve enough healthy replicas for the expected workload. Include dependency pool limits. A surge of new pods all opening hundreds of Redis connections can create a connection storm. Use pooling, controlled initial connections and stabilization rather than a connection per request.

Example diagnostic commands in an authorized cluster:
```bash
kubectl get deploy,pods,svc,endpointslices -n platform
kubectl get hpa -n platform
kubectl describe deployment rate-limiter -n platform
kubectl get pods -n platform -l app=rate-limiter -o wide
kubectl logs -n platform deployment/rate-limiter --since=10m --tail=200
kubectl get events -n platform --sort-by=.lastTimestamp
```
Substitute actual namespace/labels. Inspect all relevant replicas, rollout events, readiness and state dependency metrics. The deployment log may show only a selected pod; use appropriate centralized telemetry.

## 4. What a service mesh or API gateway brings

A gateway or mesh can apply coarse resource and request policies uniformly in the traffic path. Envoy's external HTTP rate limit filter illustrates a call to a configured decision service using route descriptors. A local filter can provide a quick per-instance guard. Combining filters must have deliberate order and semantics: local rejection can avoid state-store traffic, global decision is required for shared quota, and both may influence visible status and headers. Product configuration fields and behavior vary by version and setup, so the illustrative rules in this repo are not vendor manifests. Use actual gateway and environment documentation before deploying.

A cloud service may already provide rate-limiting functionality with approximate, regional or specific identity semantics. Choosing that service can avoid maintaining infrastructure if its contract meets your need. A custom decision service makes sense for specialized weighted rules, shared cross-workload policy, or detailed observability, but it adds operational cost. In interviews explain why you need customization.

## 5. NVIDIA-oriented example: admission for an inference platform

Use a model-serving gateway with two tenants. Tenant A sends 100 short requests/s. Tenant B sends 10 long requests/s. Suppose short requests estimate 100 input/output tokens each; long requests estimate 4,000 tokens each. Work demand: A about 10,000 tokens/s, B about 40,000 estimated tokens/s. B makes fewer requests but consumes more estimated work. A pure RPS quota can therefore be unfair and overload a model server.

Enforce multiple independent constraints:
- A request cap limits per-request front-end overhead.
- A tenant work budget uses validated estimated token/cost units and a burst size.
- Concurrency and memory-aware admission protects active sequences/KV cache.
- Per-model guard reflects tested throughput, batch scheduling and GPU memory pressure.
- Queue length and age bound waiting time; streaming generation has token/time limits.
- A job's actual usage is reconciled with estimated reservations when required by the charging contract.

If an operation reserves 2,000 tokens and actually generates 800, refunds may be appropriate for commercial accounting but should be reconciled safely against the reservation and side-effect outcome. For infrastructure protection, the prefill and partial generation still used resources; do not automatically equate cancelled client response with unused compute. A request may continue executing after client disconnect unless cancellation reaches the model server. Protect resource occupancy until truly released.

```mermaid
flowchart TD
    C["Inference client<br/>tenant + model"] --> G["Trusted gateway"]
    G --> R["Per-request and work-unit quotas"]
    R --> M{"Model concurrency / memory has capacity?"}
    M -->|Yes| W["Bounded scheduler + batch"]
    M -->|No| F["Reject or explicit bounded queue"]
    W --> GPU["Model-serving GPU replicas"]
    GPU --> U["Actual usage + completion/cancellation"]
    U -.-> L["Usage reconciliation / resource release"]
    U -.-> O["TTFT, inter-token latency, queue age"]
```

Token counts are an imperfect proxy. Cost per token differs by model architecture, prompt prefill versus decode, batch composition, sequence length and hardware. Benchmark each workload class, including long inputs and streaming. For SRE monitoring, compare estimated/actual costs without exposing prompts, observe p99 time to first token, end-to-end latency, inter-token latency, active sequences, queue age, GPU memory and utilization. If GPU utilization is low but queues rise, inspect scheduler constraints, memory availability and request mix rather than only scaling blindly.

**Practice prompt:** “The cluster meets average throughput but long-context requests cause small requests to miss SLO.” Discuss resource isolation by workload class, bounded batch waiting, tenant cost budgets, separate concurrency caps, queue age and measured scheduler limits. This is a plausible AI platform design exercise, not a claim about an actual company interview.

Next: [17 — Observability](17-observability.md).
