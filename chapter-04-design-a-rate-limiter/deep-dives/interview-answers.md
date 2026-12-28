# Long-form senior system-design interview practice

These are original practice prompts intended for experienced DevOps, SRE, platform and AI-infrastructure interviews. They are not authenticated interview transcripts. Start with a 30-second answer; when the interviewer asks why or how, develop the reasoning below. Rehearse in English.

## 1. Design a rate limiter for 50k RPS

**Model answer.** I would begin by asking what a quota protects and how exact it must be. Assume an authenticated API platform, 50k offered peak RPS, a shared per-user read quota and a strict small rolling login quota, plus backend protection. I would put a coarse guard at edge ingress, derive trusted identity at gateway, and use a separate rate-limit service with stateless decision replicas, local validated policy snapshots and Redis state. For read traffic I might choose a sliding counter given approximate rolling fairness; for login a small sorted-set log preserves exact recent accepted-attempt history under normal operation. Each state transition is atomic. Gateways enforce the returned decision and forward only allowed traffic. A confirmed denial yields 429; an unavailable decision uses a defined per-route fallback/error. Backend caps and concurrency guards complement per-user quotas.

I would estimate state operations from offered RPS and checks per call. With an average 1.6 checks/request, peak state demand up to 80k operations/s. I benchmark representative scripts and key skew to choose primary shards, provision zone-loss capacity and cap connection pools. Monitor decision p99, correct denial, unknown outcomes, fallback, per-shard saturation and user-facing success. Explicitly test boundary and retry behavior.

**Follow-up:** How many Redis nodes? Give an assumption rather than a magic number. If tested capacity 20k ops/s per primary at target latency and plan 70% utilization, need ceil(80k/14k)=6 balanced primaries before skew/failure analysis. Add replicas per availability design. Check memory independently. A hot single key may still bottleneck.

## 2. Why would HPA not solve overload without a limiter?

**Model answer.** HPA changes replica count in response to signals over time. New pods become ready only after scheduling, startup and warm-up; cloud capacity or GPU allocation may be delayed. If ten pods sustainably serve 1,000 RPS each, a sudden 50k burst overwhelms 10k capacity before scaling catches up. A protective guard can immediately constrain offered work to a tested safe admission level. Separate concurrency guards matter too: unchanged RPS can overload a slower database by increasing outstanding calls. Then scale backend using eligible workload and resource saturation rather than blindly responding to every rejected attack/retry.

**Follow-up:** HPA doubles the limiter fleet while Redis is down. If fallback is a local 1,000 RPS per pod, the total doubles. Size the aggregate fallback for maximum participants or allocate disjoint budgets and deny new participants without allocation.

## 3. Why are fixed counters vulnerable at boundaries?

**Model answer.** Each aligned W-second interval owns a counter. In the last few milliseconds of the first window a caller can use L, then another L immediately after rollover. An arbitrary rolling W-length interval can overlap two aligned windows; it may contain about twice the quota. Five calls at 59.9 and five at 60.1 can all be accepted under the 5-per-aligned-minute policy. This is correct if that was the specified contract. Atomicity or Redis Cluster does not address the algorithm's structural reset behavior. Use exact sliding log if hard rolling semantics matter, an approximation if tolerated, and a separate burst cap if the backend needs protection.

**Follow-up:** Could two smaller aligned quotas solve exactness? They may reduce bursts, but every aligned boundary can still create a double burst for its own interval. Define the guarantee rather than claiming a shorter fixed window is exact.

## 4. Derive sliding-counter math on a whiteboard

**Model answer.** Let the current aligned interval be W seconds and e seconds have elapsed. The rolling interval covers all e current seconds plus W-e seconds of previous interval. Current count C already records all arrivals within the current elapsed interval; previous P contains the whole previous interval. Approximate previous arrivals as uniformly distributed, yielding estimated previous contribution P×(W-e)/W. Total E=C+P×(1-e/W). At P=5,C=3,e=18,W=60, E=6.5. Floor-before-decision grants when floor(E)<7; projected unrounded comparison denies because E+1=7.5. State which convention your implementation uses.

