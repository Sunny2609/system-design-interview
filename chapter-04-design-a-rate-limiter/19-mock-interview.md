# 19 — Mock Interview: Design a Rate Limiter for a Large API Platform

Rehearse in English, with a whiteboard and 45 minutes. This is an independent practice interview, not a transcript from any company.

## 0–6 minutes — Clarification
**Interviewer:** Design a distributed rate limiter.

**Candidate:** “What should the limiter protect, and what's the quota semantics? Are limits by user, tenant and endpoint? Can legitimate users burst? Is a rolling minute exact or approximate? How many requests per second? What do we do if quota state is unavailable?”

Assume answer: 50k peak offered RPS, multiple Kubernetes gateway replicas, approximate per-user read quota and strict login attempt quota, a backend guard, low decision latency. Single region across AZs for first design. No billing ledger or full DDoS platform in scope.

**Candidate writes:** functional identity/rule selection, admission, denial response, updates; non-functional 5ms decision p99 example, 99.99% decision SLO example, bounded degraded behavior, correctness per policy.

## 6–10 — Estimation
**C:** “With two quota checks per request, up to 100k state decisions per second; one RPC may combine co-located operations. I size using active identities within the retention horizon, not DAU. If one million identities each hold 100 timestamp entries at assumed 100 bytes, 10GB; two counter records per identity at the same assumed cost yield 200MB. That is a separate worst-case memory envelope requiring much higher actual traffic than 50k RPS. I'll measure occupancy and script throughput.”

**I:** Why not assume 100 bytes per Redis key exactly?
**C:** “It is a back-of-envelope assumption. I'll measure actual key encoding, TTL overhead, memory fragmentation, buffers, replica and failover headroom.”

## 10–17 — Algorithm
Draw:
```mermaid
flowchart LR
  A["Read APIs: approximate quota"] --> B["Sliding counter or token bucket"]
  C["Strict rolling login quota"] --> D["Sliding log"]
  E["Global backend protection"] --> F["Token / concurrency guard"]
```

**C:** “Fixed windows can admit twice the quota across their boundary. I select a token bucket for burst/average-rate contracts, sliding counter for approximate rolling quota, exact log for a strict rolling quota. Leaky queue is for controlled asynchronous dispatch. A strict rolling quota does not smooth traffic.”

**I:** Previous 5, current 3, elapsed 18s in a 60s interval, threshold 7?
**C:** “Estimate=3+5×0.7=6.5. If rounding down, permit the next request; with strict projected estimated check, 7.5>7, reject. Neither is exact. I'll document the chosen rounding policy.”

## 17–26 — Draw and walk a request
Draw [high-level architecture](09-high-level-architecture.md). Client → edge → gateway → limiter RPC → local policy + atomic Redis state → gateway → backend or denial. Share state across replicas.

**I:** How do Redis operations work?
**C:** “For sliding log I remove timestamps at/before the cutoff, count and add a unique event if permitted, set TTL. A Lua script keeps the transition atomic. For two-window counter I store previous/current and window ID, use trusted time and rotate on demand.”

**I:** Why cannot each pod have its own counter?
**C:** “Three independent replicas each enforce 5, admitting up to 15. It may suffice for best-effort local guards but not a shared global quota.”

**I:** How do you change limits?
**C:** “Git-reviewed config, validated version, local snapshot and canary rollout; state migration is explicit when semantics change.”

## 26–35 — Reliability deep dive
**I:** Redis times out.
**C:** “Treat decision as unknown; it might have been applied. Fail closed for risky routes or use a predetermined bounded local fallback for low-risk reads. Distinguish an unavailable decision from a confirmed quota denial. Local fallback sacrifices strict shared correctness. Monitor fallback rates, use short deadlines and avoid blind retries.”

**I:** What if Redis primary fails?
**C:** “HA replica can be promoted, but async replication may lose counter writes. Define tolerance and choose stronger state authority for truly strict requirements. I won't promise exact quotas through partitions without explaining their cost.”

**I:** Clients keep retrying.
**C:** “429 + Retry-After, bounded retries with jitter after the minimum delay, retry budget, deadline propagation and idempotency where side effects exist. Three layers × three attempts can result in 27 downstream calls.”

## 35–42 — DevOps and SRE
**I:** We have HPA; why limiter?
**C:** “HPA increases supply after warm-up. Rate limiting reduces demand immediately; separate concurrency guard protects slow dependencies. I test cold starts and connection pools, use controlled rollout, topology spread and policy-version tracking.”

**I:** 429 jumped from 1% to 35% after deployment, traffic stable and Redis healthy.
**C:** “Treat it as suspected false denial. Compare recent config/version, route matching, window units, rounding logic and sampled conforming requests. Mitigate via focused rollback, verify eligible successful traffic and backend saturation.”

**C:** “Monitor original/retry RPS, allowed/denied/unknown outcomes, decision p99, dependency errors, evictions, connections, state loss and config skew. Correct 429 is not necessarily an SLO failure.”

## 42–45 — Wrap-up
**C:** “The design balances policy correctness, infrastructure cost and availability. The largest unresolved challenge at much higher scale is shared quota synchronization across shards and regions; I would validate per-shard performance, hot keys, regional budget allocation and failure semantics next.”

### Four-minute condensed answer
Start with identity and exactness. Pick the right algorithm per policy. Central gateway for consistent enforcement, local rule cache and Redis for atomic shared state. Explain the allowed/429/unknown flow. Estimate traffic, counter memory, and measured shard capacity. Include bounded retries, fail-open/closed trade-off, concurrency and HPA. End with observability, fault tests and scaling bottlenecks.

Next: [20 — Interview question bank](20-interview-question-bank.md).

## Expanded practice

Continue with [Long-form interview practice](deep-dives/interview-answers.md) for step-by-step senior-level reasoning and follow-up questions.
