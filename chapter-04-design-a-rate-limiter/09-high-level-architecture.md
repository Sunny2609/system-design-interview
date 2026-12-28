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


---

# Deep dive — end-to-end design from a request to a decision

## 1. The reference workload

Use the same single-region API platform through this chapter. Peak offered traffic is 50,000 requests/s. The gateway is horizontally deployed in several zones. Read policies are approximate rolling per-user quotas. Sensitive login paths use small exact rolling quotas during normal operation. A separate aggregate guard protects the backend, whose measured sustainable throughput under target latency is provisionally 20,000 admitted RPS in this example. Start with a 15,000 admitted RPS protective target and validate by load test. These assumptions intentionally make offered load higher than backend budget so denial is a normal outcome, not necessarily an incident.

Draw two flows: the **data plane**, which makes synchronous decisions; and the **control plane**, which distributes versioned policy. Avoid an arrow that makes the limiter itself proxy every application payload. The gateway enforces the result. This avoids turning the decision service into a second full HTTP reverse proxy.

```mermaid
flowchart TD
    subgraph Edge["Ingress"]
        U["Client"] --> LB["Cloud LB / coarse guard"]
        LB --> G["Gateway replicas"]
        G --> ID["Trusted identity + route match"]
    end
    subgraph Decisions["Decision service"]
        D["Limiter RPC endpoint"] --> RC["Local immutable rule snapshot"]
        D --> OP["Atomic state transition"]
        OP --> RS[("Redis authority")]
    end
    subgraph Data["Application"]
        S["Kubernetes Service"] --> P["Ready pods"]
        P --> DB[("DB / expensive dependencies")]
    end
    ID -->|"descriptor + cost + deadline"| D
    OP -->|"response through decision RPC"| G
    G -->|"allowed"| S
    G -->|"denied"| E["429 with known quota hint"]
    G -->|"unavailable"| F["Defined fallback or service error"]
    PR["Git PR + CI + rollout"] -.-> RC
    G -.-> OBS["Metrics / logs / spans"]
    D -.-> OBS
    P -.-> OBS
```

A real gateway can combine local and external rate limiting. For example, Envoy documents an HTTP rate-limit filter that calls a rate-limit service for matching route policies. Its configured failure behavior and status codes are product-specific. Do not assume gateway dependency errors always return 503 without configuring or translating them. Our generic architecture chooses a distinguishable dependency error response, not a universal gateway default.

## 2. Walk a specific accepted request

Request: authenticated user U17 in tenant T3 calls GET:/v1/balance. This request is illustrative, and private account details are not sent to the limiter.

1. The load balancer forwards to a healthy gateway. A coarse network/source guard may reject an extreme traffic pattern before expensive authentication.
2. The gateway verifies the principal and matches the normalized route. It selects the balance-read policy (stable ID), per-user descriptor and tenant descriptor. It propagates a deadline and a request correlation ID. The attempt ID identifies this admission operation; it is not a payment's business idempotency key.
3. The gateway checks inexpensive local protective limits as configured. It then sends a decision RPC. Its deadline is chosen within the original request's time budget.
4. The limiter reads a snapshot for the matching policy from memory. Example version v17 specifies a 100/min projected sliding-counter quota. There is no GitHub, policy database or Kubernetes API read in this hot path.
5. The limiter hashes the canonical identity/rule descriptor into a namespaced key. It calls a Redis Lua script at the authoritative primary with the key and validated limit/window parameters. The script derives current time, rotates state if necessary, and computes projected usage.
6. At t=90 seconds into the second aligned window, e=30, previous=80, current=30. Estimate=30+80×0.5=70. Projected usage=71, below threshold. The script increments current to 31, persists time/rotation state and TTL, and returns allow and a bounded estimated remaining quota if supported.
7. The decision service returns allow with policy version. The gateway completes the other required policies. If all pass, forward to the backend Kubernetes Service. The backend may still return any applicable business response or reject due to its own concurrency guard.
8. At the end, the gateway returns the backend response, optionally attaching documented quota information. The quota generally counts admission, even if the backend later returns a 500 or times out. Refunding failed calls automatically could allow repeated expensive/incomplete operations and create inconsistent charging. Define a separate business accounting model if required.

## 3. Walk a denied request

Same user, but previous=100, current=50 at e=30. Weighted estimate=100 and projected=101. Redis returns a definite denial without charging under accepted-only policy. The gateway must not call the backend. It returns 429 with a retry hint if the limiter can supply one. Match the body and headers to the precise contract. The client should use bounded backoff and respect the server delay. A retry is a fresh admission attempt; if another call was admitted in the meantime, the hinted time may not result in success.

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway
    participant L as Limiter
    participant R as Redis primary
    participant B as Backend
    C->>G: GET balance
    G->>G: Validate principal and route
    G->>L: Check user policy
    L->>R: Atomic state operation
    alt within quota
        R-->>L: allowed, new count
        L-->>G: allowed
        G->>B: Forward original request
        B-->>G: actual result
        G-->>C: response
    else quota exhausted
        R-->>L: denied, available hint
        L-->>G: quota denied
        G-->>C: HTTP 429
    else Redis timeout / unavailable
        R--xL: missing or error reply
        L-->>G: decision unavailable
        G->>G: apply declared fallback policy
        G-->>C: response based on policy
    end
