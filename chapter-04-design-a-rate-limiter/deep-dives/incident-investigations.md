# Extended on-call incident investigations

The following exercises deepen the original [16 incident playbooks](../18-incident-playbooks.md). Every number and environment is hypothetical. For actual production, verify authorization, context, blast radius and runbooks. Commands are diagnostic examples; use least-privilege access and correct namespace/cluster.

## Universal first response

1. Establish who is affected, the impacted objective and start time. Distinguish true customer failures from expected quota denial.
2. Identify the last known good state, related changes, route or tenant class, and the bounded geographical/service scope.
3. Separate offered, admitted, completed and retry traffic, then inspect latency and saturation at each layer.
4. Form specific hypotheses; use evidence that could disprove them. Mitigate impact with targeted reversible action, not speculative destructive changes.
5. Validate recovery from both infrastructure and user perspective. Keep protective controls on while restoring capacity.
6. Afterward document trigger, amplification factors, gaps in detection/guardrails, corrective owners and validation tests.

## Incident 1 — Healthy backend, sudden legitimate 429

**Pager report:** 429 jumps from 2% to 35% in one route after a policy rollout. Original RPS remains 25k/s; Redis CPU/latency normal; backend CPU falls. Users say ordinary browsing now fails.

**Investigate.** Compare 429 by normalized route and binding policy before/after the deployment. If all users over the new intended quota, the counter could be behaving correctly, but policy change may be inappropriate. Check policy revision and actual loaded versions across limiter replicas; rule revision in Git is not necessarily active everywhere. Compare previous and new units, identity scope, transition state, and rounding. A change from 100/min to 100/hour may be syntactically valid but materially wrong. A change from per-user to per-tenant could cause many users to contend for one quota. Verify an authenticated synthetic client that should stay within the policy and replay the decision sequence.

**Mitigate and verify.** Roll back the specific faulty policy/image using approved change flow and confirm full version convergence. If the algorithm changed state type, rollback itself needs compatible state. Do not remove all policies. Verify legitimate success, expected abusive denial, backend CPU/p99 and admitted volume. Compare error budget burn. A drop in 429 accompanied by dangerous backend saturation is not successful recovery.

**Prevent.** Semantic policy CI tests, canary replay, safe state migration, per-route correctness synthetic and visible config version. Interviewers look for change correlation, testing distinction between expected and false denial, and targeted rollback.

## Incident 2 — Minute-boundary spike despite compliant users

**Pager report:** backend p99 spikes every minute at approximately :00 and returns to normal seconds later. Fixed minute limit of 100 per caller. Dashboard 1-minute averages look healthy.

**Investigate.** Use finer time buckets and compare last second of the old window with first second of the new. Sample a controlled user or replay the request timeline. If each aligned window satisfies quota but bursts straddle the boundary, this is algorithm semantics. Inspect concurrent resource occupancy: database workers may take seconds to drain. Look for client sync schedules and retry hints that align requests to the same instant.

**Mitigate.** Add a protective short-term burst or concurrency budget if the backend cannot absorb those windows. Stagger cooperative clients with jitter after reset. Verify change does not unexpectedly reject clients under the documented commercial contract. If rolling fairness is actually required, migrate to a sliding algorithm after stakeholder approval and validation. A fixed counter's race fix will not remove this boundary effect.

**Prevent.** Burst tests aligned to boundaries, explicit window contract, fine-granularity saturation panels and independent backend resource guards. An exact sliding log still admits an idle-to-full burst, so combine it with resource protection when needed.

## Incident 3 — Redis memory pressure and evictions

**Report:** decision p99 rises, state memory ~95%, evictions increase, and some users appear to receive extra credits.

**Investigate.** Confirm per-shard memory, used/max memory, eviction rate and Redis errors. Check whether growth comes from new scopes, a high-limit log policy, missing expiration, unexpectedly large members, or client/replication buffers. Sample safe known lab-equivalent key types and TTL estimates. Compare event occupancy by policy tier. Correlate key eviction with sampled incorrect admissions. Inspect both primary and replica conditions and connection behavior.

