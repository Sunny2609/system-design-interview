# 17 — Monitoring, SLIs and SRE Foundations

## Golden signals and correctness

| Signal | What to track |
|---|---|
| Traffic | Original and retry RPS; attempted/allowed/denied by bounded policy and route |
| Latency | Decision histogram p50/p95/p99; dependency RPC; backend latency |
| Errors | Dependency errors, unknown decisions, 503, unexpected 429 |
| Saturation | CPU, memory, connection pool, Redis evictions, script latency, queue age |
| Correctness | Sampled false admits/false denies, boundary regressions, policy version skew |
| Degraded operation | Fallback decisions, fail-open decisions, duration and reason |

A high 429 rate can indicate correct abuse protection rather than an outage. Unexpected throttling of conforming clients is a correctness failure. Measure decision availability separately from backend success. Use bounded labels (route, algorithm, outcome, dependency, region, policy tier); do not label metrics with raw user IDs, request IDs, API keys or URLs. Correlate via sampled structured logs/traces with redaction.

## Example measurement and SLO

Illustrative 28-day target: 99.99% of eligible decision requests receive a correct policy-consistent definitive decision within 5 ms (define eligibility, approximate-policy semantics and classification). For 100M measured events, 0.01% budget = 10,000 bad events. Correct quota denials are good decision events. Unknown decisions, erroneously permitted requests or false rejections are bad if in scope; a fallback can be either depending on explicit degraded contract. Sampled evaluation of correctness complements directly observable service metrics. Do not claim accuracy just from HTTP status.

```mermaid
flowchart LR
    M["Metrics + traces + logs"] --> S["Decision SLIs"]
    S --> E["Error budget and burn rate"]
    E --> A["Alerts / investigation"]
    A --> R["Mitigate, rollback or degrade"]
    R --> V["Verify correct admissions and backend health"]
```

## Sample PromQL

Metric names are examples; use exporter and instrumentation names in your actual system. Counters use rate() and histogram buckets use histogram_quantile().

```promql
100 * sum(rate(rate_limiter_decisions_total{outcome="quota_denied"}[5m]))
  / sum(rate(rate_limiter_decisions_total[5m]))
```

```promql
histogram_quantile(0.99,
  sum by (le) (rate(rate_limiter_duration_seconds_bucket[5m])))
```

```promql
sum by (reason) (rate(rate_limiter_dependency_errors_total[5m]))
```

```promql
sum(rate(rate_limiter_decisions_total{outcome="fallback"}[5m]))
```

```promql
sum(rate(http_client_retries_total[5m]))
  / sum(rate(http_client_original_requests_total[5m]))
```

Handle absent/zero-denominator data intentionally for ratios; low traffic can produce noisy rates. Histogram quantiles are estimates dependent on bucket boundaries; aggregate buckets, not per-pod quantiles.

## Dashboard design

1. Top row: offered RPS, admitted RPS, quota-denied RPS, dependency-error RPS and p99 decision latency.
2. Timeseries: original/retry rates, allowed/rejected by route, backend p99 and 5xx.
3. State layer: Redis CPU, used/max memory, evictions, connections, script latency, response errors, replication lag.
4. Config version distribution, fallback mode and queue oldest age.
5. SLO/error budget burn and links to deployments/traces/runbook.

Illustrative incident: incoming 25k RPS stable, quota denied 35% after release, Redis CPU normal, backend CPU drops. Suspect configuration/logic before capacity. In contrast, if original RPS stable but retries and dependency P99 spike, suspect retry amplification or dependency saturation.

## Alert strategy

Page on user impact or fast SLO burn, not merely a quota-denial threshold. Warning on sustained memory/connection/CPU pressure, noeviction OOM errors, clock offset or approaching queue deadline. Alert on state loss risk (evictions), config mismatch and degraded mode. Tune thresholds and windows.

Next: [18 — Production incidents](18-incident-playbooks.md).