**Follow-up:** Can projected comparison guarantee the exact rolling limit? No. All previous arrivals might be in the overlapping region, or none. The two counters discard timestamp distribution. Atomic arithmetic doesn't recover discarded data.

## 5. Strict rolling quota at a billion calls per day

**Model answer.** First identify active scopes, policy limit and actual occupancy. A billion daily calls averages ~11,574 calls/s; peak and skew matter more than daily total. For strict rolling semantics under normal operation, store accepted timestamps as unique members in per-scope sorted sets. Atomically prune old timestamps, count, and insert. Set expiry based on most recent accepted event. A small limit (say five/min) bounds state per scope. A high-limit tier costs more memory and pruning time; test occupancy distribution and expiry bursts. Partition by stable scope. Define failure semantics explicitly because lose/recreate state can weaken a strict guarantee. If the requirement includes strictness across failovers and regions, choose or coordinate a stronger authority and explain latency/availability trade-off.

**Follow-up:** Would you log all denied attempts too? Only if attempted usage is the explicit contract. Unlimited denied-event logging may create an unbounded attacker-controlled state load. Model lockout policy with bounded state rather than blindly appending everything.

## 6. Token bucket for weighted cost

**Model answer.** Define capacity B in work units and refill r units/time. At time t read credit q and last accounting time s, compute min(B,q+r(t-s)). If requested cost c is positive and ≤B and fits balance, debit it. Persist balance and time atomically. A bucket permits at most B+rT credited work in an interval of length T under normal enforcement; this is a steady-plus-burst envelope, not hard rolling count. Token costs are estimated from workload semantics; enforce resource concurrency separately.

**Follow-up:** r=10/s, B=20, request cost 25? The request cannot ever fit under this bucket. Reject as unsupported or revise/split the contract; returning a finite retry time implies impossible future success.

## 7. Explain the queue-based leaky bucket

**Model answer.** Place arrivals into a finite waiting queue and dispatch at a controlled rate. With Q=10 waiting jobs, μ=2/s, and first dispatch after half a second, the last original job waits about five seconds. Choose backlog from allowed waiting time rather than memory alone. A queue only absorbs temporary excess; sustained arrival λ>μ fills Q after roughly Q/(λ−μ). Backend completion may be slower than paced dispatch, so also guard in-flight work.

**Follow-up:** Five workers each dispatch two jobs/s — is global rate two? No, independent workers can dispatch ten/s collectively unless coordinated or budgeted. If semantics require actual spacing, a virtual leaky meter that only rejects cannot do the same thing as physical pacing.

## 8. Why Redis and what are its limitations?

**Model answer.** Quota state is ephemeral, high-frequency and often needs atomic updates and expiry. Redis offers in-memory structures, scripts and TTL, making it a reasonable common choice with measured latency. A relational database can provide durable transactions and may suit strict commercial accounting but must be benchmarked for this traffic. Redis's availability, network dependency, hot keys, memory and async replication are design constraints. I do not assume that every request can hit one primary at arbitrary scale. I validate per-shard script throughput, skew and failover behavior.

**Follow-up:** Does a Redis replica protect correctness? It improves recovery/availability, but reading stale state or promoting a lagging replica can authorize extra requests. Exactness under uninterrupted operation is distinct from durability.

## 9. Debug a race condition and write the atomic invariant

**Model answer.** If counter=4 and L=5, two pods each read 4, decide allow, then increment. Without a compound atomic operation the counter becomes six. An atomic INCR plus returned-value check can be sufficient when all attempts count; accepted-only logic or multiple fields requires a script or carefully designed optimistic transaction. The invariant is that no admission occurs when authoritative post-prune/pre-admission active usage plus cost would exceed the chosen limit. Check, debit and state expiry behavior belong to the same transition.