**Mitigate.** Reduce workload against hot or high-cardinality policies before exhaustion, activate approved fallback, and expand appropriately sized capacity if feasible. Avoid flushing active state: missing quota history can grant unearned capacity. A noeviction policy may avoid silent data loss but can turn saturation into write errors; ensure explicit handling. For sensitive routes, conservative denial may be safer during uncertainty. Do not change eviction behavior blindly during an incident without understanding the process.

**Verify/prevent.** Confirm memory trend and eviction rate stabilize and representative quotas still enforce. Replay boundary and state-loss tests. Add TTL tests, capacity headroom, segmentation and realistic cardinality pressure tests. Include memory risk in policy review.

## Incident 4 — Key count grows with constant demand

**Report:** active-user traffic unchanged for days, but total keys and memory grow steadily. Several sampled expired-policy keys still have TTL -1.

**Investigate.** Compare expected state lifetime by algorithm to actual TTL. If fixed-window per-window keys never expire, every scope creates another key each interval. Inspect script creation and initialization paths. A split INCR followed by EXPIRE can leave a permanent key if interruption occurs before expiry. Check whether policy version prefixes multiply keys on every deployment. Differentiate intentional retained audit data from runtime state.

**Mitigate.** Stop further accumulation through fixed validated TTL logic and roll-forward/revert. Repair only confirmed irrelevant keys with approved bounded operations. Removing a still-binding previous-window key breaks correctness. Monitor state errors and CPU during cleanup.

**Prevent.** CI expiry tests, live memory growth alerts, retention contracts and isolated namespace. Verify expiration after idle and that active state survives its entire relevant window.

## Incident 5 — Concurrent requests over-admit

**Report:** limit five/min; four requests already accepted. A burst of two concurrent requests through two pods both passes.

**Investigate.** Pin a deterministic test scope/time in staging and alternate request paths; trace the state operation. Both read count=4 before increment? Different keys? Different primary? Was failover or eviction involved? A shared Redis client is not proof of atomic decision. Reproduce using 100 parallel attempts with only one remaining slot. Check if adapter returned success incorrectly despite script denial.

**Mitigate.** Restore atomic read/check/update and canonical state key. For sensitive flow use temporary conservative policy while repairing. Verify with parallel tests across replicas and boundary rotation plus application enforcement.

**Prevent.** Unit and integration invariant tests under high concurrency, review scripts for validation and type compatibility, and operation outcome telemetry. Atomicity on one primary does not imply no data loss after failover.

## Incident 6 — Redis unreachable or slow

**Report:** limiter RPCs time out, gateway error rate increases. Redis may be overloaded, connection pool full, network unavailable or failover underway.

**Investigate.** Compare external decision latency, pool wait, Redis RTT and command latency. Check connection errors, DNS, endpoint failover, authentication or certificate changes, network policy and deployment events. If Redis CPU is low while pool wait is high, adding Redis cores may not solve client-side resource exhaustion. Distinguish error before sending from timeout after sending; latter is potentially committed.

**Mitigate.** Apply documented endpoint-dependent degraded policy. Bound fallback across participating gateway replicas and prioritize core work. Sensitive routes fail closed if required. Avoid repeated mutation RPCs with unknown outcomes. If the limiter itself is overloaded, shed or locally prefilter rather than queue unlimited checks. Restore connections gradually to avoid reconnection storms.

**Verify/prevent.** Confirm state recovery, fallbacks decline, backend headroom holds; validate strict-ish policies under recovered state. Chaos test disconnect and timeout ambiguity in staging. Document what fallback gives up and its maximum aggregate capacity.

## Incident 7 — Quota unexpectedly resets after failover

**Report:** primary failure, replacement starts serving, users temporarily admit above their historical limits. Redis health probe now passes.

**Investigate.** Compare failover timeline, replication lag, last known accepted usage, new primary counters, and policy scope consistency. Redis replication typically asynchronous; a healthy new primary may have older quota state. Also inspect unexpected expiry, restarts and clock movement, which can cause similar symptoms. Determine which guarantees are contractual and which are best effort.

**Mitigate.** If contract cannot tolerate missing history, use conservative fail-closed/degraded behavior within incident policy until relevant window expires or state is safely reconciled. For best-effort limits, apply separate backend cap and monitor possible overshoot. Do not “replay all requests” indiscriminately; duplication can create false denials.