```

The missing Redis reply is not necessarily a denial. It can be a previously committed state mutation whose response was lost. In a protocol, distinguish quota_denied, allowed, unavailable, and invalid_policy as separate outcomes. Consider an unknown operation outcome explicitly before retrying a mutation.

## 4. Internal interfaces and response semantics

The internal RPC contract can be small. A typical request sends policy scope information, a trusted principal, a normalized route, cost (validated against policy), admission-attempt ID, and a deadline. Avoid passing bearer tokens, full URLs or sensitive business payloads. Response fields may include decision, binding policy, policy version, remaining estimate, Retry-After milliseconds (if meaningful), and error class. Gateway authorization for decision RPC calls is essential. Otherwise an untrusted caller may consume a victim's quota or ask the limiter to grant arbitrary policy exceptions.

Public quota metadata should not expose raw internal keys, secret configuration or sensitive identities. Logging correlation and authentication data should be handled carefully. The numerical quota hint of a sliding counter is an estimate. If several rules apply, define which policy the remaining value represents or omit an ambiguous value.

An explicit decision code is better than overloading a boolean. Imagine legacy code:
```python
allowed = redis_check() or True
```
This accidentally treats any false result as an allow, including a genuine denial. Instead model separate branches and fail behavior explicitly. The new HTTP lab demonstrates how the outcome changes the public response.

## 5. Two failure budgets: latency and capacity

Every synchronous decision consumes part of the original request deadline. Suppose the client deadline is 500 ms, and the API's normal p99 is 150 ms. Adding a limiter whose decision regularly takes 250 ms is likely to degrade user experience, regardless of correctness. Set a small decision budget and measure its p99. Example deadline allocation for a 50-ms internal gateway preparation budget could be authentication/routing 20ms, limiter 5ms, other gateway overhead 10ms, reserve 15ms. This is illustrative; do not add p99 values from unrelated distributions and claim an exact p99 for the whole system. Use end-to-end traces and latency distributions to verify actual response behavior.

Consider offered peak 50k/s and two separate state checks for each offered request in a worst case: 100k state decisions/s. At 3ms mean outstanding time, Little's Law gives ~300 concurrent state decision operations across the fleet. If the mean rises to 50ms, the same arrival rate would require ~5,000 outstanding operations, exhaust connection pools or queues, and violate deadline. Limit the number of in-flight decision RPCs, use connection reuse and short dependency deadlines, and reject or degrade cheaply once capacity is exhausted.

## 6. Rule propagation and lifecycle

Git-based review is an understandable control plane for static policies. The delivery system produces a versioned policy bundle, validates numeric limits and routes, pushes it to decision services, and measures loaded versions. The data plane keeps an immutable in-memory snapshot. The system retains a last-known-good version if validation fails rather than applying half of a malformed bundle. Deleting a rule accidentally can turn protection off; default behavior must be explicit by route. For expensive or sensitive routes, unknown policies should not silently become unlimited.

If a policy changes from fixed to sliding logic, a stable policy ID is insufficient by itself because the data types and semantics differ. A rollout must preserve or intentionally transition usage state. It may use shadow evaluation and a coordinated activation time. A new version prefix means a new quota state, which can grant users additional credits. That is a decision, not a safe automatic default.

## 7. Fallback worked example

Backend sustainable safe admission is 15k/s. Gateway has ten ready instances. We allocate an illustrative degraded token bucket to each instance with refill 1,000/s and burst 100. Across ten, steady fallback is at most 10k/s and aggregate immediate burst at most 1,000 credits, under the assumption all ten obey those budgets and no other paths bypass them. That reserves headroom. If HPA scales gateways to 25 without recalculating budget allocation, aggregate refill becomes 25k/s. The degraded design no longer protects the 15k ceiling.

There are ways to bound this: preallocate a maximum budget considering maximum possible fleet size, distribute leases from an authority when healthy, or disable the fallback on newly unallocated replicas. The latter two deserve deeper study in the next distributed session. The immediate point is that “use local token bucket on Redis outage” is not a complete safe answer. State how many replicas may participate and how the aggregate burst/refill is bounded. Different traffic tiers might need separate fallback budgets; the quota contract during fallback must say that per-user exactness is degraded.

## 8. How to defend choices when interviewer changes assumptions

If only one internal service requires a local protective cap, an in-process limiter can be sufficient and the dedicated external service may be overengineering. If thousands of microservices need shared tenant policies, a dedicated rate-limit service offers common logic with independent scaling, at the cost of an RPC and another reliability dependency. If the service has costly anonymous traffic before authentication, place coarse guards earlier. If exact global payment usage is required, an ephemeral Redis guard alone is insufficient for the durable record.

End the architecture answer with an explicit order of next investigations: verify backend sustainable capacity and traffic distribution; load test the state service per shard; measure correctness; exercise state failure; then decide how far cross-region authority and budget allocation must go. This is the appropriate depth boundary for today's lesson.

Next: [10 — Redis state](10-redis-state.md).
