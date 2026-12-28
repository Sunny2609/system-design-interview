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

Next: [03 — Token bucket](03-token-bucket.md).