**Prevent.** Define acceptable state loss, test failover with active quotas and consider stronger state authority for strict business/security cases. Replicas improve availability but do not automatically ensure linearizable, lossless updates.

## Incident 8 — One Redis shard saturated, fleet average healthy

**Report:** fleet CPU average 35%, one primary 95%, p99 for a subset of requests rises.

**Investigate.** Plot per-shard RPS, script latency and memory. Inspect whether one global key, tenant key or hash tag concentrates traffic. Review sampled scope traffic with privacy rules. A single key cannot be evenly distributed across many shards just because the cluster size grows. Large deletion batches can produce additional latency.

**Mitigate.** Put an earlier local/cost guard on excessive tenant traffic, isolate high-volume customer/workload or apply conservative protective budget. Tune script work; if distribution of independent keys is uneven, consider safe resharding under documented operational process. Do not impose a broad state migration during a severe outage without need.

**Prevent.** Skewed-load tests, per-shard dashboards, canonical partition strategy and future quota-allocation design where global keys demand it. Understand the accuracy/coordination trade-off.

## Incident 9 — Time skew or unit regression

**Report:** quota resets unexpectedly every few seconds or never resets. Different replicas report different current window IDs.

**Investigate.** Compare expected Unix timestamp units, configuration window units, Redis TIME usage, node clock offset, last accounting timestamps and recent releases. A 60-second rule interpreted as 60 milliseconds fits the symptom of frequent resets. A backwards time jump can cause stale count or rejected updates; forward time jump can expire history. Compare authoritative state time source across requests.

**Mitigate.** Roll back unit/clock logic, preserve conservative enforcement if history is unreliable, and work with time infrastructure owners for safe clock correction. Do not abruptly change production node clocks as an ad hoc fix. Verify with known time fixtures around boundary and skipped windows.

**Prevent.** Explicit unit suffixes, schema and time tests, controlled authority time policy, monitoring offset and regression events. Test failover clocks and document behavior.

## Incident 10 — Retry storm after downstream slowdown

**Report:** original RPS around 10k remains stable; retries jump to 35k/s; Redis pool wait rises; backend 503s rise.

**Investigate.** Identify source and layer of retries. Compare SDK/gateway/service retry settings and request traces showing total attempts. Is a dependency timeout trigger causing retries? Is every layer retrying? Are retry attempts included in limiter traffic? Look for missed Retry-After, unbounded retry loops, or lack of safe retry classification.

**Mitigate.** Cap retries via configured budget, stop unsafe automatic retries, use bounded deadline/backoff and circuit breakers. Prioritize fresh critical traffic while protecting dependency concurrency. Roll back a recent client configuration if evidence implicates it. Scaling the gateway alone may drive more traffic toward the same failing dependency.

**Verify and prevent.** Original-to-retry ratio, admitted and completed rate, backend p99, circuit state and user outcomes. Test overload and nested retry amplification; assign retry ownership and propagate deadlines.

## Incident 11 — Thundering herd after rate reset

**Report:** clients implement exponential backoff, yet gateway sees periodic synchronized spikes. Many 429 responses use identical reset times.

**Investigate.** Plot subsecond retry timestamps. Compare delay algorithms and whether clients respect minimum server delay. If all wait exactly Retry-After and wake simultaneously, deterministic backoff has merely moved the herd. Inspect client job schedulers and periodic cron alignment.

**Mitigate.** Add bounded jitter after the minimum delay, stagger cooperative job start times, and use separate burst guards. Ensure retries stop before client deadline. Verify that peak retry concurrency decreases without prematurely violating the server minimum.

**Prevent.** Simulate thousands of clients sharing one reset; test retry hints, deadline behavior and jitter distribution. Do not promise retry slot reservation.

## Incident 12 — Scaling gateways creates a Redis connection storm

**Report:** HPA doubles limiter pods, Redis clients spike, some new pods fail readiness, p99 worsens despite additional CPU.

**Investigate.** Multiply configured max pool size by desired and surge replica counts. Compare current connections and server/client memory, connection establishment rate, TLS handshake overhead, pool wait, and state-server command latency. Did every new pod prewarm the same large pool immediately? State may be healthy once connections are established but struggling during waves.

