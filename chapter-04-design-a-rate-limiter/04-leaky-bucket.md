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

Next: [05 — Fixed window](05-fixed-window-counter.md).
