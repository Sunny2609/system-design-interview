# 21 — Quick Revision Cheat Sheet

## Formulas

| Concept | Formula / invariant |
|---|---|
| Token refill | min(B, q+rΔt) |
| Token bucket interval upper bound | B+rT work units |
| Fixed window | ID=floor(t/W); up to 2L across boundary |
| Sliding log | Keep timestamps in (t−W,t]; count ≤ L |
| Sliding counter | C+P × (1−elapsed/W) |
| Log memory | Active scopes × stored events × assumed bytes/entry |
| Counter memory | Active scopes × records/scope × assumed bytes/record |
| Average RPS | Calls/day ÷ 86,400 |
| Average concurrency | Arrival rate × mean service time under stable conditions |
| Backoff | min(cap, base × 2^n) |
| Full jitter | uniform(0, capped delay); honor server minimum |
| Retry amplification | attempts^layers |
| Error budget | eligible events × (1−SLO) |

## Numbers to remember (illustrations, not benchmarks)
- 1M ×100×100B = 10GB logs; 1M×2×100B=200MB counters; 50× modeled reduction.
- P=5,C=3, elapsed 18/60 → estimate 6.5; policy decides rounding.
- Three pods with local quota 5 → up to 15 aligned admissions.
- 100/min at second 45 exhausted → Retry-After 15 for fixed windows.
- 3 layers with 3 attempts → 27 possible downstream attempts.
- 50k RPS × 3ms mean response → 150 mean in-flight decisions.

## Pick the tool
- Exact rolling: sliding log. Approximate rolling: sliding counter.
- Aligned quota: fixed counter. Average rate + burst: token bucket.
- Paced async dispatch: leaky queue. Bound in-flight work with concurrency.
- Avoid failing dependency: circuit breaker. Safe logical retries: idempotency.

## Draw the essential picture
Client → edge → API gateway → identity + normalized route → limiter RPC → cached rules + atomic Redis → allow/429/defined fallback → backend. Add metrics, config versions and rollback flow. Explain difference between quota state and business state.

## 4-minute interview checklist
- [ ] Clarify identity, burst, exactness, failures and scale.
- [ ] Estimate RPS/counters; give a realistic benchmark plan.
- [ ] Explain algorithm choice and its drawback.
- [ ] Draw accepted, rejected, and unknown outcomes.
- [ ] Explain atomic check/update, TTL, HPA, fallback and state loss.
- [ ] Include retries, jitter, idempotency and concurrency limits.
- [ ] Monitor user impact, latency, saturation and correctness; note advanced distributed trade-offs.
