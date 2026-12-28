# 04 — Leaky Bucket (Queue-based Traffic Shaper)

## Concept

Imagine a bounded waiting area outside a service counter. Arrivals can be irregular; the dispatcher releases jobs at a configured pace. When the waiting area is full, excess arrivals are rejected. Unlike token bucket, a queue-based leaky bucket aims to smooth outbound work, not just meter incoming work.

Two settings: maximum queued work Q and dispatch/drain rate d jobs per second. A practical shaper also imposes a maximum queue age and a concurrency limit on downstream execution.

```mermaid
flowchart LR
    U["Bursty arrivals"] --> A{"Queue space?"}
    A -->|Yes| Q["FIFO queue<br/>capacity 10"]
    A -->|No| R["Reject"]
    Q -->|"2 releases/sec"| W["Paced dispatcher"]
    W --> D["Backend workers"]
```

## Example

Capacity 10 **waiting entries**, dispatch 2/sec (one job every 0.5 s); assume first dispatch after 0.5 s and execution happens separately.

| Time | Event | Waiting |
|---|---|---:|
| 0.0 | 10 arrive, all admitted to queue | 10 |
| 0.1 | 1 additional arrival rejected | 10 |
| 0.5 | Dispatch first | 9 |
| 1.0 | Dispatch second | 8 |
| 2.5 | Dispatch fifth | 5 |
| 5.0 | Dispatch last | 0 |

The tenth job waits 5 s before dispatch. If the client's deadline is 2 s, accepting the whole burst may be wasteful. Queue waiting estimate for a new admitted job with k jobs ahead is roughly (k+1)/d depending on tick alignment. Queue capacity does not increase drain capacity.

## Two interpretations

“Leaky bucket” often refers to a **queue shaper** that schedules actual execution. A leaky-bucket meter may instead maintain a virtual backlog that decays over time, then accept/reject immediately. A virtual meter does not itself delay downstream work. Clarify which one the interviewer wants. The queue-based model is the one taught here.

## Implementation

```python
from collections import deque

queue = deque()
capacity = 10

def offer(job):
    if len(queue) >= capacity:
        return False
    queue.append(job)
    return True
```

A separate dispatcher owns the pacing and removes one job at its scheduled tick. Do not implement a worker as “process job, then sleep 0.5” and claim a constant 2/s: execution time adds to the interval. See [deterministic shaper lab](labs/python/limiters.py). It simulates ticks and does not actually execute jobs.

## Production architecture for async jobs

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway
    participant Q as Bounded durable queue
    participant W as Paced consumer
    participant B as Backend
    C->>G: Submit async job
    G->>Q: Enqueue if quota and room
    alt Accepted durably
        Q-->>G: Acknowledgement
        G-->>C: 202 + job ID
        W->>Q: Receive under dispatch budget
        W->>B: Execute with idempotency
    else Queue full
        G-->>C: 429 or 503 per contract
    end
