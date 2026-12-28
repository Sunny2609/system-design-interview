# 12 — Rate Limiting Rules, Configuration and GitOps

## Why rules should not be hardcoded

If every rate change requires a binary release, teams cannot adjust capacity safely or quickly. Put policies in reviewed, versioned configuration. Keep runtime counter values separate. A rule says *what is allowed*; state says *what has happened so far*.

[Example policy file](examples/rate-limit-rules.yaml) is illustrative, not a native schema of Envoy, Istio, Kubernetes or any cloud product.

| Field | Meaning |
|---|---|
| policy_id | Stable ID used in state keys and metrics |
| route / method | Canonical operation, not arbitrary path |
| identity | Trusted subject or scope |
| algorithm | Selected quota semantics |
| limit / window_seconds | Quota threshold, unit |
| capacity / refill_per_second | Token bucket settings |
| failure_mode | Endpoint-specific state dependency error behavior |
| version | Audit and rollout tracking |

## Safe deployment flow

```mermaid
flowchart TD
    D["Rule change PR"] --> CI["CI: schema, test cases, safety bounds"]
    CI --> V{"Review / approval"}
    V -->|Approved| G["GitOps sync / versioned config"]
    G --> K["ConfigMap or policy distributor"]
    K --> A["Canary limiter replicas"]
    A --> O{"Compare rejection and latency"}
    O -->|Healthy| F["Progressive rollout"]
    O -->|Regression| R["Revert to last-known-good"]
```

Rules stay in a local immutable snapshot; reloading should validate the entire new bundle and swap atomically. A ConfigMap volume update does not guarantee an application reads it; environment variables require restart and mounted changes still need application reload logic. Kubernetes propagation is not instant. GitOps synchronizes desired state; it does not prove semantic correctness.

## Policy change migration

Suppose quota decreases from 100/min to 20/min. Reuse old counters if counting semantics unchanged, but expect immediate legitimate rejections. Algorithm or window changes may require separate state representation; changing key version blindly resets quota, allowing extra calls. Define activation time, grandfathering/dual evaluation, rollback, and compatibility. Test concurrent old/new replicas.

## Policy validation checklist

- Positive windows, nonnegative/valid quotas, correct units, supported algorithm.
- Unique policy IDs and unambiguous route matcher; canonical method/path.
- Explicit failure behavior; max allowed rate/capacity guardrail.
- Authenticated scope cannot use arbitrary caller-provided identity.
- Regression fixtures at window boundaries, after policy changes, and on dependency timeouts.
- Config version visible by instance, bounded staleness, change audit.

## Incident example

Incoming 25k RPS stable; 429 rises from 1% to 35% after rollout. Redis healthy, backend CPU drops. First compare versions, normalized route/rule match, actual units and quota values. Shadow comparison or replay identifies false rejections. Roll back faulty rule or code, verify legitimate success rate; avoid disabling all protection.

**SRE answer:** “Keep rules versioned and reviewed with schema checks, invariants and canary validation. Cache the validated snapshot locally, observe config version across replicas, and separate state migration from policy delivery.”


---

# Deep dive — policy lifecycle, change safety and state migration

## 1. Control plane and data plane have different workloads

Policy configuration answers what should happen: the unit, policy ID, scope, rate, window, algorithm, and behavior when state cannot be checked. Runtime state answers what has happened: tokens consumed, recent timestamps, current and previous counters. It is useful to change the control plane without rewriting service code or contacting the source repository for every request.

Suppose static YAML is stored in Git. CI validates and tests it. A deployment policy distributes a signed or otherwise trusted validated version to limiter instances. They parse and load an immutable snapshot in memory. During each admission, a limiter retrieves a matching rule from that snapshot and accesses mutable state in Redis. If the config source temporarily disappears, the instance can continue with a documented last-known-good snapshot and a staleness policy, subject to business/security requirements. If a snapshot is absent at startup, don't blindly allow all requests.

```mermaid
flowchart LR
    G["Git reviewed policy source"] --> V["CI validate and test"]
    V --> S["Versioned bundle"]
    S --> C["Canary instances"]
    C --> H{"Correctness + latency healthy?"}
    H -->|Yes| A["Broad rollout"]
    H -->|No| R["Abort / revert"]
    A --> L["Local rule snapshot"]
    L --> D["Decision service"]
    D <--> K[("Mutable quota state")]
```

## 2. Illustrative rule schema and validation

The file examples/rate-limit-rules.yaml is a teaching schema, not a directly deployable gateway configuration. A policy may contain stable ID, algorithm, normalized route, subject type, limit and window or capacity and refill, accounting semantics, failure mode and policy revision. Runtime state names should follow semantic compatibility rules. Revision metadata for observability does not automatically need to be part of the key.

