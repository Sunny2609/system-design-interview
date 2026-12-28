# Design a Rate Limiter — Senior SRE / DevOps System Design Study Guide
**DevOps · SRE · Platform Engineering · Kubernetes · AI Infrastructure**

Original study guide for the rate-limiting topics associated with Chapter 4 of Alex Xu's *System Design Interview – An Insider's Guide, Volume 1*. The explanations, architecture, examples and exercises are independently written; this is not a reproduction or a substitute for the book.

**Audience:** engineers preparing for senior (roughly 6–10 YOE) system-design and reliability interviews at Google, NVIDIA, Microsoft, Apple, Meta and other demanding product companies. Questions are practice prompts, not verified company interview questions.

**Study checkpoint — Part 1:** fundamentals through all five algorithms, high-level architecture, policies, quota responses, retries and operational foundations discussed so far. Advanced distributed architecture, synchronization and multi-region correctness will be expanded in Part 2. Some introductory distributed failure considerations already appear here because they are necessary to make the algorithms meaningful.

## One-picture design

```mermaid
flowchart TD
    U["Clients"] --> E["Edge protection / load balancer"]
    E --> G["API gateway<br/>identity + route normalization"]
    G --> L["Rate limiter<br/>stateless decision replicas"]
    P["Versioned policy store"] --> C["Local validated policy cache"]
    C --> L
    L <-->|"Atomic quota decision"| R[("Redis primary / shard")]
    L --> D{"Admitted?"}
    D -->|Yes| S["Kubernetes service"]
    S --> B["Backend pods + dependencies"]
    D -->|No quota| H["429 + retry guidance"]
    D -->|Dependency failure| F["Defined fallback or 503"]
    L -.-> O["Metrics, logs, traces, alerts"]
    B -.-> O
```

In a real external-decision architecture the gateway calls the rate-limiter service and forwards or rejects the original request itself. The diagram abstracts that coordination. Local middleware is another valid implementation.

## Reading map

| Part | Read | Core interview skill |
|---|---|---|
| 00 | [Interview framework](00-interview-framework.md) | Scope and lead a 45–60 minute design round |
| 01 | [Fundamentals](01-fundamentals.md) | Explain quotas, overload, fairness, traffic shaping |
| 02 | [Requirements and placement](02-requirements-and-placement.md) | Decide what to limit and where |
| 03 | [Token bucket](03-token-bucket.md) | Refill, burst capacity, weighted requests |
| 04 | [Leaky bucket](04-leaky-bucket.md) | Queue, paced output, latency trade-off |
| 05 | [Fixed window counter](05-fixed-window-counter.md) | Counter keys and boundary flaw |
| 06 | [Sliding window log](06-sliding-window-log.md) | Exact rolling limit, sorted sets |
| 07 | [Sliding window counter](07-sliding-window-counter.md) | Weighted approximation and rotation |
| 08 | [Algorithm selection](08-algorithm-selection.md) | Defend trade-offs with requirements |
| 09 | [High-level architecture](09-high-level-architecture.md) | Draw and walk a real request |
| 10 | [Redis, atomicity and state](10-redis-state.md) | Understand shared state, TTL, races |
| 11 | [Capacity and memory planning](11-capacity-planning.md) | Calculate RPS, Redis memory and headroom |
| 12 | [Rules and GitOps](12-rules-and-gitops.md) | Manage policies safely |
| 13 | [HTTP contract and asynchronous work](13-http-contract.md) | Return 429, 503, retry hints |
| 14 | [Backoff, jitter and retry storms](14-retry-mechanisms.md) | Prevent client amplification |
| 15 | [Idempotency and resilience](15-idempotency-and-resilience.md) | Safe retries, circuit breakers, concurrency |
| 16 | [Kubernetes and AI infrastructure](16-kubernetes-ai-infra.md) | Protect services and GPU workloads |
| 17 | [Observability and SLO foundations](17-observability.md) | Diagnose and measure correctness |
| 18 | [Incident playbooks](18-incident-playbooks.md) | Practice 16 production scenarios |
| 19 | [Mock interview](19-mock-interview.md) | 45-minute walkthrough and follow-ups |
| 20 | [Question bank](20-interview-question-bank.md) | 110 practice Q&A |
| 21 | [Revision cheat sheet](21-revision-cheatsheet.md) | Recall formulas and decisions |
| — | [Deep-dive investigations and answers](deep-dives/README.md) | Extended practice |
| — | [Labs](labs/README.md) | Runnable Python, Redis Lua examples and test instructions |
| — | [Diagrams index](diagrams/README.md) | Redraw the most important flows |
| — | [Study continuation](22-next-session.md) | Explicitly deferred advanced topics |
| — | [References](23-references.md) | Primary documentation for further reading |

## Expanded edition — how to use the material

This edition retains the earlier quick-reference content and adds substantive technical walkthroughs under **Deep dive** headings in the same files. Read those sections before using the question bank. The numerical examples are based on stated assumptions, and the production discussions distinguish normal operation from degraded behavior. The goal is to be able to independently derive the design on a whiteboard and reason about its reliability.

| Learning activity | Material |
|---|---|
| Simulate decisions by hand | Algorithm walkthroughs in 03–07 |
| Trace a request from edge to Redis and backend | 09 and 10, including a second-by-second failure walkthrough |
| Derive capacity, memory and concurrency | 11, including an internally consistent regional sizing case |
| Design and roll out policies | 12–16 |
| Diagnose and mitigate failures | 17–18, [extended incident investigations](deep-dives/incident-investigations.md) |
| Practice long technical answers | 19–20, including [20 extended technical answers](deep-dives/interview-answers.md) |
| Try it on a local machine | [HTTP gateway practical](labs/http/README.md), plus original Python and Lua exercises |

## Learning method

1. Read a topic, then redraw its Mermaid diagrams without looking.
2. Calculate the examples manually; explain why each rejected request was rejected.
3. Run the Python labs, change their thresholds and add a boundary test.
4. Rehearse the 30-second answer first, then the deeper SRE follow-up.
5. Use the incident playbooks: articulate **symptom → hypothesis → evidence → mitigation → verification → prevention**.
6. Practice the mock interview with a whiteboard and a 45-minute timer.

All rates, costs, thresholds, architectures and SLO numbers are illustrative unless explicitly measured. Python labs are educational models; Redis scripts are single-key or same-slot examples, not a production deployment.

## Contents and navigation
The numbered Markdown files are deliberately flat to match a chapter-based repository. GitHub renders the Mermaid code blocks automatically. The labs contain standalone code and no credentials. No existing repository files need to be changed; optionally link this folder from the root README.

See [validation and known limitations](VALIDATION.md) for the checks completed on this edition.
