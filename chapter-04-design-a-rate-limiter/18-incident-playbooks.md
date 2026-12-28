# 18 — Production Incident Playbooks (Senior SRE)

All scenarios are fictional interview drills. Commands refer to a lab or authorized production access. Do not execute mitigation without assessing blast radius, approvals and the actual runbook.

## Universal response sequence

```mermaid
flowchart TD
 A["Confirm user impact / declare incident"] --> B["Compare traffic, errors, latency, saturation"]
 B --> C["Inspect recent changes + affected scope"]
 C --> D["Form hypotheses and gather evidence"]
 D --> E["Bound damage / rollback / degrade"]
 E --> F["Verify correct admissions and backend health"]
 F --> G["RCA, ownership and preventive tests"]
```

State the user impact, identify affected route/tenant/region, establish timeline and change correlation, mitigate safely before root-cause perfection. Assign incident lead and communicate progress. Afterwards document contributing causes, why defenses failed, corrective actions and verification.

## 01 — Sudden false 429 after policy deployment
**Signals:** 25k original RPS unchanged; 429 rises 1%→35%; Redis normal; backend CPU falls. **Check:** config version per replica, route matching, units, threshold, weight calculation; sample conforming requests and replay boundary cases. **Mitigate:** roll back the specific bad rule or deployment, preserve other security policies. **Verify:** expected rejection distribution and eligible success recover. **Prevent:** schema checks, shadow comparison, canary and automatic rollback based on false-denial indicators.

## 02 — Boundary burst overload
**Signals:** every minute boundary sees brief admission spike and backend p99/503. **Check:** aggregate per-second counts around boundary, fixed-window keys and quota semantics, synchronized client schedules. **Mitigate:** protective per-second cap/concurrency guard. **Prevent:** token bucket with explicit burst cap or sliding algorithm for rolling contract; load test adjacent windows. A sliding log alone permits an idle-to-burst jump.

## 03 — Redis memory 95%, evictions increasing
**Signals:** state-store p99 250ms, memory 95%, backend 503 rising. **Check:** INFO memory/stats; TTL and MEMORY USAGE on sampled scoped keys; ZCARD for large logs; request/key distribution. **Mitigate:** cap expensive scopes, isolate hot traffic, scale measured storage or apply controlled fallback; avoid deleting all state. **Verify:** no rising evictions, p99 improves, quota checks match expectations. **Prevent:** expiry tests, capacity headroom, isolated quota store and guarded noeviction (handle write rejection).

## 04 — Keys have no TTL
**Signals:** key count rises despite stable active clients, TTL=-1. **Check:** recent code path that increments without atomic expiry, sample read-only keys and compare expected retention. **Mitigate:** roll back, safely repair confirmed old inactive keys using batched scoped operations after change approval. **Prevent:** atomic create/update expiry and tests that keys disappear when irrelevant.

## 05 — Over-admission under concurrency
**Signals:** five-per-minute policy admits seven when multiple pods receive simultaneous requests. **Check:** trace read/check/increment; reproduce from count=4 using parallel callers. **Mitigate:** roll back unsafe split operations, temporarily set conservative guard. **Prevent:** atomic script, concurrency invariants and load tests on multiple replicas.

## 06 — Redis unavailable
**Signals:** dependency timeouts, unknown decisions, gateway latency, possible 503. **Check:** endpoint health, network, DNS, authentication, failover state, connection pool and timeouts. **Mitigate:** declared endpoint fallback; protect backend with bounded local budget, fail closed for risky scopes. **Verify:** allowed volumes below safe capacity, correct error contract, reconnect gradually. **Prevent:** HA testing and dependency chaos exercises; no unbounded retry.

## 07 — Redis failover lost recent counters
**Signals:** unexpected admissions after primary switch; lag or replication errors before failover. **Check:** failover timeline, replica replication lag, compare sampled expected state vs new primary. **Mitigate:** risk-based conservative quotas while history stabilizes. **Prevent:** quantify state-loss tolerance and use stronger authority where strict guarantees require it. Ordinary Lua atomicity does not fix replication loss.

## 08 — Hot customer overwhelms one shard
**Signals:** aggregate CPU fine, one shard saturated; one tenant owns disproportionate decisions. **Check:** per-shard latency/CPU, sampled key distribution, bounded inspection of high traffic tenants. **Mitigate:** per-tenant or local upstream guard, isolate customer workload. **Prevent:** load tests with skew, budget allocation or dedicated partitions. Simply adding shards won't split a single hot key.