**Follow-up:** Does MULTI/EXEC automatically fix a GET performed before it? No. Use conditional WATCH plus retries or compute the conditional update inside a script. Keep script bounded; atomicity does not imply arbitrary multi-shard coordination.

## 10. What would you do when Redis goes down?

**Model answer.** A confirmed denial and dependency uncertainty are separate outcomes. For sensitive operations, fail closed if required because unknown state can permit a violation. For low-risk reads, use a bounded local fallback only if aggregate budget protects the backend. Suppose safe degraded rate 10k/s and at most ten participants; allocate up to 1k/s each, with separate burst/concurrency limits. If replicas scale higher, change allocation or disallow new participants. Protect connection pools and use short deadlines; a timed-out state mutation might already have executed. Monitor fallback volume, user impact and verify recovery/possible state loss.

**Follow-up:** Why not fail open everywhere? It raises availability at the decision layer while risking backend saturation and quota violations; it may produce a larger outage. Select based on endpoint correctness and known capacity.

## 11. A single tenant generates 40% of decision traffic

**Model answer.** Check per-shard utilization and key distribution. If all 40% touches one tenant-wide budget key, adding more shards alone won't split that key. Use per-user independent scope distribution, tenant protective prefilter, dedicated partition or a deliberate allocated quota model. A global exact mutable budget necessarily coordinates somewhere. Local disjoint grants can reduce authority traffic but unused grants may strand capacity, and changes/expiry need recovery semantics. Quantify acceptable overshoot and fairness; the advanced allocation protocol is the next design chapter.

## 12. How do you handle 429, 503, and Retry-After?

**Model answer.** For definite quota exhaustion, gateway returns 429 and blocks backend dispatch. A transient service-health failure may yield 503; an unavailable limiter decision follows an explicit contract and shouldn't claim confirmed quota exceeded. Retry-After may be whole delay seconds or an HTTP date. For fixed window, next aligned boundary minus now, rounded up, provides a hint; for log, expiry of enough oldest entries; bucket, missing credit/refill. It does not reserve future admission. Custom X-prefixed headers need documented scope and units. A client respects the minimum, adds bounded jitter, and stops when deadline cannot accommodate another attempt.

## 13. Retries amplify across three layers; quantify it

**Model answer.** If each layer makes three total attempts, the maximum dependency attempts for one logical request can be 3³=27. If there are three retries in addition to first attempt, each layer has four attempts, yielding 4³=64. This is cumulative work, not necessarily all simultaneous. I would assign retry ownership to a layer that understands safety and deadline, use budgets, backoff with jitter, and avoid retries on persistent dependency failures with breakers. Monitor original/retry streams independently.

**Follow-up:** How to implement 10% retry budget at 10k fresh RPS? A defined window allowance may permit around 1k extra attempts/s under steady rates. A retry-specific token bucket controls additional load and burst. Do not unconditionally retry just because one remaining permit exists if the operation is unsafe.

## 14. A payment timed out: can you retry with the same key?

**Model answer.** A timeout does not tell whether the payment committed. A logical-operation idempotency key scoped to authenticated principal, bound to normalized payload, and persisted with the operation outcome can make repeats return the existing result. Concurrent duplicates must not perform a second effect. External side effects need provider idempotency or reconciliation. Admission-attempt IDs and business keys are different: each network attempt still consumes gateway resources; a lost Redis decision is itself an ambiguity. Do not blindly refund tokens or reverse payments based on transport status.

## 15. How do you size state memory for a million users?

**Model answer.** First distinguish daily users from active retained scope keys. For an illustrative worst-case 1M active scopes ×100 retained events ×100 effective bytes/event, exact log uses 10,000,000,000 bytes=10GB decimal. Two record model at 100B each uses 200,000,000 bytes=200MB=0.2GB. These are assumptions, not measured Redis memory. Actual per-key overhead, representation, member length, TTL retention and replication change the estimate. Further, 100M accepted events in sixty seconds implies average 1.67M admitted RPS during that minute; don't combine this envelope with a 50k regional RPS example. Measure representative key memory, occupancy by tier, allocator/clients and headroom.

