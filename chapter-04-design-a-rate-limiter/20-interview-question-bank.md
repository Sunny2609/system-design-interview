# 20 — 110 Interview Questions & Answers

Practice aloud; then explain the reasoning and failure implications. Product-company-level practice prompts, not verified Google/NVIDIA/Microsoft interview questions.

## Fundamentals and scope (1–10)

| # | Question | Answer |
|---|---|---|
| 1 | What problem does a limiter solve? | Admission control constrains demand, protects finite resources, enforces fairness and usage contracts; not an availability guarantee by itself. |
| 2 | Rate limiting vs throttling? | Rate limiting defines the time budget; throttling broadly delays/restricts work. APIs often reject; shapers delay. |
| 3 | Rate vs concurrency? | Rate measures arrivals per time; concurrency is in-flight work. Slower dependency increases concurrency even at fixed RPS. Use both. |
| 4 | What is backpressure? | Upstream learns it must slow down; examples include explicit rejection, queue-full signals and controlled consumer flow. |
| 5 | Does rate limiting prevent DDoS? | Partial protection only; volumetric traffic may saturate network or gateway first. Edge/network defenses and quotas complement one another. |
| 6 | What does 100/min mean? | Clarify aligned minute versus any rolling interval, whether bursts allowed, and what consumes quota. |
| 7 | Should failed attempts count? | Depends on goal; abuse rules commonly count attempts including failures, while billing may count completed operations. |
| 8 | What scopes matter? | Trusted user, tenant, API key, account/login target, normalized route and global/dependency budgets. |
| 9 | Why not IP only? | NAT shares public IP among users; proxies, IPv6 and spoofable headers complicate identity. Use appropriate coarse guard and verified principal. |
| 10 | Why might a limit be weighted? | Request resource costs differ. Use work credits plus concurrency and actual-cost reconciliation if required. |

## Token bucket (11–20)

| # | Question | Answer |
|---|---|---|
| 11 | What parameters define it? | Capacity B and refill rate r. Current token balance and last refill time are runtime state. |
| 12 | What is lazy refill? | Compute accrued tokens on arrival using elapsed time, capped at capacity, avoiding per-user timers. |
| 13 | Give the formula. | q'=min(B,q+rΔt); allow when q'≥cost; debit cost atomically. |
| 14 | B=10, r=2/s, full. How many immediately? | Ten unit-cost requests; another after 0.5s absent other traffic. |
| 15 | Can token bucket guarantee strict 100/min? | Not simply with r=100/60 and B=100: upper work bound B+rT permits approximately 200 units in 60s. |
| 16 | What if idle for one hour? | Balance caps at B, not unbounded accumulation. |
| 17 | Why not refill once every exact second? | Batch refill introduces uneven availability; lazy fractional accounting can approximate continuous refill. |
| 18 | What TTL is safe? | At least time to refill from empty, B/r, with clock/operational margin when recreated full; validate policy changes. |
| 19 | Cost greater than capacity? | It can never be served under that bucket; reject as unsupported or split work by contract. |
| 20 | How calculate retry hint? | Missing credit divided by r; round up for HTTP delta seconds, no reservation against other calls. |

## Leaky bucket (21–30)

