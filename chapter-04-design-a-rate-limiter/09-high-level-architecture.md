# 09 — High-Level Architecture and Request Flow

## Evolve the design

V1: an in-process counter. Works for one instance, but if a user alternates among three independent replicas with limit=5, up to 15 calls may be admitted in the same aligned window. HPA multiplies that problem.

V2: share state in Redis while keeping gateway/decision replicas stateless with respect to authoritative quota state. V3: atomic transitions, versioned policy distribution, safe fallback, availability zones, observability and load tests.

```mermaid
flowchart LR
  U["Same user"] --> LB["Load balancer"]
  LB --> A["Pod A, local limit 5"]
  LB --> B["Pod B, local limit 5"]
  LB --> C["Pod C, local limit 5"]
  A -.-> X["Potential total 15"]
  B -.-> X
  C -.-> X
```

## Reference architecture (single region)

```mermaid
flowchart TD
  U["Client"] --> LB["Cloud LB / WAF"]
  LB --> G1["Gateway A"]
  LB --> G2["Gateway B"]
  G1 --> R1["RL replica A"]
  G2 --> R2["RL replica B"]
  P["Reviewed rules"] --> C["Local policy caches"]
  C --> R1
  C --> R2
  R1 <-->|"Evaluate and update"| DB[("Redis primary")]
  R2 <-->|"Evaluate and update"| DB
  DB -. "async replication" .-> RP[("Replica / failover")]
  R1 -. "Decision" .-> G1
  R2 -. "Decision" .-> G2
  G1 -->|Allowed| S["Backend Kubernetes Service"]
  G2 -->|Allowed| S
  S --> B1["Backend pod A"]
  S --> B2["Backend pod B"]
  G1 -->|Denied| H["429 / 503"]
  G2 -->|Denied| H
```

The gateway is the enforcement point and receives the decision RPC response; the limiter does not need to proxy payloads to the backend. Redis replicas provide availability/recovery but must not be used as stale authoritative readers. Replication may lose latest updates during failover.

## Request flow (balance endpoint)

Policy: approximate 100 requests/min/user. Authenticate or otherwise derive a trustworthy identity. Pick policy ID balance-read and normalized route GET:/v1/balance. Query local rules cache. At t=30s into the window, previous=80, current=30. Estimate=30+80×0.5=70. With projected check, 71≤100, admit and atomically update current to 31. Forward to backend. Return actual backend response, not automatically 200. If quota exhausted, 429 without forwarding. Dependency failure is a separate outcome.

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway
    participant L as Limiter service
    participant P as Local policy cache
    participant R as Redis
    participant B as Backend
    C->>G: GET /v1/balance
    G->>G: Authenticate + normalize route
    G->>L: Check(identity, rule, attempt ID, cost)
    L->>P: Lookup versioned policy
    P-->>L: Limit, window, algorithm
    L->>R: Atomic decision script
    R-->>L: Allow or deny, counters/hint
    L-->>G: Decision
    alt Allowed
        G->>B: Forward original request
        B-->>G: Business response
        G-->>C: Response
    else Confirmed quota denial
        G-->>C: 429 + Retry-After if known
    else Decision unavailable
        G-->>C: Degraded policy or 503
    end
```

## Control plane versus data plane

Policy publishing (Git, validation, review, config push and audit) is the control plane; request decisions are data plane. No GitHub, Kubernetes API server, or slow database read on each request. Use locally cached last-known-good policies, record version, and specify how long stale rules are allowed. A bad policy can take out a healthy backend by rejecting everyone, so progressive rollout matters.

## Illustrative internal API (not a standard)

```json
{
  "policy_id": "balance-read",
  "subject": "tenantA/userHash",
  "route": "GET:/v1/balance",
  "attempt_id": "unique-admission-attempt",
  "cost": 1
}
```

Response fields: decision (allow, quota_denied, unavailable), policy version, remaining estimate if meaningful, retry-after delay if known. Authenticate internal requests; protect the API from untrusted direct calls. Deadline and dependency latency budget must be shorter than the user-facing request budget.

## Failure-mode primer

| Failure | Impact | Initial strategy |
|---|---|---|
| Limiter pod dies | RPC fails or is retried | HA replicas; bounded deadline; account for ambiguous state |
| Redis timeout | Decision unknown, possibly applied | Distinguish unavailable; endpoint fallback; avoid blind repeat |
| Redis failover | Recent state may be missing | Quantify acceptable over-admission, stricter risk policy |
| Local policy stale | Replicas enforce different thresholds | Version health, last-known-good expiry policy |
| Hot global key | One shard overloaded | Local emergency caps; budget allocation design, deferred deep dive |

## Fail open / fail closed / degraded mode

Fail open admits despite dependency failure, preserving availability but exposing backend. Fail closed rejects when a safe decision cannot be made, protecting critical operations at availability cost. Bounded local fallback is a middle ground. If measured backend safe limit is 15k RPS and at most 10 fallback instances exist, a coarse fixed allocation ≤1,500 RPS each can protect steady aggregate traffic (bursts and concurrency also need limits). Autoscaling or uneven routing invalidates naïve per-replica assumptions. Do not claim exact global quota under degraded mode.

**30-second answer:** “I enforce policy at the gateway, use stateless decision replicas with cached rules and an atomic shared Redis state transition. I distinguish quota denial from unavailable decision, keep dependencies bounded by deadlines, and design endpoint-specific fallback.”

Next: [10 — Redis state](10-redis-state.md).
