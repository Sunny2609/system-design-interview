# 02 — Requirements, Scope and Placement

## Functional requirements

1. Match trustworthy request attributes against policies.
2. Admit or reject based on algorithm state and configured thresholds.
3. Support independent per-user/per-route, per-tenant and service-level policies.
4. Expose client-usable quota or retry information where possible.
5. Update policies without modifying application code; audit changes.
6. Optionally enqueue bounded asynchronous work under an explicit contract.

## Non-functional requirements (illustrative interview contract)

| Requirement | Proposed target or question |
|---|---|
| Scale | 50,000 peak offered RPS; size higher with measured headroom |
| Latency | Decision p99 ≤ 5 ms, separately measure network + gateway + state |
| Availability | 99.99% decisions within policy over 28 days |
| Correctness | Strict rolling security policy in normal operation; approximate read quota allowed |
| Failure | Endpoint-specific: degrade within capacity or fail closed |
| Security | Do not trust spoofable identity; limit before high-cost authentication as well |
| Config | Validated, versioned, auditable rollback |

## Placement options

| Location | Strength | Weakness |
|---|---|---|
| Client-side | Avoid unnecessary calls, respect server hints | Untrusted callers can bypass it |
| CDN/WAF/LB edge | Reject coarse abuse before origin, reduce bandwidth | Limited authenticated identity context; edge quotas may be regional |
| API gateway middleware | Central common enforcement, known routes and identities | Gateway on hot path; needs scalable shared quota state |
| Dedicated rate-limit service | Policy and logic shared across gateway implementations | Extra RPC hop and dependency |
| Application | Rich business semantics, weighted or transaction-specific rules | Too late to protect gateway and earlier resources; duplicated logic if uncontrolled |

```mermaid
flowchart TD
  C["Client pacing<br/>(not authoritative)"] --> E["Edge coarse IP / network guard"]
  E --> G["Gateway route + validated identity"]
  G --> A["Application business quota"]
  A --> D["Expensive downstream resource"]
```

Choose layered enforcement rather than declaring one location universally best. Edge IP protection can run before full authentication; authenticated quotas must use verified principal identity.

## Choose the key

Example normalized scope: rule ID + tenant ID + authenticated user ID + normalized route. Treat user-supplied X-Forwarded-For as untrusted unless a known proxy overwrites/validates the chain. Do not create an unbounded key from arbitrary URL query strings or raw paths. Shared NAT may affect many innocent users; IP-only policies have fairness drawbacks. Derive identity from authenticated API keys or claims, never store tokens or secrets in Redis keys. Hash sensitive identifiers where appropriate.

| Scope | Example |
|---|---|
| Per user + route | 100 balance reads/min per authenticated user |
| Per account/login target | Restrict failed login attempts |
| Tenant | Shared enterprise customer budget |
| API key | Integration usage tiers |
| Global/service | Admit only what backend can handle |

## Policies in combination

For strict admission under several scopes, all required checks must succeed. Sequential checks may consume quota at an early scope while a later scope rejects. Define whether charging on attempts is acceptable or design an atomic multi-policy mechanism (same shard constraints and compensation complexity matter). Separate strict contractual quotas from protective best-effort caps.

```mermaid
flowchart LR
    U["Request"] --> I{"Identity valid?"}
    I -->|Yes| P{"Per-user policy"}
    P -->|Pass| T{"Tenant policy"}
    T -->|Pass| G{"Service guard"}
    G -->|Pass| OK["Admit"]
    I -->|No| Auth["Auth failure"]
    P -->|Exhausted| N["429"]
    T -->|Exhausted| N
    G -->|Shed| S["503 or policy 429"]
```

## Interview answer

“I prefer a gateway as the shared enforcement point, with coarse edge controls before authentication and additional business-specific controls at the application. I key counters by trusted identity and stable policy ID, and apply both tenant and backend capacity limits. The choice of algorithm depends on exactness, burst allowance and latency.”


---

# Deep dive — turning a vague requirement into a production contract

## Derive policies through a workload example

Consider a multi-tenant API platform with three endpoint families: reads used by mobile clients; write requests that create resources; and expensive generation jobs that call an external or GPU-backed service. A mobile user's read burst is usually legitimate, but repeated OTP submissions can be abusive and large generation requests can starve other tenants. The platform serves authenticated users, anonymous users, and service accounts.

Write a table before drawing any component. The numbers below are illustrative design assumptions and require validation with the owner of each workload.

| Endpoint | Subject | Requirement | Candidate policy | State-unavailable behavior |
|---|---|---|---|---|
| GET balance | User + route | Approximate rolling 100/min | Sliding counter | Bounded fallback |
| POST login attempt | Account descriptor plus trusted source | Exact normal-operation rolling 5/min | Sliding log | Fail closed or alternate strongly controlled path |
| GET catalog | Tenant | Short burst allowed; sustainable rate | Token bucket | Local protective cap |
| POST generate | Tenant and model | Weighted work and concurrency | Token bucket + concurrent admission | Degrade or reject expensive operations |
| All backend traffic | Service/dependency | Keep saturation under control | Aggregate guard + shedding | Conservative budget |