| # | Question | Answer |
|---|---|---|
| 21 | How does queue shaper work? | Bounded queue accepts bursts; dispatcher releases jobs at controlled rate if available; full queue rejects. |
| 22 | How differs from token bucket? | Queue-based leaky bucket paces output; token bucket permits bursts of accumulated credit. |
| 23 | Capacity 10, drain 2/s, initial burst 10. Last job dispatch? | At approximately five seconds if first tick is at 0.5s, assuming no different scheduler timing. |
| 24 | Why add max age? | Work may miss client deadline before reaching dispatcher, wasting resources. Drop/cancel under a documented contract. |
| 25 | What if input rate exceeds drain for hours? | Queue fills then rejects; delay grows only to bounded capacity/age. Queue does not create service capacity. |
| 26 | Does process then sleep guarantee 2/s? | No; processing time adds to interval. Use a paced scheduler; decouple dispatch and execution. |
| 27 | Virtual leaky bucket vs real queue? | A decaying backlog meter can admit/reject immediately; actual queue enforces delayed dispatch. |
| 28 | Can multiple workers each drain globally at 2/s? | Their combined rate becomes N×2/s unless coordinated or allocated. |
| 29 | What if worker dies after completing a job before ack? | Redelivery possible. Durable queue plus idempotent processing and bounded retries. |
| 30 | What monitor? | Queue depth, oldest age, dispatch vs completion rate, rejection, worker concurrency, DLQ. |

## Fixed window (31–40)

| # | Question | Answer |
|---|---|---|
| 31 | Give its state model. | Counter per trusted scope, policy and aligned window ID. |
| 32 | At Unix time 125, window 60s, ID? | 2; floor(125/60). Seconds elapsed 5. |
| 33 | What is the boundary problem? | Adjacent windows permit L near end then L near start; up to 2L in a rolling interval. |
| 34 | Limit 5/min. 5 at :59.9 and 5 at :00.1? | All ten may be admitted in 0.2 seconds under aligned semantics. |
| 35 | Is that a bug? | Only if promised strict rolling or burst protection; correct for explicitly aligned quota. |
| 36 | What complexity? | O(1) operations and active storage per scope with cleanup. |
| 37 | How handle rejected requests? | Either count only accepted or use INCR-then-check counting attempts; document and bound behavior. |
| 38 | Why expire old keys? | Prevent unbounded accumulation; align expiration to retention semantics. |
| 39 | Why INCR alone insufficient in GET/check/INCR? | Individually atomic increments do not prevent concurrent checks observing same value. |
| 40 | Good application? | Daily or hourly aligned usage quota; add burst guard if backend requires it. |

## Sliding log (41–50)

| # | Question | Answer |
|---|---|---|
| 41 | What does the log store? | Individual accepted timestamps (and unique members for Redis) per policy scope. |
| 42 | Give algorithm. | Prune t≤now−W, count, admit/add only if below L, maintain expiry atomically. |
| 43 | Does midnight reset state? | No; each timestamp expires as rolling horizon moves. |
| 44 | At now=100, W=60, timestamps 10,40,50,90; valid? | 50 and 90 under interval (40,100]. |
| 45 | Redis structure? | Sorted set: score time, member unique attempt ID; prune with ZREMRANGEBYSCORE, count ZCARD. |
| 46 | Why not timestamp as member? | Equal timestamps may overwrite one another, undercounting. |
| 47 | Is exact log strict under failover? | Exact only with correct time, atomicity and retained state; async state loss may weaken enforcement. |
| 48 | What is memory complexity? | O(L) per scope when accepted-only entries bounded by limit; attempted logs may be larger. |
| 49 | Redis insertion and pruning complexity? | ZADD O(log N), range deletion O(log N+M), ZCARD O(1). |
| 50 | Does exact sliding log prevent instantaneous burst? | No. After idle, L calls can be admitted immediately. |

## Sliding counter (51–60)

| # | Question | Answer |
|---|---|---|
| 51 | Why hybrid? | Constant state like fixed counter with weighted previous overlap approximating rolling window. |
| 52 | Give formula. | E=C+P(1−elapsed/W). |
| 53 | P=100,C=20, elapsed=24s,W=60? | Weight 0.6, estimate 80. |
| 54 | Why not weight current count? | All requests already admitted in current elapsed interval are within rolling horizon. |
| 55 | E=6.5,L=7: allow? | Floor-before-check allows one; projected unrounded policy rejects. Explicitly choose and document. |
| 56 | Main assumption? | Previous arrivals roughly uniform across window; clustered arrivals can under/overestimate. |
| 57 | All 100 previous requests in overlapping half, estimate 50? | Actual previous contribution 100, underestimated by 50. |
| 58 | Two-window gap after idle? | Old counters irrelevant; reset P and C. One-step rotation uses old C as new P. |
| 59 | Why retain previous counter for up to 2W? | It affects the entire next aligned window; premature TTL can grant excess admissions. |
| 60 | Is it exact if Lua is atomic? | No; atomicity solves concurrent state mutations, not approximation error. |