```

Actual queue might be Pub/Sub, Kafka or RabbitMQ. Define durable acknowledgement, bounded backlog, age, worker concurrency, cancellation, idempotency, ordering scope and DLQ handling. A global fixed output rate requires coordination across consumers; N consumers each draining at d can otherwise emit N×d. Scaling consumers without increasing the downstream admission budget may overload the backend.

## Advantages / limitations

| Advantage | Limitation |
|---|---|
| Smooth dispatch rate | Adds latency and uses queue memory |
| Absorbs a bounded burst | Queue full means useful traffic may be rejected |
| Useful for background jobs | Requires coordination, failure recovery and deadlines |
| Decouples producer/consumer | Queueing does not guarantee completion or throughput |

Complexity: enqueue/dequeue O(1) with a deque; memory O(Q) per queue, or virtual state O(1) for a meter. Count queued work and in-flight work separately.

**SRE dashboard:** queue depth, oldest age, dispatch rate, completion rate, queue rejection, worker saturation, DLQ size. Alert on time-to-drain/deadline rather than depth alone. If arrival rate stays above drain rate, backlog grows until admission stops.

**30-second answer:** “I use bounded queue-based leaky bucket for workloads that can wait. It admits bursty inputs but releases jobs at a controlled rate. The cost is queuing delay, memory and delivery semantics. I enforce backlog and age limits and use a separate concurrency guard.”


---

# Deep dive — pacing work, queueing delay, and backpressure

## 1. The two interpretations of a leaky bucket

A queue-based leaky bucket accepts jobs into a finite queue and releases them at a controlled rate. It is a traffic shaper. This matters when an external provider accepts only a steady dispatch rate, for example a notification vendor with a measured safe throughput of 20 messages/s. The incoming requests can arrive irregularly, but the consumer releases work in paced intervals.

A second interpretation is a meter that maintains a virtual backlog and drains it mathematically over time. It can admit or reject immediately based on its virtual capacity. It has a close relationship to token-bucket policing under compatible parameters. It does not enforce perfectly spaced physical dispatch just because its name contains “leaky”. In the interview clarify which model you are using. Here the physical queue variant is the primary example.

## 2. Detailed finite-queue scenario

Suppose 12 jobs arrive at t=0. Queue capacity Q=10 waiting jobs, drain rate μ=2 jobs/s, and the first dispatch occurs at t=0.5 seconds. Assume FIFO, no job cancellation, equal units and a dispatcher which can always release on schedule. Ten jobs enter the queue and two are rejected.

| Time | Arrivals | Releases | Waiting after event | Explanation |
|---:|---:|---:|---:|---|
| 0.0 | 12 | 0 | 10 | 10 fit, 2 denied |
| 0.5 | 0 | 1 | 9 | job 1 released |
| 1.0 | 0 | 1 | 8 | job 2 released |
| 1.25 | 3 | 0 | 10 | 2 accepted, 1 denied |
| 1.5 | 0 | 1 | 9 | original job 3 |
| 2.0 | 0 | 1 | 8 | original job 4 |
| 5.0 | 0 | original job 10 | 2 | two newer jobs remain |
| 5.5 | 0 | 1 | 1 | new job A |
| 6.0 | 0 | 1 | 0 | new job B |

The ten original jobs do not complete immediately. The tenth waits five seconds before dispatch under these assumptions. The new jobs that arrived at t=1.25 wait 4.25 and 4.75 seconds respectively. Release time is different from completion time: an external call can take another 100 ms or 5 s. Completion order may differ if processing is concurrent. A synchronous client with a two-second deadline should not be promised success within that deadline if accepted into a five-second queue. Either reject early with useful guidance or expose a genuine asynchronous contract.

```mermaid
flowchart LR
  A["Burst of 12"] --> Q{"Waiting queue Q=10"}
  Q -->|"10 enqueued"| B["FIFO job list"]
  Q -->|"2 exceed capacity"| D["Reject or load shed"]
  B -->|"2 dispatches/s"| W["Paced workers"]
  W --> G["External service"]
  W -.-> M["In-flight cap"]
```

## 3. Derive queue capacity from a delay objective

Queue capacity is not an arbitrary memory setting. For a constant drain rate μ and Q waiting jobs, the last queued job may wait around Q/μ before dispatch under the first-tick convention above. Suppose the service promises that jobs should begin processing in no more than two seconds in healthy conditions. A drain rate of 20 jobs/s suggests a backlog size on the order of 40 jobs per queue if work is homogeneous and the service is operating steadily. Use a smaller threshold for tail variability and reserve time for network and execution. For a 100-job queue at 20/s, a full queue waits about five seconds, so the same promise cannot be met under that scenario.

When average arrival λ exceeds drain μ for duration T, the ideal backlog increases by (λ−μ)T until it reaches capacity. For λ=30/s, μ=20/s and Q=100, a previously empty queue fills in roughly 10 seconds. After that, accepted work cannot exceed drained work for a sustained interval, and excess 10/s must be rejected. A queue can absorb a temporary imbalance, not remove a sustained capacity mismatch.

When arrival rate is lower than dispatch rate, queue may be empty and release schedule may idle. Do not claim it must emit jobs every 50 ms even when no jobs exist. A dispatcher can release at no more than a configured pace or approximate a smooth release pattern under saturation.

## 4. Why simple worker sleeps are misleading

A beginner implementation calls a provider, waits for its response, and then sleeps 1/rate seconds. If call latency is 200 ms and sleep is 50 ms, each sequential worker actually releases at about four per second, not twenty. Conversely, starting many workers each with a 50-ms sleep lets each worker dispatch twenty/s, potentially violating the global limit.

Separate dispatch pacing from execution and concurrency:

```mermaid
sequenceDiagram
  participant G as API gateway
  participant Q as Durable bounded queue
  participant S as Scheduler / pacer
  participant W as Worker pool
  participant P as Provider
  G->>Q: Persist accepted job
  Q-->>G: durable job reference
  G-->>G: Return 202 to client
  S->>Q: Fetch eligible job
  S->>S: Enforce pacing and available in-flight capacity
  S->>W: Dispatch one admitted job
  W->>P: Call provider
  P-->>W: completion or temporary failure
  W->>Q: Ack on success / bounded retry policy
