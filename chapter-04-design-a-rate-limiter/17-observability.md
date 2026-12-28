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


---

# Deep dive — build observability that can explain a wrong decision

## 1. Instrument the full request path

Begin with a measurement vocabulary shared by gateway, limiter and backend. Offered requests arrive at gateway. Some are rejected before external decision by coarse policy. Eligible decisions are RPC requests that reach the limiter. Some return allowed, some quota denied, some unavailable or invalid policy, and some use fallback. An allowed admission may subsequently fail in backend. Do not collapse these into one HTTP error count.

Example during a five-minute interval with 50k offered RPS:
- 5k/s coarse local rejects before external check.
- 45k/s external decisions.
- 30k/s definite quota denied, 14.97k/s definite allowed, 30/s unavailable.
- Of unavailable, perhaps 20/s are given a bounded read fallback and ten/s fail closed, depending on their declared policies.
- Backend receives roughly 14,990/s under the simplified assumption no further guards deny.

This is a flow-conservation check: 30,000+14,970+30=45,000. The backend need not see external quota denials. If dashboards show backend RPS vastly above admitted rate, investigate bypass traffic, retries at a lower layer, sampling/window mismatch or metric instrumentation. If gateway receives many more attempts than limiter RPCs, local guards may be correctly rejecting them, or some traffic bypasses the check. Measure each boundary to distinguish.

```mermaid
flowchart LR
    G["Gateway offered 50k"] --> C["Coarse deny 5k"]
    G --> L["External decision 45k"]
    L --> D["Quota deny 30k"]
    L --> A["Allow 14,970"]
    L --> U["Unavailable 30"]
    U --> F["Bounded fallback allow 20"]
    U --> X["Fail closed 10"]
    A --> B["Backend approx 14,990"]
    F --> B
```

## 2. SLI design with a worked error-budget example

Decision availability SLI can be defined as valid definitive policy-consistent decisions received within the declared deadline / eligible decision attempts. Correct denial is a good outcome under this service contract. Dependency error, timeout, invalid policy, or false admission/denial is bad unless an explicitly documented degraded contract classifies it differently. Public user-facing SLI measures successful eligible operations separately. Distinguish decision SLI from correctness tests; measuring truth about all counter decisions can be difficult. Pair observable definitive response/deadline metrics with deterministic tests, synthetic conforming workflows, and sampled replay against a reference model.

If the objective is 99.99% over 28 days and eligible attempts=100 million, error budget = 100,000,000×0.0001=10,000 bad events. In a five-minute interval 13.5 million eligible decisions at 45k/s and 9,000 unavailable (30/s), the instantaneous bad fraction is 9,000/13,500,000≈0.0006667=0.06667%, a burn roughly 6.67× the 0.01% allowed fraction. This isolated interval is almost the entire illustrative 10,000-event budget, *if* it belongs to a 28-day interval containing only 100M eligible attempts. At a sustained 45k/s across 28 days, total events would be far larger. Keep the budget calculation's measurement interval and traffic population coherent. Use actual time-series counts for burn-rate alerts.

A service could be almost always up but consistently wrong for one small tenant. Aggregate SLI might hide that impact. Segment by bounded route, tenant tier or policy class and add synthetic tests for rights and quotas. Avoid putting raw user IDs, request IDs or unbounded path variables into Prometheus labels; they explode timeseries cardinality. For investigations, sampled secured structured logs with redacted identifiers can be used under appropriate privacy/access controls.

## 3. PromQL interpretation

Example application counters:
- rate_limiter_decisions_total{outcome,policy_class,route} increments once per definitive decision RPC or classified error.
- rate_limiter_duration_seconds is a histogram measured from receipt to result including state dependency.
- rate_limiter_dependency_duration_seconds measures state-client operation with bounded outcome label.
- gateway_requests_total{status,route,retry_class} captures original/known retry distinction, when available.

Metric names are invented for this guide and must be adapted to your instrumentation. Sample query:

```promql
sum by (outcome) (
  rate(rate_limiter_decisions_total[5m])
)
```

This shows per-second average decision outcomes over the last five minutes. Grouping by outcome identifies whether denial or failure changed. Rate on a counter handles counter resets according to Prometheus query semantics; compare with restarts and scrape gaps when interpreting. Using absolute totals instead of rates makes every healthy long-running counter look like a constantly worsening problem.

A p99 query from histogram buckets:
```promql
histogram_quantile(
  0.99,
  sum by (le) (
    rate(rate_limiter_duration_seconds_bucket[5m])
  )
)
```
This returns an estimate of the 99th percentile in the unit of the metric (seconds here). It aggregates buckets before computing the quantile. Do not average per-pod p99 values and call it the fleet p99. Ensure bucket boundaries near the decision SLO and a sufficient sample count. If there is no traffic, ratios may be NaN or absent; dashboard and alerting behavior should explicitly account for that.

Retry ratio:
```promql
sum(rate(http_client_retries_total[5m]))
/
sum(rate(http_client_original_requests_total[5m]))
```
An elevated ratio can reveal amplification while normal original demand is stable. If client attempt metadata is absent, estimate with tracing and known retry mechanisms, and state that the ratio is incomplete. Never assume every repeated request is a retry without evidence.

## 4. Design the dashboard's reading order

| Panel | Question | Interpretation |
|---|---|---|
| Offered, coarse denied, checked, admitted, backend RPS | Where is traffic going? | Compare step by step for bypass, spikes, or policy changes |
| Outcome by route/policy class | Who is impacted? | 429 increase on one route may be expected or an accidental change |
| Decision p50, p95, p99 | Is admission path adding latency? | Compare with state and pool times |
| Backend p99, errors, concurrency, queue age | Is protected service healthy? | If backend saturation rises despite correct user quotas, aggregate cap or work weighting insufficient |
| Redis per-shard CPU, memory, eviction rate, connections, replication lag | Where is state bottleneck? | A single shard may saturate while average looks fine |
| Rule version, fallback decisions, restart count | Did change or failure alter enforcement? | Detect mixed versions or degraded state |
| Retry/original rate, Retry-After handling | Is load amplifying? | Delay and budget changes may be needed |

Alerts should connect to user impact or fast budget burn. For instance, a 429 alert alone will create noise on valid quota enforcement. Alert if synthetic conforming calls are denied, if eligible decisions become unavailable, or if backend errors/saturation grow beyond agreed thresholds. A warning for rising evicted keys is valuable even before user errors because state-loss risk threatens correctness. Thresholds shown in notes are illustrative and should be calibrated.

## 5. Structured evidence and traces

In a sampled redacted decision log you might record time, route template, policy ID, policy_version, decision outcome, reason, estimated count/bucket balance when safe, state-operation duration, and correlation ID. Avoid recording raw access tokens, lookup keys containing PII, payment payloads or inference prompt data. Logging every request at 50k RPS can be expensive and influence latency; use sampling for successful high-volume decisions and controlled retention, with sufficient failure evidence. Metrics capture totals. Logs provide sampled detail. Traces show where time was spent across gateway, limiter, state store and backend.

For a suspected false 429, correlate a synthetic conforming request's trace with the policy version and expected state transition. If a single tenant is affected, use an authorized investigation path to inspect its redacted scope. Avoid broad state enumeration during an incident.

**Senior answer:** “Separate correct quota denial from errors, degraded decisions and actual backend success. Monitor original and retry volume, decision p99, pool wait, state per-shard saturation, config convergence and user-facing availability. Validate correctness with controlled traces and reference replay. Use bounded metric dimensions and alert on meaningful impact and burn rates.”

Next: [18 — Production incidents](18-incident-playbooks.md).