**Follow-up:** Memory usage 200 MB plus 30% estimated incremental overhead and 30% free required? Used=260; capacity=260/0.7≈371.43MB before additional separately measured replica infrastructure.

## 16. High 429 ratio: what do you investigate first?

**Model answer.** Determine expected enforcement versus false denial. Compare offered/allowed/denied, original/retry rate and route classes; check config version timeline, key scope and actual rule. If 429 increased after deployment while backend CPU fell and Redis is healthy, suspect policy regression or matched scope mistake. Use conforming synthetic trace, compare baseline/new policy and roll back targeted change. Verify expected denials still work and backend is not overloaded. If traffic itself surged, legitimate 429 may be the desired protective outcome, but evaluate consumer impact.

## 17. How will you test correctness under concurrent traffic?

**Model answer.** Derive a deterministic test oracle using trusted time. Cases include exact interval boundaries, equal timestamps, idle expiry, rotation across skipped windows, weighted costs, no refill regression, and parallel calls at one remaining slot. Integration-test multiple gateway replicas calling the same authority, ensure blocked calls do not reach backend, and simulate unknown reply, Redis failover, policy rollout and memory pressure. Measure strict algorithm invariants only within their assumptions and quantify approximation for counter model. Load test raw offered traffic including denied calls and skew. A test passing in one Python process is insufficient evidence for distributed correctness.

## 18. Explain control-plane versus data-plane rollout

**Model answer.** Policy is a reviewed versioned artifact delivered to validated in-memory snapshots; no Git reads in the admission path. CI verifies schema and semantics, tests boundary and unit behavior, and identifies compatibility with existing state. Shadow evaluation is isolated from authoritative state; canary rollout measures false denial and backend health. When limits change, define activation and state migration, don't create a new key without recognizing the reset. Roll back the bad version and verify effective rule convergence.

## 19. GPU inference — why not one RPS limit?

**Model answer.** Inference requests have heterogeneous prompt lengths, output lengths, KV-cache footprint and model execution cost. One request may occupy a resource for much longer than another. Use verified tenant and model budgets, request-rate edge protection plus weighted token/work admission, model-level concurrency and memory constraints, bounded queues and deadline-aware scheduling. Reserve estimated cost and reconcile actual usage when required; ensure cancellation releases actual resources. Track TTFT, inter-token latency, queue age, tokens/s, active sequences, GPU memory and user SLO. Benchmark per model and workload mix. This is particularly relevant to AI infrastructure platform roles.

## 20. Exact global quotas under a regional network partition

**Model answer.** I would not promise both unconditional local availability and an exactly shared fresh global counter while regions cannot coordinate. A single authority or consensus-backed state may enforce stricter sharing at the cost of remote latency/availability under partition. Disjoint preallocated quotas can bound total issuance but leave stranded budget and require safe allocation/recovery. Independent local counters with asynchronous merges offer low latency but may overshoot. State the business tolerance for over/under-admission and protected capacity. Part 2 should design the actual allocation and failure protocols; Part 1 establishes the conflict.

## 21. A four-minute whiteboard version

1. Clarify scope and contract (about 40 sec): per-user, tenant, route, global cap; exact/approximate and burst.
2. Estimate (about 35 sec): offered RPS, checks per request, state occupancy and benchmark capacities.
3. Algorithm (about 40 sec): exact log vs approximate counter vs token bucket depending on workload; explain one limitation.
4. Architecture (about 60 sec): edge, gateway, trusted identity, limiter, local rule snapshot, atomic shared state, allow/deny/error path.
5. Reliability (about 45 sec): TTL, unknown outcomes, state-loss risk and bounded fallback; no unbounded retries; distinguish HPA and concurrency.
6. Operations (about 20 sec): metrics, SLO, rollout, boundary/concurrency/failure tests.

Use this condensed version only after you can answer the longer follow-ups. It is a practice outline, not a constraint on the actual interview's speaking time.