## Architecture and Redis (61–75)

| # | Question | Answer |
|---|---|---|
| 61 | Why gateway rather than client? | Trusted common enforcement before expensive backend work. Client pacing is cooperative, not authoritative. |
| 62 | Why separate rate limiter service? | Central logic, consistent policies and independent scaling; extra RPC/failure dependency is the cost. |
| 63 | Can middleware work? | Yes; fewer hops, but enforcement code lifecycle and shared state must still be consistent. |
| 64 | Three pods, local limit 5, aggregate? | Up to 15 in same aligned interval; autoscaling changes effective global budget. |
| 65 | Why Redis rather than relational database? | Shared in-memory primitives, atomic state, native expiry; compare durability, latency and consistency requirements. |
| 66 | Why local rules cache? | Avoid external config lookups every request; version and validate last-known-good snapshot. |
| 67 | Config vs state? | Rule is desired policy; Redis runtime state records consumed quota. |
| 68 | What is race condition? | Concurrent readers see same old count and both admit before increments. |
| 69 | How solve at one Redis primary? | Atomic Lua/appropriate transaction; keep operations short, validate args. |
| 70 | Does MULTI/EXEC alone fix prior GET? | No; earlier external read may be stale. Use WATCH with retries or Lua check/update. |
| 71 | Why hash tag? | Redis Cluster co-locates intentionally related keys in one hash slot for atomic multi-key operations. |
| 72 | Does adding shards solve hot single key? | No; one key maps to one shard. Consider local guards, allocations, isolation; trade accuracy for scale deliberately. |
| 73 | Why not read from replica? | Lag can allow requests using stale counts. Authoritative decisions need consistent state access. |
| 74 | Are Redis scripts rollback transactions? | Atomic isolation from other commands, but runtime errors do not necessarily undo earlier writes. Validate first. |
| 75 | What if script executes but reply is lost? | Unknown outcome; blindly retry may charge twice. Use dedupe if required or conservative fallback. |

## Capacity, reliability and deployment (76–90)

| # | Question | Answer |
|---|---|---|
| 76 | 1M users×100 events×100 B? | 10GB decimal if all have that many stored events. |
| 77 | 1M users×2 counters×100 B? | 200,000,000 B = 200MB = 0.20GB. |
| 78 | 200MB plus assumed 30% overhead, 30% capacity free? | Used=260MB; capacity=260/0.7≈371.43MB per instance, not including separate replica capacity. |
| 79 | DAU equals active key count? | No; retention horizon, active identities, rule multiplicity and TTL determine key population. |
| 80 | How size 1M RPS? | Estimate checks/request, benchmark realistic scripts and skew, shard by scope, plan failover and local prefilter, assess consistency. |
| 81 | 20k tested shard capacity, 100k decisions, 70% target? | ceil(100k/(20k×0.7))=8 ideal balanced primaries, plus failure/skew planning. |
| 82 | What is fail open? | Admit despite unavailable decision. Availability benefit but backend and quota risks. |
| 83 | What is fail closed? | Reject if policy cannot be evaluated safely. Protection benefit but legitimate traffic suffers. |
| 84 | Why local fallback not exact? | Replicas may admit independently; scaling and partition alter aggregate quota. Allocate bounded budgets. |
| 85 | HPA vs limiter? | HPA increases supply after delay; limiter controls demand immediately. Neither substitutes for the other. |
| 86 | Redis evicts keys; why correctness issue? | Lost recent usage recreates state with extra allowance. Distinguish intended TTL expiry and eviction. |
| 87 | HA primary/replica means no data loss? | Not for async replication; recent acknowledged writes may be missing after failover. |
| 88 | How do you deploy new quotas? | Reviewed versioned config, schema/invariant checks, canary, compare false rejection and saturation, rollback and explicit state migration. |
| 89 | Why clocks matter? | Window ID, cutoff and token refill depend on time. Standardize units, authority and backward-clock behavior. |
| 90 | Why global plus per-user? | Sum of valid per-user traffic may exceed backend capacity. Apply distinct service/tenant safeguards. |

