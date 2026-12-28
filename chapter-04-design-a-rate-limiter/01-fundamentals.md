# 01 — Rate Limiting Fundamentals

## The problem

An API can serve only a finite amount of work. A single noisy client, a client retry defect, or many individually compliant users can cause contention for CPU, memory, connection pools and downstream resources. A rate limiter is an **admission-control mechanism** that constrains admitted work according to a policy over time.

Imagine a ticket counter that can serve ten people per minute. The limit is the admission policy, not a guarantee that every admitted person completes their transaction.

```mermaid
flowchart LR
  U["Incoming 15k RPS"] --> L{"Illustrative admission limit<br/>10k RPS"}
  L -->|"10k RPS allowed"| B["Backend"]
  L -->|"5k RPS rejected"| H["429 / shed load"]
```

The drawing assumes a steady one-second accounting interval and equal-size requests; real rates fluctuate.

## Vocabulary

| Term | Precise meaning |
|---|---|
| Rate limit | Maximum admitted attempts or work units under a stated time policy |
| Quota | Allocated usage; may be per day/month and have billing implications |
| Throttling | Generic restriction (delay, shape or reject depending on the system) |
| Shaping | Delay admission/dispatch to produce a controlled output rate |
| Load shedding | Reject low-priority work when capacity or health requires it |
| Concurrency limit | Bound simultaneous in-flight work, not requests per unit time |
| Burst capacity | Number of requests permitted immediately when state allows |
| Backpressure | Signal to an upstream producer to slow down |
| SLO | Target level of service measured through a defined SLI |

## Why deploy one?

- Protect expensive database, search, inference and third-party dependencies.
- Fairness: one paying tenant should not monopolize a shared service.
- Limit abuse: credential guessing and OTP spam need separate restrictive rules. Rate limiting is not authentication, authorization, or a complete fraud defense.
- Control cost and contractual usage. A strict financial/billable quota may require durable authoritative accounting beyond short-lived Redis state.
- Preserve latency during temporary traffic spikes while scaling capacity.

## Rate is not concurrency

Under stable conditions, Little's Law gives average in-flight requests = arrival rate × average service time. At 2,000 RPS and 50 ms mean processing, average concurrency is 100. If processing rises to 500 ms at the same admitted rate, it becomes 1,000. A rate limiter alone cannot keep concurrency bounded when a dependency slows. Add a separate concurrency limit and bounded queue/deadlines.

```mermaid
flowchart LR
    A["Request"] --> R{"Rate quota?"}
    R -->|OK| C{"Concurrency slot?"}
    C -->|OK| B["Execute"]
    B --> F["Release slot on completion"]
    R -->|No| T["Throttle"]
    C -->|No| S["Shed or bounded queue"]
```

## SRE consequences without control

Traffic spike → saturation → queueing → higher latency → client timeout/retry → more traffic. Some pods may become unhealthy. Traffic shifts to survivors, accelerating failure. A gateway-level limiter stops excess work before backend dispatch, but the gateway itself must also survive the offered load.

## Common mistakes

- Confusing an admitted request with a successfully processed request. Count the attempt unless the contract says otherwise.
- Assuming individual limits imply global safety.
- Using a large queue as if it created capacity; it only adds waiting time.
- Assuming every throttle is malicious traffic. Legitimate clients can exceed a contract.
- Confusing a time-aligned quota and a strict rolling quota.

**Interview answer:** Rate limiting controls demand and fairness before expensive work. I combine identity quotas with backend-aware limits and concurrency protection; I specify burst semantics, response contract and fallback policy.


---

# Deep dive — understanding overload as an SRE

## 1. What actually happens when demand exceeds capacity?

Consider a search API running ten pods. In a representative load test one pod serves 200 requests/s while meeting a p99 latency target of 150 ms. The nominal aggregate capacity is 2,000 requests/s. Suppose ordinary demand is 1,400 requests/s and all ten pods are healthy. A promotional event increases offered traffic to 5,000 requests/s within one second.

There are several places work may wait. The load balancer receives new connections, the gateway holds active HTTP requests, the service has a worker pool, and the database has a finite connection pool. If every incoming request is accepted without a limit, the excess begins to occupy those resources. Under an ideal simple queue model, offered 5,000 minus completion 2,000 adds 3,000 pending requests each second. After just five seconds the unresolved work can approach 15,000, assuming no timeouts or drops. In a real service some requests cancel, some stall, and effective processing capacity can also decline as CPU scheduling and memory pressure worsen.

A rate limiter rejects or delays work before expensive execution. If we set a safe example admission rate of 1,800/s, the offered excess of 3,200/s can be rejected cheaply at the gateway, while the backend continues to serve a useful portion of traffic. That is only safe when the decision layer itself can handle 5,000 attempted checks per second. If the Redis pool can handle only 2,000, the bottleneck has moved rather than disappeared.

```mermaid
flowchart TD
    A["Demand rises 1.4k to 5k RPS"] --> B{"Admission control"}
    B -->|"1.8k/s allowed"| C["Backend tested capacity 2k/s"]
    B -->|"3.2k/s denied"| D["Cheap 429 or documented overload response"]
    C --> E["DB pool + worker pool protected"]
    A -.-> F["Every attempted check still costs gateway resources"]
```

