# 00 — How to lead a Rate Limiter system design interview

The interviewer is assessing reasoning, not memorization. Do not start with Redis or a favorite algorithm. First establish the contract, then derive design choices from it.

## 45–60 minute framework

| Time | Activity | Evidence of seniority |
|---|---|---|
| 0–6 min | Clarify users, scope, quotas, latency, failure policy | Define what is actually being enforced |
| 6–10 | Estimate peak RPS, active identities, state size | Separate users from requests, peak from average |
| 10–16 | Discuss algorithm choices | Explain burst, accuracy, state and complexity |
| 16–25 | Draw request path, control plane and state store | Narrate accepted/rejected paths |
| 25–35 | Deep dive TTL, concurrent checks, Redis access | Explain an invariant and how it might break |
| 35–42 | Failures, retry behavior, SRE signals, rollout | Make dependency failure policy explicit |
| 42–45+ | Summarize trade-offs and next steps | State what remains unsolved at 10× scale |

```mermaid
flowchart LR
  A["Requirements"] --> B["Estimates"]
  B --> C["Algorithm"]
  C --> D["Architecture"]
  D --> E["Failure modes"]
  E --> F["SLO + operations"]
  F --> G["Trade-offs"]
```

## Clarifying questions to ask aloud

- What is the protection goal: per-customer fairness, abuse resistance, billable quota, peak backend capacity, or all of these?
- Are limits per user, tenant, route, API key, source IP or globally? What about anonymous users?
- Is a minute a calendar-aligned minute or **any rolling 60 seconds**? Do failed attempts consume quota?
- Can callers burst? Do requests have equal cost? Is delayed work acceptable?
- Expected average/peak request rate, burst duration, concurrent calls, number of active identities, regional deployment?
- What are the added p99 decision-latency target, availability target and acceptable over-admission?
- On unavailable state storage, which endpoints fail closed, fail open or use bounded degraded capacity?
- Should policy changes take effect immediately, or within an agreed propagation delay?

## Adopt a contract before drawing

Example assumptions for this guide: 50k peak incoming decisions/sec, up to 1M active identities in a sizing envelope (not necessarily simultaneous), 100 balance requests per rolling minute approximately, strict security counters for login, controlled bursts on normal reads, and a measured per-backend protective ceiling. Target gateway added decision p99 at most 5 ms and decision availability 99.99% over 28 days; validate by testing. Start single region across availability zones. Multi-region exactness is a later design decision.

## Draw → explain → weakness → improve

Begin in-process (simple, not shared). Add a shared counter to resolve replica disagreement. Make check/update atomic to resolve races. Introduce a policy cache to avoid a config read per request. Plan how the gateway handles exhausted quota versus unavailable dependencies. Monitor and load-test before committing to a capacity claim.

## What not to say

- “Redis is fast, so it can do one million RPS.” Benchmark representative scripts, payloads and key distributions.
- “The limiter prevents DDoS.” It is one control; volumetric traffic reaching your gateway may already be too much.
- “100/min means one request every 0.6 seconds.” Most quota algorithms allow bursts.
- “HA guarantees no lost updates.” Asynchronous failover may lose acknowledged counter changes.
- “Every 429 is an SLO failure.” Correct contract enforcement differs from false rejection.

**30-second opening:** “I will first clarify the identity, quota semantics and acceptable burst behavior, then estimate the decision traffic and state footprint. I will put enforcement before expensive backend work, choose a suitable algorithm per policy, keep rules cached and shared decisions atomic, and walk through degraded-mode and retry behavior.”

Next: [01 — Fundamentals](01-fundamentals.md).
