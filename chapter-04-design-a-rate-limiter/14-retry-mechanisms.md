# 14 — Retry Storms, Exponential Backoff and Jitter

## Retry storm, with numbers

Backend capacity 10k RPS; fresh traffic 15k RPS. Assume all rejected requests retry exactly next second forever; 10k admissions every second; no deadline or backoff.

| Second | Fresh | Retried | Offered | Rejected |
|---:|---:|---:|---:|---:|
| 1 | 15,000 | 0 | 15,000 | 5,000 |
| 2 | 15,000 | 5,000 | 20,000 | 10,000 |
| 3 | 15,000 | 10,000 | 25,000 | 15,000 |
| 4 | 15,000 | 15,000 | 30,000 | 20,000 |
| 5 | 15,000 | 20,000 | 35,000 | 25,000 |
| 6 | 15,000 | 25,000 | 40,000 | 30,000 |

```mermaid
flowchart LR
    A["Overload / failure"] --> B["429, 503 or timeout"]
    B --> C["Immediate client retries"]
    C --> D["More offered load"]
    D --> A
```

Retries can increase gateway and Redis load even if the limiter protects the backend. Identify triggering failure separately from retry amplification.

## Capped exponential backoff

For retry index n starting at 0:
    cap_n = min(max_delay, base_delay × 2^n)
Base=1s, cap=30s gives 1, 2, 4, 8, 16, 30. Cumulative scheduled waiting after four failed retries is 1+2+4+8=15s (not including call execution). A deadline and max attempts must still bound total time.

Without jitter, thousands of clients that fail together retry at the same instants. This is synchronized retry pressure, often called a thundering herd.

```mermaid
sequenceDiagram
  participant A as Client A
  participant B as Client B
  participant G as Gateway
  A->>G: request at t0
  B->>G: request at t0
  G-->>A: 429
  G-->>B: 429
  Note over A,B: Identical 1-second timer
  A->>G: retry at t1
  B->>G: retry at t1
  Note over A,G: Another synchronized wave
```

## Full jitter

Sample U(0, cap_n); for cap=8s, clients sample different waits, e.g. 2.3s, 5.1s and 7.8s. Randomness smooths expected retry arrivals but does not guarantee no collisions. When server sends Retry-After, honor it as a minimum, then optionally add jitter to prevent a synchronized wave at expiry. Check the overall deadline before sleeping.

```python
import random

def retry_delay(attempt, retry_after=None):
    cap = min(30, 2 ** attempt)
    return max(0, retry_after or 0) + random.uniform(0, cap)
```

This simple policy adds jitter after the server minimum; other policies may use max(server minimum, jitter) but can cluster clients at the minimum. [Retry lab](labs/python/retry_policy.py) simulates this without real network calls. Production HTTP clients must parse date/seconds, respect request deadline and cancellation, limit attempts, avoid unsafe retries, and coordinate retry layers.

## Retry amplification

Three layers independently make at most three *total* attempts per operation (1 original + 2 retries). Worst-case downstream attempts per original call = 3×3×3=27; five layers = 243. This is cumulative work, not necessarily simultaneous RPS.

```mermaid
flowchart TD
    A["1 original request"] --> G["Gateway: 3 attempts"]
    G --> S["Service: 3 × 3 = 9 attempts"]
    S --> D["Dependency client: 9 × 3 = 27 attempts"]
```

Coordinate retries at the most appropriate layer, propagate deadlines and use a retry budget. If original traffic 10k RPS and retry allowance=10% of original arrivals in a window, permit about 1k additional retry attempts per second on average under that window contract (burst details depend on budget algorithm).

## Status-based decisions

| Status/error | Guidance |
|---|---|
| 400 / 403 | Generally do not retry unchanged |
| 401 | Refresh credentials if permitted, then bounded retry |
| 404 | Generally not; eventual consistency workflows may differ |
| 429 | Honor quota hint, bounded safe retry |
| 500 / 502 / 503 / 504 / timeout | May be transient, but retry only if safe and within budget |

A timeout is ambiguous: the operation may already have succeeded. See [15](15-idempotency-and-resilience.md).

**SRE troubleshooting:** split original and retry requests, inspect status and route, look for policy rollouts, check whether clients honor Retry-After, mitigate via retry budget/circuit breaker and restore load gradually.

Next: [15 — Idempotency and resilience](15-idempotency-and-resilience.md).
