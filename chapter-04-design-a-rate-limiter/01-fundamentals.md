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

Next: [02 — Requirements](02-requirements-and-placement.md).