```

For one local worker, monotonic time is useful for scheduling. A distributed worker pool needs a coordinated dispatch budget or explicitly divided allocations. Do not assume distributed clocks are perfectly synchronized. In a real system, delayed retries and requeued jobs should participate in the same dispatch policy so they do not defeat provider limits.

## 5. Data structure and behavior

A local bounded deque makes queue insertion and removal O(1) at either end. This is appropriate for learning, not for a durable production asynchronous system. The lab's LeakyQueue returns scheduled release times as the test advances a deterministic clock. It does not execute a background thread.

```python
from collections import deque

queue = deque()
max_waiting = 10

def enqueue(job):
    if len(queue) >= max_waiting:
        return False
    queue.append(job)
    return True
```

This tiny example has no locking; it is safe only in a serialized caller. In a concurrent service the capacity check and append must be guarded. In a distributed queue, a client checking queue depth and then publishing cannot enforce a strict maximum if numerous producers race. A queue service may have its own capacity configuration, or admission may reserve a slot in an authoritative state with expiry and reconciliation. Ensure lost replies and process crashes cannot leave permanently reserved slots. A complete strict reservation mechanism is beyond this introductory queue lab.

If requests have variable cost, waiting-job count alone is a poor capacity measure. Use estimated queued work (for example processing seconds or tokens) plus job count and age. Weighted fair scheduling can avoid starving small jobs behind a very large job. FIFO is simple but susceptible to head-of-line blocking. Do not promise fairness from FIFO across tenants who submit vastly different amounts of work.

## 6. SRE case: background jobs are healthy at ingress, failing by deadline

The async API returns 202 quickly. Gateway 5xx are low. Yet customer reports say notifications arrive minutes late. Queue depth increases and oldest message age crosses the agreed objective. Check production and consumption rates, dispatch budgets, worker concurrency, provider latency and retry counts. Look for an external provider throttle rather than immediately scaling workers.

If provider is capped at 20/s, doubling consumers may increase 429s and worsen retry load. Temporarily reject new jobs beyond a safe age/depth threshold, prioritize by business class, and apply bounded retries. If capacity is genuinely underutilized due to worker shortage and downstream limits permit, add consumers with a controlled dispatch budget. Confirm recovery by oldest age, completed work rate, end-to-end job SLO and decline in retry amplification, not just low ingress latency.

## 7. When to choose it in an interview

Choose paced dispatch for asynchronous notifications, webhooks, batch submission or a provider with a strict dispatch ceiling. Choose token bucket for interactive read traffic where short bursts are legitimate and waiting introduces latency. If the interviewer asks for a leaky-bucket meter rather than an actual queue, explain its virtual backlog and immediate decision semantics before giving a code sketch. Under both interpretations, the state and admission transition must be consistent for a shared limit.

**Senior answer:** “I will use a bounded queue-based shaper for work that can wait. The queue capacity follows the maximum acceptable delay and measured drain capacity. I enforce dispatch pacing separately from worker concurrency. When arrival exceeds drain for a sustained period, I reject excess work and avoid retry amplification rather than letting backlog grow without bound.”

Next: [05 — Fixed window](05-fixed-window-counter.md).
