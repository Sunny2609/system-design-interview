# 10 — Message Queue and Decoupling

## The problem: slow work blocks fast work

Users apply filters (crop, sharpen, blur) to photos. Each takes ~10 seconds.

**Without a queue (synchronous):** the web server processes the photo while the user's browser spins for 10 s. With 1,000 users doing this, web server CPUs are saturated and even the **homepage** slows down or times out. One heavy feature degrades the whole site.

**With a queue (asynchronous):** the web server drops a job onto a queue and replies in ~50 ms ("processing…"). Separate workers process jobs and notify the user when done. The web tier stays fast.

> **Restaurant analogy:** the waiter (producer) pins an order slip on the kitchen rail (queue) and moves on. Cooks (consumers) take slips one by one. If slips pile up, call in more cooks; if the rail is empty, send some home.

## How it works

- **Producers / publishers** create messages and publish them to the queue.
- **Consumers / subscribers** read messages and do the work the message describes.
- The queue is a **durable buffer** for asynchronous communication.

```mermaid
flowchart LR
    W["Web servers<br/>(producer, ~50 ms)"] -- "publish job" --> Q["Message queue<br/>(photo jobs)"]
    Q -- "consume job" --> K["Photo workers<br/>(consumer, ~10 s)"]
    K --> S3["Object storage<br/>(processed photo)"]
```

> **Durability note:** "durable" means messages survive crashes — written to disk (Kafka) or replicated (SQS). A purely in-memory queue can lose messages.

## Decoupling: what it really means

**Coupled** = two jobs tied together. To scale one, you scale both; if one stalls, both stall.

> **Shop analogy:** one person does billing *and* packing. Slow packing blocks the billing line, and to fix packing you must hire people who do both. Decoupled: the cashier bills and drops goods in a **tray**; packers pack from the tray. Slow packing → hire packers only. Cashier on break → packers keep packing.
> Cashier = web servers · Tray = queue · Packers = workers.

```mermaid
flowchart TB
    subgraph C["Coupled"]
        WS["Web server<br/>pages + photo processing"]
    end
    subgraph D["Decoupled"]
        W2["Web servers<br/>pages only"] --> Q2["Queue"] --> K2["Workers<br/>photos only"]
    end
```

Benefits:
1. **Independent scaling:** busy browsing → add web servers; many photos → add workers only.
2. **Failure isolation:** workers crash → site still works; jobs wait safely in the queue.
3. **Right hardware per tier:** cheap general nodes for web; CPU/GPU-heavy nodes for workers.
4. **Producer works when the consumer is down, and vice versa.**

**Scaling rule:** queue growing → add workers; queue mostly empty → remove workers.

## What the basic picture hides

| Issue | What happens | Fix |
|-------|--------------|-----|
| **At-least-once delivery** | Worker finishes but crashes before acknowledging → message redelivered → processed twice | Make processing **idempotent** (dedupe by job ID) |
| **Poison message** | A corrupt input crashes every worker that tries it, forever | Retry N times, then send to a **dead-letter queue (DLQ)** and alert |
| **Backlog** | Producers outpace consumers | Autoscale workers on queue depth; cap max to protect dependencies |
| **Ordering** | Messages processed out of order | Only guaranteed per partition/key (e.g., Kafka partition key = order_id) |

## Tools

| Tool | Best for |
|------|----------|
| AWS SQS, RabbitMQ | Simple job queues: one message, one worker, then deleted |
| Kafka, Kinesis, Redpanda | Event streams: ordered per partition, many consumer groups, **replay** |
| GCP Pub/Sub, SNS, NATS | Fan-out to many subscribers |

## DevOps lens: you already run a queue

Your **CI/CD system is a message queue**:
- A push triggers a webhook → a build **job is queued** (producer).
- Jenkins agents / GitHub Actions runners **pull jobs** (consumers).
- 10 a.m. push storm → long queue → autoscale runners on queue length (actions-runner-controller, Jenkins Kubernetes plugin).

Other everyday examples: sending email/SMS after an order, PDF invoices, video transcoding, log/event pipelines into Kafka.

In Kubernetes, **KEDA** scales worker Deployments on queue length or consumer lag — the practical form of "add workers when the queue grows".

## SRE lens: what to monitor

| Metric | Meaning |
|--------|---------|
| Queue depth | Messages waiting |
| **Age of oldest message** | How long users are actually waiting — the best alerting signal |
| Consumer lag (Kafka) | How far consumers are behind producers |
| DLQ size | Messages that failed permanently |
| Worker errors / retries | Bugs or a failing dependency |

Example alert: *oldest message older than 5 minutes* — directly reflects user impact.

## Design so far

```mermaid
flowchart TD
    U["Users"] --> CDN["CDN"]
    U --> LB["Load balancer"]
    LB --> WS["Stateless web servers"]
    WS --> C["Cache"]
    WS --> DB[("Primary + replicas")]
    WS --> NS["NoSQL / session store"]
    WS --> Q["Message queue"]
    Q --> WK["Workers"]
```

## AI-infra angle

- Image generation, long document summaries and bulk **embedding** jobs run as queue + GPU workers; scale workers on queue depth.
- Inference servers (e.g., vLLM) queue requests internally and run them in batches — **queue time** is a key latency metric for AI SRE.

## Interview questions

1. **The queue keeps growing.** Compare producer vs consumer rates; check worker errors, DLQ, and the latency of what workers call. Scale workers — but confirm the downstream (DB/API) can take it.
2. **A user got the same email twice.** At-least-once redelivery after a crash before ack. Idempotency key / dedupe table.
3. **SQS or Kafka?** Simple background jobs → SQS/RabbitMQ. Many consumers, ordering, replay, event streaming → Kafka.
4. **How do you autoscale workers?** On queue depth or oldest-message age (KEDA), not CPU; cap max replicas to protect dependencies.

## 30-second interview answer

> "Slow tasks like photo processing shouldn't run in the request path. The web tier publishes a job to a durable queue and returns immediately; separate workers consume and process it. That decouples the two: each scales on its own signal — web on request rate, workers on queue depth — and a worker failure doesn't take the site down. Delivery is at-least-once, so processing is idempotent, failures go to a dead-letter queue, and I alert on the age of the oldest message."

⬅️ [09](09-multi-data-center.md) · ➡️ [11 — Logging, metrics, automation](11-logging-metrics-automation.md)
