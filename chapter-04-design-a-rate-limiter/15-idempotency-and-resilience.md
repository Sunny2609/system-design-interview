# 15 — Idempotency, Circuit Breakers and Resilience

## Why rate limiting is insufficient for safe retries

A hypothetical payment for ₹10,000 commits; the network reply is lost; the client receives a timeout. Retrying the same logical payment as a fresh write might deduct ₹20,000 in total. A rate limiter cannot tell whether the business transaction already executed.

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Payment API
    participant D as Transactional store
    C->>S: POST payment, key K
    S->>D: Atomically reserve K and commit payment/outcome
    D-->>S: Success
    S--xC: Response lost
    C->>S: Retry same operation and key K
    S->>D: Look up K and matching request fingerprint
    D-->>S: Existing outcome
    S-->>C: Return prior result; do not charge again
```

An idempotency key uniquely identifies a logical operation within a trusted principal/endpoint scope. Reuse it across retries. Bind it to request fingerprint. A conflicting payload with the same key is rejected. Define behavior for in-progress, successful, terminal failure, timeout and expiry. Store outcome with the corresponding business effect using a suitable transactional boundary; external side effects can require outbox/reconciliation and provider idempotency. A key alone does not guarantee exactly-once processing.

Limiter attempt IDs differ from payment idempotency keys. A retry can consume quota even if business work is deduplicated. Document accounting.

## Circuit breaker

A circuit breaker tracks dependency health and prevents repeated calls during failure. Closed: normal calls; open: temporarily reject/return fallback; half-open: limited probes; recover to closed if probes succeed. Limit probe concurrency and protect failure detector against low samples.

```mermaid
stateDiagram-v2
    [*] --> Closed
    Closed --> Open: Sustained failure threshold
    Open --> HalfOpen: Cooldown elapsed
    HalfOpen --> Closed: Healthy probes
    HalfOpen --> Open: Probe fails
```

| Control | Question it answers |
|---|---|
| Rate limiter | Is this caller/work within its time quota? |
| Concurrency limiter | Is there a free in-flight resource slot? |
| Circuit breaker | Is this dependency healthy enough to call? |
| Retry budget | May we spend more attempts on recovery? |
| Deadline | Is there enough remaining time? |
| Idempotency | Has this logical side effect already executed? |
| Queue | Can work wait safely, and for how long? |

## Bulkheads and deadlines

Isolate connection pools or worker resources for different tenants/classes so one slow workload doesn't starve others. Bound queue size and time. Propagate end-to-end deadline through services; dependency timeouts should fit remaining budget. Cancellation releases local resources where feasible, but it does not prove a remote transaction was rolled back.

## SRE example

Database becomes slow. Rate limiting to 10k RPS alone still overloads it because mean request duration grows and in-flight count rises. A concurrency limiter caps active DB work; a circuit breaker stops repeated failing calls; retry budgets prevent extra pressure. Prefer shedding noncritical requests while preserving critical operations within safe capacity.

**Interview answer:** “Different mechanisms cover different failure dimensions. Quota limits bound arrival rate, concurrency guards bound active work, circuit breakers avoid failed dependencies and retries are bounded by deadlines. Idempotency ensures ambiguous timeouts do not cause duplicate business effects.”

Next: [16 — Kubernetes and AI infrastructure](16-kubernetes-ai-infra.md).