Example decision: normal GET read quota 100/min approximate; login 5/min exact normal operation; service-level bucket 15k/s and a bounded burst. For each rule define positive values and legal ranges. Reject the following errors before rollout:
- Window interpreted as seconds in config but milliseconds by implementation.
- A zero window or zero refill where math assumes positive values.
- A request cost larger than bucket capacity with no explicit permanent-denial handling.
- Missing normalized route match that accidentally gives unlimited access.
- Too-long TTL or quota values that cause huge log/pruning costs.
- Scope changed from tenant to user when product policy expected tenant-wide fairness.
- A new rule applying to all traffic without an explicit review of backend capacity.

Automate semantic checks in CI, not just syntax. A valid YAML file can contain an unsafe business policy. Write golden traffic traces containing boundaries, simultaneous calls and rollover. For each test case compare expected decisions against newly loaded policy and current stable deployment. A shadow-mode evaluator can compute alternative decisions on isolated shadow state or replay sampled streams, with its own privacy and resource budget. Never mutate authoritative state twice merely to “compare” algorithms.

## 3. Policy update scenario: increase versus decrease

At t=30s a fixed window user has consumed 40 of 100 calls. The policy increases to 150. Keeping the same compatible state key gives remaining 110. Creating a new key silently resets usage and grants the full 150, allowing 190 across the intended interval. That may violate the actual contract.

Now policy decreases to 20 while count is 40. If the policy is effective immediately, deny further calls until rollover; do not delete or subtract the existing count. If product owners need grandfathering, define activation at next window or explicit effective time. For token bucket capacity decreases, clamp remaining available balance to the new capacity and evaluate refill at the intended transition. If rate changes without correctly accounting elapsed time before the transition, using the new rate retroactively can change credits. For algorithm changes, state shapes differ, so preserving the same key could even produce WRONGTYPE errors. A migration or staged cutover is necessary.

Suppose ten limiter replicas load a new rule over a 30-second period. Five old replicas limit at 100, five new at 20 with shared state. The old ones may grant calls above the intended new threshold while new ones deny, or rules can disagree on state interpretation. Decide whether updates need consistent activation, routing isolation, dual enforcement, or a short documented mixed interval. State migration is a design problem, not something GitOps solves automatically.

## 4. Kubernetes and rollout details

A ConfigMap can distribute configuration files, but synchronization and application reload are separate. A pod reading configuration at startup via environment variables may need a restart to see changes. A mounted file can update eventually, but the process needs valid reload logic that reads and applies the new complete version. Avoid loading partially updated multi-file policies. Record loaded version in an info metric or status endpoint with bounded labels and retain timestamps for diagnosing staleness. Avoid putting a new random version label on all timeseries indefinitely.

Argo CD or another GitOps controller can synchronize Kubernetes objects to reviewed desired state. It doesn't independently know that a rate of 10 rather than 100 is a mistake. Use controlled rollout conditions that evaluate actual decision outcomes and conforming synthetic traffic. A policy can be deployed faster than an application image, which makes policy change safety a first-class production risk.

```mermaid
sequenceDiagram
    participant P as Policy reviewer
    participant C as CI pipeline
    participant G as GitOps controller
    participant L as Limiter canary
    participant O as Observability
    P->>C: Reviewed policy revision
    C->>C: Schema + semantic tests + replay
    C->>G: Approved deployment
    G->>L: Deliver versioned snapshot
    L->>L: Validate, atomically swap
    L->>O: Version and decision metrics
    O-->>G: rollout signals
    Note over G,L: Expand or revert based on validated performance and correctness
```

## 5. SRE incident: policy accident

Suppose 429 ratio suddenly rises from 2% to 30%, offered RPS stays steady, Redis latency remains low, backend CPU falls, and the timestamp matches a GitOps sync. That pattern suggests denial earlier in the request path, potentially a misconfigured cap. First inspect which route and policy are involved, compare previous/new config versions, replay a representative conforming workload, and check whether it is actually consuming a changed shared quota. Compare canary/baseline but beware if they share mutable usage state. Quickly roll back the specific faulty revision with approval and incident context. Do not disable all quota enforcement; that could expose the backend to overload and abuse. Verify expected user outcomes, 429 ratio, admitted throughput, and backend saturation after rollback. Add a test preventing the semantic mistake and improve canary validation.

**Interview answer:** “I separate versioned policy and ephemeral mutable state. Decisions read a validated in-memory rules snapshot. I use semantic tests and canary evaluation for rule changes, preserve compatible state across updates, and make activation/migration semantics explicit. A GitOps sync is not proof that the quota works correctly.”

Next: [13 — HTTP contract](13-http-contract.md).
