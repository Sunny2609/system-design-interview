# 08 — Choosing the Algorithm

| Algorithm | State per scope | Admission guarantee (normal correct operation) | Burst behavior | Complexity | Main weakness |
|---|---|---|---|---|---|
| Token bucket | Balance + refill timestamp | Work over T ≤ B+rT | Immediate burst up to available credits | O(1) | Not exact rolling quota |
| Queue leaky bucket | Bounded waiting jobs | Paced releases while backlogged | Buffered then paced | O(1) enqueue/dequeue | Queuing delay & durability |
| Fixed window | One active counter | ≤ L in each aligned interval | Up to 2L across boundary | O(1) | Boundary bursts |
| Sliding log | Up to L accepted events | ≤ L in any rolling W interval | L after idle | O(log N) insertion in Redis | Memory, pruning |
| Sliding counter | Two counters + window ID | Approximate rolling count | Reduced reset spike, possible undercount | O(1) | Distribution assumption |

```mermaid
flowchart TD
    A{"Must pace outgoing work?"}
    A -->|Yes| B["Bounded leaky queue"]
    A -->|No| C{"Hard rolling quota required?"}
    C -->|Yes| D["Sliding log or other exact accounting"]
    C -->|No| E{"Contract aligned to calendar?"}
    E -->|Yes| F["Fixed window"]
    E -->|No| G{"Average rate + configurable burst?"}
    G -->|Yes| H["Token bucket"]
    G -->|No| I["Sliding counter approximation"]
```

## Workload-based choices

| Workload | Starting candidate | Why | Extra protection |
|---|---|---|---|
| Public catalog reads | Token bucket | Legitimate navigation bursts | Edge IP check, global concurrency |
| OTP / failed login attempts | Sliding log | Strict rolling quota per identity in normal operation | Account and source scopes, fail-closed risk policy |
| Daily developer quota | Fixed window | Predictable aligned resets | Separate burst control |
| High-cardinality SaaS usage | Sliding counter | Low memory and approximate window | Tenant budget and sampled accuracy |
| Email job dispatch | Leaky queue | Smooth external provider capacity | Durable queue, deadlines, DLQ |
| LLM inference | Weighted token bucket + concurrency | Requests have variable resource cost | Max input/output budgets, queue-age caps |

## Interview trap: exactness is not smoothing

Sliding log fixes the boundary flaw but still permits all L requests immediately after idle. A token bucket controls long-term rate and bursts but is not a hard rolling-minute counter. A queue shapes releases, not necessarily request completion, and strict pacing across replicas is a coordination problem.

## Multi-algorithm design

Choose independently for each policy. For example: WAF coarse IP rule → token bucket per authenticated user → strict OTP attempt log if route is OTP → backend concurrency guard. Clarify whether budget consumption is per attempt or only final accepted request. Return the limiting policy's retry information where safe.

**Senior answer:** “I don't choose one global algorithm. The contractual scope determines exactness; the backend's saturation and latency behavior determine burst and concurrency controls. I measure infrastructure cost and validate the resulting policy under bursts, restarts, and failover.”


---

# Deep dive — decision-making with concrete workload constraints

## A single request trace across algorithms

Configure fixed and sliding limits of five unit calls in sixty seconds. Configure token bucket capacity five and refill 5/60 per second. Configure a queue leaky bucket capacity five and dispatch rate 1 per twelve seconds. Starting from idle, submit five simultaneous requests at 59.9, then five at 60.1. Assume first dispatch twelve seconds after an idle enqueue. The experiment deliberately isolates an aligned boundary.

| Algorithm | First burst | Second burst | Why |
|---|---:|---:|---|
| Fixed window | 5 accepted | 5 accepted | New aligned minute, independent counters |
| Sliding window log | 5 accepted | 0 accepted | First events remain in rolling interval |
| Sliding window counter, projected | 5 accepted | 0 accepted | At elapsed 0.1s, previous contribution ≈4.992; next projected >5 |
| Token bucket | 5 accepted | 0 accepted | Only about 0.0167 credits refilled |
| Queue leaky bucket | 5 accepted into queue | 0 accepted | No dispatch has occurred yet; queue full |

The numbers are not a universal ranking. If both bursts arrive much later in the current window, the weighted counter's approximation may allow earlier than an exact sliding log. If burst capacity differs from fixed window limit, the token bucket may accept a different amount. The queue admits into a waiting structure, not necessarily into immediate execution.

## Decision 1 — interactive clients vs strict quotas

An authenticated dashboard request pattern requires a short burst of 20 operations and a long-run average of ten per second per tenant. Token bucket B=20 and r=10 fits the described envelope. Work arriving in the first millisecond can use accumulated capacity; work arriving later must follow the refill rate. If 20 concurrent calls are unsafe, add a resource cap (or lower B). If there is also a rolling 600/min quota, the bucket alone allows an envelope of 620 in sixty seconds, so a separate policy is required.

For occasional sensitive account operations where the requirement is explicitly no more than 5 admitted attempts in *any* sixty-second interval, a sliding log uses at most five retained admitted events per scope. The state cost for this particular small limit is much lower than a log retaining thousands of events. The strict contract may justify the extra timestamp records. During state loss, fail closed or use a stronger authority according to risk.

## Decision 2 — million-identity approximate quota

A high-volume read service adopts an approximate rolling 100/min limit. The memory envelope for exact logs at worst-case active occupancy is substantially larger than two counters. A sliding counter may be a sensible first selection, provided bounded false-admission/false-denial tolerance is explicitly defined and measured. Use separate burst and concurrency caps to protect backend saturation. If users send clustered bursts, measure approximation error with replay or a sampled exact oracle and adjust bin granularity or algorithm.

## Decision 3 — asynchronous provider

A third-party service limits dispatch to twenty calls per second and can process only a small number of concurrent calls. A queue shaper can absorb modest short bursts if jobs may wait, but requires bounded backlog, age, provider pacing and durable acceptance. A token bucket in front of ingress does not by itself guarantee spaced provider calls. A worker-level throttle plus queue age and concurrency guards makes the design clearer.

## Decision 4 — aligned commercial quota

A daily limit reset at 00:00 UTC can be implemented with fixed windows, which align naturally with the contract. However, billing and commercial entitlement might require a durable accounting ledger that reconciles successful business effects. A Redis counter remains useful as a fast admission guard, but its loss should not become lost billable usage or double charge. Define which event consumes the contractual quota and whether state reset is tolerable. A durable billable limit may require database transactions or a reservation workflow beyond the ephemeral limiter.

## How to answer “which algorithm is best?”

Avoid ranking without the requirements. A strong answer names the requirement, the reason the algorithm matches, the cost it introduces, and a test to validate it. For example: “Approximate rolling fairness across very many active subjects favors two counters, because retaining event logs would create considerable memory and pruning load. The price is approximation error during clustered traffic. I will benchmark both using our actual occupancy distribution and replay the exact accepted history against the approximation. If the product requires zero over-admission, that changes my decision.”

If asked whether a sliding log is always superior to a sliding counter because it is more accurate, distinguish exactness and scalability. It is superior on exact accounting under its assumptions, but may be an unnecessarily expensive choice for a best-effort guard. Conversely, choosing a two-counter approximation for a strict fraud policy merely because it is cheaper is a contract violation.

Next: [09 — High-level architecture](09-high-level-architecture.md).