Now define what happens if every rule must pass. A read may be permitted by the per-user quota but blocked by the tenant quota. Which counters should be charged? You could charge attempted calls at each evaluated stage and document that downstream denial still consumes earlier checks. It is simple and may be acceptable for a protective quota. For paid credits or strict accounting, that would be unacceptable. The system may need one atomic transaction across the required states, reservations with expiry, or a different authoritative ledger. Co-location can help, but forcing all user, tenant and global keys into one shard destroys distribution. State charges across shards are an advanced design question.

## Identity derivation and normalized keys

The gateway should parse a request once, use matching metadata from its routing decision, and never construct quota keys directly from unrestricted URLs. Suppose the request is:

```http
GET /v1/accounts/1234/balance?refresh=true HTTP/1.1
Host: api.example.test
Authorization: Bearer [redacted]
```

After authentication and authorization, the gateway can know tenant T1, subject U9, and the route template GET:/v1/accounts/{account_id}/balance. It should use the normalized route ID, rather than creating a separate key for each resource value or query string. Otherwise a single user could create a new key for every path and bypass a nominal route limit while filling Redis memory.

A safe descriptor contains a canonical policy identifier, subject type, and canonical trusted subject ID. Authentication before quota selection is needed for identity-based policies. A cheap coarse ingress guard can run before authentication to protect that path from high demand. An ingress proxy may see clients behind NAT or another proxy. Treat the trusted peer metadata and explicitly configured proxy chain as the source of IP identity, not whatever X-Forwarded-For a client sent. When the gateway proxies requests to the application, prevent the application or limiter from accepting arbitrary self-asserted identity headers from untrusted callers.

```mermaid
sequenceDiagram
    participant C as Client
    participant E as Edge / ingress
    participant G as Gateway
    participant A as Auth service
    participant L as Limiter
    C->>E: Request, possibly untrusted headers
    E->>E: Apply coarse trusted connection guard
    E->>G: Sanitized metadata
    G->>A: Verify identity
    A-->>G: Tenant, subject, permissions
    G->>G: Normalize matched route
    G->>L: Trusted policy descriptor + cost
    L-->>G: Allow / deny / unavailable
```

## Where should the limiter live?

**Client libraries.** A cooperative client can maintain a local token bucket and respect Retry-After, reducing avoidable server traffic and network overhead. This is especially useful for well-behaved internal microservices or SDKs. It cannot be authoritative because clients are not trusted and can be restarted or configured differently.

**Edge/WAF or cloud load-balancing layer.** At this point, inexpensive source/network rules can reject traffic before it reaches the gateway. Identity is usually less rich and enforcement may have regional or approximate semantics. Useful for coarse protection. Understand the chosen provider's actual semantics before claiming strict global quotas.

**Gateway middleware.** This placement is often an appropriate starting point for a shared API platform. Routing and authentication context are available, a request can be rejected before business code, and teams do not reimplement quotas in every backend. The gateway should not block indefinitely while waiting for a rate-limiting dependency.

**Dedicated rate-limit service.** A separate service exposes a synchronous decision API, owns algorithm behavior, and lets multiple gateways share policy. It does not need to receive the full original payload or forward it. The gateway enforces the returned decision. Dedicated replicas scale independently but the extra RPC requires availability, deadline, pool and tracing design.

**Application/dependency local control.** A local concurrency guard has excellent access to actual worker or database saturation. It protects the specific resource even if some upstream requests bypass edge policies. However, per-pod quotas alone do not enforce a shared tenant contract. This layer complements gateway quota checks.

## Non-functional requirements with testable definitions

A vague requirement like “fast and available” is useless for sizing. Propose measurements. For example, 50k peak offered requests/s, one or two decision checks per eligible request, target decision p99 ≤5 ms within the same region under the specified offered traffic mix, and a 28-day decision availability SLO of 99.99%. Define a success as a definitive policy decision within the deadline, including a correct quota rejection. Define the permitted time and uncertainty for policy propagation separately.

The API must distinguish policy correctness from transport availability. It may remain reachable while returning wrong denials. A canary rule might change 100/min to 10/min by accident, Redis stays healthy, backend CPU falls and customers lose access. A healthy pod probe does not see that behavior. Include rule-level correctness testing from a synthetic conforming client.

One common interview follow-up is whether the system has to support “millions of users.” Ask how many are active within a retention window and how many policies are evaluated per user. A million daily users could produce a small active Redis footprint within sixty seconds. Conversely ten thousand active users making thousands of accepted calls could create a large sliding-log footprint. We size detailed state from expected active cardinality and occupancy.

## Example: formal acceptance criteria

- The same authenticated subject alternates across 30 gateway pods and cannot consume more than its defined shared normal-operation quota for the exact algorithm.
- For a fixed-window policy, 100 calls just before and after a minute boundary may legitimately be accepted; this behavior is stated to clients.
- For a rolling-log policy with a 5/min limit, a sixth call within the chosen interval is denied, even across an aligned boundary.
- When Redis responds with an error, the gateway does not accidentally treat it as “allow”; it executes the declared degraded policy.
- A policy update is validated and exposes a version; mixed-version behavior during rollout is documented and tested.
- Quota-denied calls do not invoke the backend, and their retry hints are meaningful under the algorithm's semantics.

Use this contract as the basis for the tests, dashboards and interview answer.

Next: [03 — Token bucket](03-token-bucket.md).