**Mitigate.** Correct pool limits and ramp-up, stagger startup, pause a harmful rollout if authorized, and keep emergency bounds aligned with fleet size. Avoid blindly increasing maxclients without understanding memory and file-descriptor limits. Scale state capacity only if measurements show sustainable need.

**Prevent.** Connection budget by max autoscale and surge replicas, startup jitter, readiness tests, load tests with simultaneous HPA and rolling deployment. Verify both normal and degraded behavior.

## Incident 13 — Async job queue meets ingress SLO, misses delivery SLO

**Report:** API returns 202 at nominal p99, but oldest pending jobs are 20 minutes old. Downstream provider dispatch limit is unchanged.

**Investigate.** Compare arrival, dispatch and completion rates, job age, provider latency/429, retry backlog, workers and queue limits. Separate initial jobs from retries. If producer exceeds paced dispatch, queue will grow even if gateway responses are fast. Check whether workers are blocked or failing after acknowledgement.

**Mitigate.** Stop admitting jobs that cannot meet age objective, preserve priority classes, pace retries, and add workers only when downstream budget allows. Communicate pending statuses and follow defined job expiry/cancellation. Avoid acknowledging work as completed merely because it was accepted.

**Prevent.** Queue age as SLI, bounded backlog by delay, provider circuit breaker, idempotent consumer, controlled retry/DLQ and tests for provider outage.

## Incident 14 — Office NAT blocks unrelated users

**Report:** many authenticated employees of one customer behind shared public IP receive 429 while other networks work.

**Investigate.** Determine which policy denied and whether it runs before or after authentication. Validate trusted proxy IP metadata and route match. If the policy is coarse IP, hundreds of real users may share one budget. Check whether an actual abuse pattern shares that address; don't automatically whitelist everything.

**Mitigate.** Keep coarse protective limits but tune them using appropriate risk and traffic context. Move user fairness enforcement to verified user/tenant identity where authentication is possible. Preserve pre-auth protection. Verify affected conforming requests and safety under abuse test.

**Prevent.** NAT/proxy identity design and tests, policy dimension review, route-specific caps and cardinality guardrails. IP alone is often a poor authenticated fairness key.

## Incident 15 — Large tenant monopolizes shared dependency

**Report:** all users obey their individual quotas, but shared database saturation rises when one tenant runs many expensive operations.

**Investigate.** Estimate total aggregate admitted work by tenant tier and route class. Check request cost distribution, in-flight concurrency and database pool isolation. Individual quotas aggregate across many callers and may exceed tested capacity. A single heavy tenant may also create state hot keys.

**Mitigate.** Apply the agreed tenant aggregate and weighted-cost policies, resource bulkheads, and global concurrency guard. Reserve capacity for critical classes where policy permits. Avoid treating each request equally if measured cost is strongly heterogeneous.

**Prevent.** Hierarchical policy requirements, workload-class load tests, per-resource quotas and isolation. Assess fairness alongside utilization; reject based on contract and downstream risk.

## Incident 16 — Timeout may have duplicated a payment

**Report:** client reports a 504 and retry. Support sees possible duplicate debit. Rate limiter permitted both calls.

**Investigate.** Preserve audit evidence and involve authorized payment operations. Trace logical operation keys, payload fingerprints, admission attempts and durable transaction status. Did client reuse idempotency key? Did backend atomically record effect and result, or did provider call commit before local outcome? Timeout is not proof of failure.

**Mitigate.** Stop unsafe duplicate submission or automated retry behavior, use the authorized reconciliation procedure, and return documented pending/known result when possible. Do not blindly reverse a transaction or edit limiter counters. The limiter is a resource guard, not the business ledger.

**Prevent.** Transactional business idempotency, external-provider idempotency/reconciliation, unique stable operation identity per logical request, response-loss and parallel-retry tests, and separate limiter-attempt accounting.

## Close the interview incident answer

End with a verification statement: “I would confirm the user-impact SLI recovered, the policy still enforces its documented semantics, and protected dependencies have safe headroom. Then I'd add a regression test for the identified cause and record the rollback or prevention plan.” Recovery means correct service, not merely fewer alerts.