## HTTP, retries and resilience (91–100)

| # | Question | Answer |
|---|---|---|
| 91 | 429 vs 503? | 429 indicates quota exhausted; 503 temporary service unavailability. Global shedding policies may vary. |
| 92 | Retry-After format? | Standard header uses delta-seconds or HTTP-date. Custom X-prefixed fields vary by API. |
| 93 | Fixed minute at second 45, exhausted; retry hint? | 15 seconds until next aligned window; availability not guaranteed. |
| 94 | What is a retry storm? | Failed calls immediately retry, increasing offered load and causing further failures; measure retries independently. |
| 95 | Base 1s, fourth backoff? | 8s for retry index 3; first four cumulative waiting 15s. |
| 96 | Why jitter? | Randomizes synchronized retry timings, reducing waves; honor server minimum first. |
| 97 | Three layers, three attempts each? | 27 worst-case downstream attempts per original request; not necessarily concurrent. |
| 98 | Retry budget 10% of 10k fresh RPS? | About 1k extra attempts/s under the stated steady budget contract. |
| 99 | How prevent duplicate payment? | Reuse operation-scoped idempotency key, bind request fingerprint and store outcome atomically with effects where possible. |
| 100 | Circuit breaker vs limiter? | Breaker avoids repeated failing dependency calls; limiter meters admitted work regardless of health. |

## Operational and AI platform scenarios (101–110)

| # | Question | Answer |
|---|---|---|
| 101 | 429 high; is service down? | Not necessarily. Validate quota correctness, legitimate user outcomes and backend health. |
| 102 | 429 spike only after config rollout? | Compare rule versions, route match, time units/rounding, replay; rollback affected change and verify. |
| 103 | Redis memory 95%; first actions? | Check memory/evictions/TTL/large keys, capacity and latency. Mitigate safely; don't delete live counters. |
| 104 | Original traffic stable, retries 35k RPS? | Investigate trigger and retry configs; enforce backoff/jitter/budget, preserve backend guard, verify recovery. |
| 105 | Why avoid user_id metric labels? | Unbounded unique time series can overload monitoring. Use bounded groups; sampled redacted logs for drill-down. |
| 106 | How define limiter SLO? | Eligible decisions that are policy-correct and within latency target divided by eligible attempts. Correct denials can be good. |
| 107 | 100M events, 99.99% objective: budget? | 10,000 bad events in the measurement interval. |
| 108 | GPU inference quota: why RPS insufficient? | Prompt/output length, model class and KV memory affect cost; use work budgets, tenant fairness and concurrency/queue guard. |
| 109 | How test failure? | Boundary cases, concurrency, malformed policies, clock/TTL, timeout ambiguity, failover, dependency outage, traffic skew and retry storm in safe staging. |
| 110 | What is the next design deep dive? | Shared quota consistency across regions/shards, hot-key handling, allocations, failover correctness, performance and operational trade-offs; exactness and latency may conflict. |

For deeper scenario practice, see [18 — Incident playbooks](18-incident-playbooks.md) and [19 — Mock interview](19-mock-interview.md).

## Expanded practice

Continue with [Long-form interview practice](deep-dives/interview-answers.md) for step-by-step senior-level reasoning and follow-up questions.
