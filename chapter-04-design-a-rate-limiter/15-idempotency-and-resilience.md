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


---

# Deep dive — ambiguous outcomes, operation identity and dependency guards

## 1. A payment retry through the layers

Imagine a client submits a transfer. The gateway admits it under policy and the payment service performs its durable transaction. Before the result reaches the client, the network disconnects. The client observes a timeout, not a proof of failure. If the client submits the same amount and recipient again as a completely new operation, the server may process a second transaction, which is a legitimate separate operation from its perspective.

To make retry safe, the client sends a stable logical-operation idempotency key with both attempts. The service scopes the key to authenticated principal and operation type, binds it to a request fingerprint (same semantics, normalized relevant request fields), and atomically reserves it. When the business effect commits, the service records the result in a way consistent with that effect. A concurrent duplicate with the same fingerprint observes in-progress or completed state and returns a documented response/reconciliation path. The same key with conflicting request content should be rejected. Store retention must cover the expected retry and reconciliation horizon, not merely the gateway rate-limit window.

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway
    participant L as Limiter
    participant P as Business service
    participant DB as Durable transaction store
    C->>G: POST transfer, operation K
    G->>L: Admission attempt A
    L-->>G: allow
    G->>P: transfer with K
    P->>DB: atomically reserve K and commit effect + outcome
    DB-->>P: committed
    P--xC: response lost
    C->>G: retry same operation K
    G->>L: new admission attempt B
    L-->>G: allow if within policy
    G->>P: same operation K
    P->>DB: read K, verify fingerprint
    DB-->>P: stored outcome
    P-->>C: same logical result
```

This diagram treats the business effect and idempotency outcome as a transaction for a suitable transactional store. If the effect occurs in an external payment provider, there may be no shared database transaction. The service needs a protocol such as provider idempotency, outbox and reconciliation to handle ambiguity. The diagram is a conceptual model, not a claim that HTTP alone guarantees exactly-once effects.

Why are admission attempts A and B different from K? Rate limiting protects resources used per attempt, and a business deduplicated request still consumes gateway/service resources. Both network attempts may count against quota. If the gateway itself repeats an internal admission RPC for A after a lost reply, that is admission-level ambiguity; it should not be confused with a separate user retry B. A protective limiter might accept bounded double charging on unknown outcomes. Business accounting cannot simply copy that assumption.

## 2. State machine for logical operations

```mermaid
stateDiagram-v2
    [*] --> Unseen
    Unseen --> InProgress: Reserve operation identity
    InProgress --> Completed: Commit effect and result
    InProgress --> TerminalFailure: Record definite failure
    InProgress --> Unknown: External outcome ambiguous
    Unknown --> Completed: Reconciled success
    Unknown --> TerminalFailure: Reconciled failure
    Completed --> Completed: Same fingerprint retry returns result
    TerminalFailure --> TerminalFailure: Return documented failure
```

A timeout must not automatically convert InProgress to Unseen if work might still commit. Expiry too short can allow a late duplicate after the record is removed. Choose an appropriate business policy for terminal failures and retry after failure. On fingerprint mismatch, do not return another operation's result. Scope prevents two unrelated tenants using the same client key from colliding.

## 3. Circuit breaker and limiter work on different signals

A service depends on a search cluster. With a quota of 1,000 admitted calls/s, a healthy search cluster handles the load. If the cluster fails, continuing all 1,000 attempts/s may worsen recovery. A rate limiter using the same configured quota may keep admitting them because no traffic budget is violated. A circuit breaker looks at dependency health (failure fraction, timeouts or latency according to policy). Once a defined threshold and minimum sample size are reached, it opens, temporarily refusing or degrading calls. After cooldown, allow a small number of half-open probes; close only according to success criteria.

A breaker is not a perfect failure detector. Setting a failure threshold without a minimum sample count can open it on one isolated timeout in a quiet service. Counting legitimate remote 429 quota denials as dependency failures may open a circuit unnecessarily; define error classes. A half-open probe itself must be bounded so all replicas do not simultaneously create a recovery storm. Local breaker state in many replicas may lead to inconsistent opening; this may be acceptable for resilience but test combined load.

Concurrency limits answer yet another question. If an expensive call holds a slot until completion, a semaphore-like local bulkhead prevents unlimited outstanding work. Release the slot in a finally block or equivalent even on errors/cancellation. For asynchronous work or external calls, ensure release tracks the actual resource occupancy, not merely cancellation of a caller if work continues remotely. A distributed global semaphore needs leases and recovery considerations beyond this lesson.

## 4. Incident drill and interview defense

A downstream database timeout rate rises; offered RPS unchanged; in-flight requests and thread queue grow. First verify attempted versus admitted workload and downstream latency. Apply targeted concurrency shedding and dependency breaker policies instead of only raising rate limits. Protect critical requests with isolated resource pools if supported. If clients retry writes, verify business idempotency and stop unsafe automatic retries. After recovery, half-open with capped probes, restore traffic gradually, and inspect duplicate-operation concerns through the authorized reconciliation path.

**Speakable answer:** “Rate limiting decides whether demand fits an allocated time budget. Concurrency controls how much work is outstanding. The circuit breaker prevents repeated calls to an unhealthy dependency. A retry budget bounds additional attempts, and an idempotency protocol protects side effects when replies are lost. None of these controls alone gives the other guarantee.”

Next: [16 — Kubernetes and AI infrastructure](16-kubernetes-ai-infra.md).