A useful service under overload is one that continues completing valuable work without letting queues grow indefinitely. The request admission decision needs to occur early enough to avoid expensive business processing. At the same time, rejecting traffic arbitrarily could make the service appear down even if CPU is healthy. Correct identity and policy match matter just as much as raw throughput.

## 2. Rate, throughput, concurrency and waiting time

Rate is work arriving per unit of time. Throughput is work actually completed per unit of time. Concurrency is the number of operations outstanding. These quantities are related but they are not interchangeable.

Little's Law, for a stable observation interval with consistent definitions, gives:

```text
mean number in system = effective arrival rate × mean time spent in system
L = λ × W
```

Take 2,000 admitted requests/s, with each request spending an average 50 ms in service and queues. Expected mean in-flight work is 2,000 × 0.05 = 100 requests. If a downstream database gets slower and mean time grows to 500 ms, admitted rate is unchanged but mean in-flight work is now about 1,000. If a worker pool holds at most 300 concurrent operations, the latter state cannot remain stable at 2,000/s. Excess work queues up or is rejected. The rate limiter must be supplemented by a concurrency cap, deadlines, and load shedding where necessary.

This is a common interview trap: if average response time is 50 ms, do not multiply RPS by p99 latency and call the answer exact average concurrency. Little's Law uses means, not percentile substitution. P99 is separately valuable for the user experience and for tail risk. A limit derived from a fast baseline should be reconsidered when service time or request cost changes.

## 3. One request can consume very different resources

Two authenticated calls arrive at the same rate. One requests a small cached item and the other runs an expensive search. The first takes 5 ms of CPU. The second takes 100 ms. Counting both as one request is easy and transparent, but it does not enforce equal resource usage.

One approach assigns a standard cheap call a cost of 1 and the heavy operation a cost of 20. A token bucket that admits 200 work units per second can allow 200 cheap calls or ten expensive calls per second in the long run (subject to burst). This is an estimate, not actual CPU accounting. It can be calibrated from profiling, and cost should come from an authenticated policy or validated request classification. An untrusted client must not select an artificially cheap cost.

For GPU inference, input and output tokens, batch shape, model, context length, KV cache and sequence concurrency change the actual cost. Separate request quota, work token budget, and concurrent resource guards are often necessary. The system must define what happens when estimated and actual costs disagree.

## 4. Quota enforcement and protection operate at different timescales

A monthly quota may prevent a tenant from consuming more than its purchased plan. It says little about whether all remaining monthly requests can arrive in ten seconds. A per-second token bucket protects burst and average rate but says little about monthly billing. A concurrency guard protects a slow dependency but does not impose per-tenant fairness.

| Control | State retained | Decision example | Why a separate control may matter |
|---|---|---|---|
| Monthly quota | Durable usage | 1M calls/month | Commercial contract; needs durable reconciliation |
| Rolling minute | Recent call usage | 100 calls/60 seconds | Short-term fairness |
| Burst/rate budget | Available tokens | 20 burst and 5/sec refill | Bound average and burst |
| Concurrency guard | In-flight operation count | Max 20 open calls | Bound memory, connections, expensive work |
| Load shedding | Health signal and priority | Reject low priority when queue age rises | Adapt to service saturation |

**Backend protection cannot be guaranteed by an individual client quota alone.** One thousand distinct callers staying within 100 calls/min each can still present 100,000 calls in the same minute and may synchronize into a burst. The system needs aggregate resource protection too.

## 5. A denial can be a successful outcome

At the limiter, correct denial of a call that exceeded its policy is a successful decision. At the user-facing service, a conforming customer experiencing a false denial is an availability or correctness problem. Keep quota-denied, unexpected error, and degraded decision outcomes separate. Measuring only HTTP success codes conflates these.

Imagine 10,000 attempted decisions, 2,000 correctly denied, 7,990 allowed correctly and ten decision errors. Decision availability is 9,990/10,000 = 99.9% if the contract defines those correctly denied as good and the ten errors as failures. The backend receives substantially less traffic. But we cannot compute the true false-admission rate from status codes alone; it needs expected policy behavior, model testing or sampled reconciliation. See 17 for detailed instrumentation.

## 6. Distinguish a quota from a security boundary

Rate limiting can slow brute-force attempts and abuse but it cannot establish who someone is. Authentication, authorization, credential security, anti-automation controls and backend validation remain necessary. Network-level volumetric attacks need earlier defenses. Quotas on an untrusted client-provided username or forwarding header can harm unrelated users if the attacker can spoof the key. A robust design derives descriptors from trusted ingress metadata and authenticated identities where available, then chooses how to handle unknown identities before auth.

**Speakable senior answer:** “The rate limiter should protect a constrained resource and define an explicit quota contract. I first define the unit, identity and time semantics. I use bounded burst and concurrency limits as separate controls because unchanged RPS can still overload a slower backend. I size the admission layer for offered traffic, not just admitted traffic. I instrument correct quota denial separately from unexpected errors and validate the chosen limits with realistic load tests.”

Next: [02 — Requirements](02-requirements-and-placement.md).