## 09 — Time unit or clock skew regression
**Signals:** periodic simultaneous false admits/denies, inconsistent window IDs across pods. **Check:** compare server/client clocks and milliseconds vs seconds, NTP offset and config changes. **Mitigate:** revert time math, route to consistent authority; avoid arbitrary clock changes. **Prevent:** injected-clock boundary/rollback tests, consistent time units.

## 10 — Retry storm
**Signals:** original traffic 10.2k RPS, retries 35k, Redis/backend CPU high. **Check:** client SDK and gateway retry configurations, Retry-After handling, traces with attempt count, triggering failure. **Mitigate:** cap retries, jitter, circuit breaker, targeted rollback; keep backend limits. **Verify:** retry/original ratio falls, p99/5xx and queue recover. **Prevent:** retry budgets, integration tests for 429/503/timeouts.

## 11 — Thundering herd at reset
**Signals:** periodic retry waves despite exponential backoff. **Check:** client timestamps; synchronized timers, fixed Retry-After reset, missing jitter. **Mitigate:** jitter *after* required waiting time, stagger workloads, bounded attempts. **Prevent:** simulate many clients on same reset, use jitter and adaptive caps.

## 12 — HPA creates Redis connection storm
**Signals:** pod replicas grow, state-store connections surge, pool timeouts. **Check:** connection pool max × replica count, readiness and startup patterns, Redis client limits. **Mitigate:** limit pool and ramp-up, pause harmful scaling changes under incident leadership; preserve backend guard. **Prevent:** connection budgets, startup jitter, autoscaling tests including Redis constraints.

## 13 — Queue grows while API appears healthy
**Signals:** async API returns 202 quickly; oldest job age exceeds SLA; DLQ rising. **Check:** arrival vs dispatch and completion rates, slow dependencies and retries, message age. **Mitigate:** stop accepting work beyond safe backlog, prioritize urgent jobs, cap retries, add consumers only if downstream permits. **Prevent:** age-based admission, idempotency, per-class worker bulkheads.

## 14 — Shared corporate IP false positives
**Signals:** many customers from one NAT IP get 429; other users unaffected. **Check:** trusted source extraction, authenticated principal distribution, IP-only policy scope. **Mitigate:** switch authenticated quota to per-user/tenant and retain coarse IP abuse guard. **Prevent:** NAT test scenarios, verified proxy-chain handling, bounded identity cardinality.

## 15 — Paid tenant traffic degrades others
**Signals:** one tenant dominates allowed work, shared dependency P99 rises though all individual users comply. **Check:** per-tier metrics, aggregate tenant quota, workload cost mix. **Mitigate:** tenant budget, concurrency bulkhead, reserve capacity for critical classes. **Prevent:** hierarchical limits and load testing with skew and expensive requests.

## 16 — Timeout and duplicate payment risk
**Signals:** clients report retries after 504; duplicate logical business operations suspected. **Check:** correlate idempotency keys and transaction records, verify in-progress/committed outcome; preserve audit evidence. **Mitigate:** stop unsafe automatic retries and escalate reconciliation via authorized business process. **Prevent:** transactional idempotency, stable operation keys, retryable-error policy and tested response-loss scenario. Do not undo payments automatically from incomplete logs.

## Useful commands (read-only triage)
```bash
kubectl get pods -n platform -o wide
kubectl get hpa -n platform
kubectl describe deployment rate-limiter -n platform
kubectl rollout history deployment/rate-limiter -n platform
kubectl logs deployment/rate-limiter -n platform --since=10m --tail=200
kubectl get events -n platform --sort-by=.lastTimestamp
redis-cli INFO memory
redis-cli INFO clients
redis-cli INFO stats
redis-cli INFO replication
redis-cli SLOWLOG GET 10
```
Use approved contexts/credentials and actual namespace; sample logs across replicas and traces. Do not assume one deployment log represents every pod. Metrics may be delayed or missing; verify customer outcome separately.

Next: [19 — Mock interview](19-mock-interview.md).

## Expanded practice

Continue with [Extended incident investigations](deep-dives/incident-investigations.md) for step-by-step senior-level reasoning and follow-up questions.
