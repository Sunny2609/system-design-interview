# 00 — How to Approach a System Design Interview (FAANG / MAANG format)

> The interviewer is not grading the final picture. They grade **how you get there**: scoping, numbers, trade-offs, and how you reason about failure.

## The 7-step framework (60-minute round)

```mermaid
flowchart LR
    A["1. Requirements<br/>5–8 min"] --> B["2. Estimation<br/>3–5 min"]
    B --> C["3. API +<br/>data model<br/>5 min"]
    C --> D["4. High-level<br/>design<br/>10 min"]
    D --> E["5. Deep dives<br/>15–20 min"]
    E --> F["6. Reliability +<br/>operations<br/>5–8 min"]
    F --> G["7. Wrap-up<br/>2–3 min"]
```

| Step | What you do on paper | What the interviewer checks |
|------|----------------------|------------------------------|
| 1. Requirements | Two lists: **functional** (3–5 features) and **non-functional** (scale, latency, availability, consistency) | You scope before you build |
| 2. Estimation | DAU → QPS (avg + peak) → storage → bandwidth → cache size | You reason with numbers |
| 3. API + data model | 3–5 endpoints; main tables and keys | You think in contracts |
| 4. High-level design | Boxes left → right; numbered arrows; walk one request end to end | You can compose building blocks |
| 5. Deep dives | 2–3 hardest parts (DB choice, sharding key, cache, consistency) | Depth and trade-offs |
| 6. Reliability + operations | Failure-mode table, SLOs, multi-AZ/region, deploy strategy, monitoring | **Senior / SRE maturity — your edge** |
| 7. Wrap-up | Bottlenecks, what changes at 10x, what you'd cut for v1 | Self-awareness |

## The universal pattern for every step of this chapter

```mermaid
flowchart LR
    D["Draw the<br/>current design"] --> N["Number the<br/>arrows"]
    N --> X["Explain the<br/>request flow"]
    X --> W["State the<br/>weakness"]
    W --> F["Propose the<br/>next fix"]
    F --> D
```

> **Draw → number → explain → weakness → next fix.** Repeat until the design meets the requirements.

## Step 1 — Questions to ask (always)

- Who are the users? Web, mobile, or both? How many DAU / MAU?
- Read-heavy or write-heavy? Rough ratio?
- Latency target (p50 / p99)? Availability target?
- Can data be slightly stale? For how long? Is money involved?
- Single region or global? Any data residency rules (GDPR, India DPDP)?
- What is explicitly **out of scope** for this round?

## Step 2 — Estimation cheat sheet

| Fact | Value |
|------|-------|
| Seconds per day | ~86,400 ≈ 10⁵ |
| 1M requests/day | ≈ 12 requests/second average |
| Peak | 2–3× average (5–10× for events/sales) |
| Availability 99.9% | ≈ 43 min downtime / month |
| Availability 99.99% | ≈ 4.4 min downtime / month |
| Same-AZ round trip | ~0.5 ms |
| India ↔ US round trip | ~200–250 ms |
| Redis GET | ~0.5–1 ms |

**Example:** 10M DAU × 20 requests/day = 200M/day ≈ 2,300 QPS average ≈ 7,000 QPS peak.

## Step 4 — How to draw on paper

1. Clients on the **left**, storage on the **right**, async (queues/workers) **below** the main path.
2. **Number every arrow** (1, 2, 3…) and narrate the write path, then the read path.
3. Label boxes with the **category first**, brand second: "KV cache (e.g., Redis)".
4. Keep two boxes in the corner and update them as you go: **Numbers** (QPS, storage) and **Failure modes**.

## Phrases that signal seniority

- "The trade-off here is X vs Y. Given requirement Z, I'd pick X."
- "This box is a single point of failure. Here's how I remove it."
- "At 7,000 peak QPS a single primary won't hold the writes, so…"
- "I'd define the SLI as the fraction of requests under 300 ms, with a 99.9% SLO over 28 days."
- "For v1 I'd keep it simple and add the queue only when we see this bottleneck."

## Red flags to avoid

- Jumping straight to Kafka / Kubernetes / microservices with no reason.
- Naming tools without saying which **property** you need from them.
- Leaving a SPOF in the diagram.
- No numbers anywhere; no mention of how you'd know the system is broken.
- Running out of time before the deep dive.

## Self-scoring rubric (score each mock 1–4)

| Dimension | 1 (no hire) | 4 (strong hire) |
|-----------|-------------|-----------------|
| Requirements | Starts drawing immediately | Scopes, sets numeric NFRs, confirms |
| Estimation | None or off by 100× | Quick, reasoned, drives decisions |
| High-level design | Missing core parts | Clean end-to-end flow, each box justified |
| Deep dive | Shallow | 2–3 hard parts with trade-offs |
| Reliability + ops | Not mentioned | Failure modes, SLOs, rollout, DR |
| Communication | Silent or rambling | Drives the session, checks in, manages time |

Target before real interviews: **average ≥ 3, no 1s**.

➡️ Next: [01 — Single server](01-single-server.md)
