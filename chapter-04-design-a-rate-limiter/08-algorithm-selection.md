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

Next: [09 — High-level architecture](09-high-level-architecture.md).
