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


---

# Deep dive — how a senior engineer drives this interview

## 1. Establish the contract before picking a technology

The interviewer may give only the phrase “Design a rate limiter.” That leaves the actual system undefined. A limit can protect an expensive API, prevent repeated attempts on an account, enforce a tenant's commercial plan, regulate GPU allocation, or reduce abusive traffic at the edge. Each objective implies different correctness and failure requirements.

Say: “I would like to identify the subject being limited and the semantics of the limit first. Is this an aligned calendar quota or a sliding quota? Are we regulating requests, work units, or concurrent operations? Should an unavailable limiter block sensitive operations? How quickly must a policy change become effective?”

Do not ask a long list and wait silently. Ask the four questions that most influence your design, then propose assumptions for unanswered points and proceed. Make those assumptions visible on the whiteboard.

| Question | Example decision | Design consequence |
|---|---|---|
| What is a subject? | Authenticated tenant + route | Stable key; gateway resolves normalized descriptors |
| What is a unit? | One admitted request for reads; weighted estimate for costly calls | Token/counter accounting needs positive cost |
| What does limit mean? | Approximate rolling 100/min for read quotas | Two-counter state is plausible; exactness not promised |
| Can callers burst? | Short bursts allowed for reads | Token bucket with separate burst capacity |
| What if limiter state is missing? | Reject risky OTP operations; bounded fallback for reads | Dependency failure is its own decision |
| Scope? | Single region with multiple zones first | Avoid promising global consistency in v1 |
| Expected offered peak? | 50k requests/s | Limiter needs capacity even for denied traffic |

A senior answer labels these as assumptions. If interviewer says “global and strictly exact during a network split”, stop and examine the conflict. In a partition, two independent authorities cannot each freely grant the same globally shared remaining quota while guaranteeing it is never overspent. You can keep one authority, allocate disjoint budgets, or give up availability or exactness. You do not need to solve all regional detail in today's checkpoint, but you must signal the conflict.

## 2. Build the answer in stages, including a deliberately inadequate v1

Start with one application instance and a counter. It is easy to explain and test. Introduce a second replica and show why the same caller can receive two budgets. Put state behind all replicas. Show the concurrent check/update race and replace it with an atomic transition. This sequence demonstrates that each component solves a discovered problem.

Then introduce separate rule configuration, a bounded response contract, and operational safeguards. At each step, say what you bought and what new failure mode you introduced. Shared state solves per-replica disagreement but adds a network hop and dependency. Atomicity solves races on the authoritative primary but not replication loss. A local rules cache improves latency but can be stale. Do not hide those defects.

```mermaid
flowchart LR
    A["Single process<br/>counter"] --> B["Multiple replicas"]
    B --> C["Shared state"]
    C --> D["Atomic quota transition"]
    D --> E["Rules and decision contract"]
    E --> F["Fallback + overload protection"]
    F --> G["SLIs, tests and rollout"]
```

## 3. How to reason aloud when challenged

**Interviewer:** “Why not use one Redis key for everything?”

**Candidate:** “The key would be a serial coordination point. It can work for a small global limiter, but a high-cardinality service with heavy traffic would place almost all traffic on that key's shard. I would distribute subject-level state and decide separately how strong the global capacity limit must be. A local prefilter or disjoint budget allocations can reduce shared global traffic, but that changes fairness and utilization. Before choosing I need measurements of hot-key throughput and the allowed overshoot.”

This answer starts with the actual problem. It does not assume that Redis Cluster can parallelize one key.

**Interviewer:** “Your service says 99.99%. Redis has an outage. What happens?”

**Candidate:** “I distinguish a quota denial from an unknown decision. On sensitive routes, I would avoid proceeding without the required check. For ordinary reads, I can use a bounded degraded budget provided it protects dependencies. I count degraded behavior explicitly in the SLI. A decision that times out after it was applied may be ambiguous, so blindly issuing it again can double-charge. I would document the expected behavior and test failover.”

## 4. The whiteboard quality bar

At the end of forty-five minutes, your diagram and narrative should explain:
- Where a request first meets admission control and how its identity is validated.
- Which component owns policies versus mutable state.
- How one allowed decision changes state and how one rejected decision is returned.
- Why five replicas do not receive five separate global budgets.
- What happens if Redis is slow, missing, or just failed over.
- How per-tenant fairness combines with backend saturation protection.
- Why a retry storm can overwhelm the decision layer even when backend admission is bounded.
- What you would measure and test before deploying a policy change.

You may be asked to write ten lines of pseudo-code for one algorithm. Make the check and state update explicit. If asked for executable code, begin with deterministic inputs instead of sleeps; then demonstrate a boundary test. Say where the local lock stops being sufficient.

## Practice rubric

Score each category 0 (absent), 1 (partially justified), 2 (clear and defended). This is a self-assessment, not a company evaluation rubric.

| Category | Full-credit evidence |
|---|---|
| Requirements | Defines identity, unit, window semantics and failures |
| Numbers | Internally consistent traffic, active scopes, state and concurrency |
| Algorithms | Derives math, distinguishes rolling and burst behavior |
| Architecture | Walks request, decision, state and rule flows |
| Correctness | Explains race and what atomicity guarantees |
| Reliability | Explains dependency uncertainty and bounded fallback |
| SRE | Thoughtful metrics, user impact, rollback and failure tests |
| Communication | Summarizes trade-offs without hiding assumptions |

If you cannot defend one category, return to its module rather than memorizing the next design. A good answer can still be short when the interviewer asks for a brief explanation. The detailed notes prepare you to respond when the interviewer probes.

Next: [01 — Fundamentals](01-fundamentals.md).
