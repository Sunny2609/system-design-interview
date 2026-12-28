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

Next: [13 — HTTP contract](13-http-contract.md).
