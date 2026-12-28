# 11 — Capacity Planning and Redis Memory Estimation

## RPS: derive instead of guessing

Assume 10M daily active users, 200 API calls per user per day.
- 10M × 200 = 2 billion requests/day.
- Average ≈ 2,000,000,000 / 86,400 = 23,148 RPS.
- If illustrative peak multiplier is 3×, peak ≈ 69,444 RPS.
- With two policy checks per request, potentially 138,888 decisions/sec, although a combined same-slot script can reduce network round trips.
- Count denied traffic too: a state check occurs before the system knows whether to reject.

These are planning assumptions, not measured demand. A 1M-RPS design follows the same method: distribute by key, bound local rejection paths, benchmark per-shard throughput and test skewed traffic. Do not promise that a single Redis instance will handle it.

## Memory calculation — the 10 GB vs 0.20 GB example

Assume 1,000,000 concurrently relevant users for one policy, each with 100 stored accepted events in a rolling window; one log entry assumed 100 bytes; one counter key assumed 100 bytes. These are hypothetical effective costs, not Redis measurements.

### Sliding window log

One user:
    100 requests × 100 bytes = 10,000 bytes = 10 KB

One million users:
    1,000,000 × 100 entries × 100 bytes
    = 10,000,000,000 bytes = 10,000 MB = 10 GB

### Sliding window counter

One user:
    2 counter records × 100 bytes = 200 bytes = 0.2 KB

One million users:
    1,000,000 × 2 = 2,000,000 counters
    2,000,000 × 100 = 200,000,000 bytes
    = 200,000 KB = 200 MB = 0.20 GB

```mermaid
flowchart TD
    U["1M active scopes"] --> L["Log: 100 entries per scope"]
    U --> C["Counter: 2 records per scope"]
    L --> LM["100M entries × 100 B = 10 GB"]
    C --> CM["2M records × 100 B = 0.20 GB"]
```

The ratio is 50×, or 98% lower illustrative storage. Decimal KB/MB/GB divide by 1,000 each step; 0.20 GB is approximately 0.186 GiB (binary units). The actual Lua hash example stores window ID plus two fields, not two independent string keys. Its byte footprint will differ. A high counter value is not the same as many stored log entries.

| Relevant users | Log (100 events at 100 B) | Counter (2 × 100 B) |
|---:|---:|---:|
| 1 | 10 KB | 200 B |
| 1,000 | 10 MB | 200 KB |
| 100,000 | 1 GB | 20 MB |
| 1,000,000 | 10 GB | 200 MB |
| 10,000,000 | 100 GB | 2 GB |

If quotas rise from 100 to 1,000 events/user, log size rises to 100 GB for one million fully used quotas, while the modeled counter size remains near 200 MB. Not all active users fill their quota. Occupancy and peak RPS must be consistent for any *single* traffic model: one million users each holding 100 accepted events within 60s implies 1.67M average admitted RPS in that interval. The example is a separate worst-case memory envelope, not the main 50k-RPS workload.

## Include overhead carefully

Suppose 200 MB is only an initial effective state estimate; assume 30% additional overhead not already counted, and require 30% capacity free:
    used = 200 × 1.3 = 260 MB
    provisioned = 260 / 0.7 = 371.43 MB

Replica memory is separate. One primary and one replica provisioning 371.43 MB each would total ~742.86 MB in this illustrative exercise, before other process/system overhead. This is not a recommended instance size. Measure key names, TTL metadata, encoding, allocator fragmentation, client buffers, replication buffers and snapshot overhead.

## Throughput and availability sizing

If load tests show a shard can safely sustain 20k decisions/s at target p99, and target peak is 100k, ideal balanced baseline is 5 primaries. Additional capacity for failure, uneven load, repl traffic and operational headroom is required. At 70% target utilization, 100k/(20k×0.7) ≈ 7.15 → at least 8 under ideal distribution; then validate failure domains and replicas. One hot global key can defeat this calculation.

For backends: 20k RPS measured sustainable capacity, choose illustrative guard 15k RPS with 25% headroom, subject to request cost, concurrency and SLO. Total per-user limits can greatly exceed this. HPA reacts after demand, not before.

## Interview calculation prompts

- 2M active identities, 200 stored events each, 120 B/event → 48 GB for logs.
- 2M identities, 2 records at 120 B each → 480 MB for counters.
- 50k RPS × 3 ms mean decision time → about 150 concurrent decisions by Little's Law under steady state.
- 10 gateway replicas with 500 Redis connections each → 5,000 potential connections. Cap pools and test connection storms.

Use [capacity calculator](labs/python/capacity.py) to experiment.

Next: [12 — Rules and GitOps](12-rules-and-gitops.md).
