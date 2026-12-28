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


---

# Deep dive — a complete, consistent capacity planning exercise

## 1. Start from traffic, not DAU

Assume a service has 8.64 million requests per day. Average RPS=8,640,000/86,400=100. If the peak is 15× average, peak becomes 1,500 RPS. Do not mistake this for a large regional high-load platform merely because a daily number looks big. Real peak-to-average ratio depends on geography, time of day, release, scheduled jobs and retries. Use observed histograms when available.

For the reference interview scenario, assume 1.08 billion original requests per day. Average=12,500 original RPS. A peak of 4× average equals 50,000 original RPS. Separately, assume during the busy interval additional retries average 10% of original arrivals (5,000/s). Total offered RPS becomes 55,000. If the 50k number is already defined as total offered traffic, do not add retries a second time. In the main reference architecture, 50k is **offered** traffic, including any retries. This separate derivation shows why the definition matters.

Now assume 60% of attempts evaluate two stateful quota checks, 40% evaluate one check, and every check occurs even if an earlier one would deny. Mean checks per request = 0.6×2+0.4×1=1.6. At 50k offered RPS, state check demand=80k/s. With ordered short-circuit evaluation it could be lower: a request denied at first policy need not check the second, provided the accounting contract is consistent. This means 80k is a planning envelope and the actual mix must be measured.

## 2. Backend admission and rejection ratio

Backend test under realistic request mix finds a sustainable 20,000 admitted RPS while meeting latency and error goals. Choose an illustrative protective cap of 15,000 RPS, leaving 5,000 or 25% of measured capacity as headroom. Under offered 50k, if the cap is binding and requests are equal units, expected rejection ≈35k/s (70%). The limiter must handle all 50k attempts; backend completion rate may still be below 15k if dependencies slow or calls fail.

If each backend pod has a tested sustainable 2,000 RPS under the target request mix, ten pods nominally support 20k RPS. If one zone containing four pods disappears, surviving tested capacity is 12k. A fixed 15k guard now exceeds known capacity. A rate limit must adapt via explicit protective policy or controlled degraded admission. To sustain a 15k target with 25% headroom under zone loss, surviving capacity should be around 20k. For example, 15 replicas evenly across three zones, 5 per zone, surviving 10 × 2k = 20k. This is an idealized N−1-zone calculation, assuming other infrastructure, pools, node placement, and downstream limits also hold. Use a failure load test to validate.

## 3. Regional limiter replica sizing

Suppose a representative benchmark shows one limiter replica at a particular CPU/memory size handles 4,000 decisions/s while satisfying its own p99 budget at near maximum safe sustained load. For planning target 70% of that benchmarked rate, usable per-replica throughput is 2,800 decisions/s. To handle 50,000 external decision RPCs every second (one RPC per offered request, possibly multiple checks) need ceil(50,000/2,800)=18 healthy replicas, assuming benchmark includes the actual rule mix. If benchmark measured one simple state check per RPC, do not treat it as equivalent to a two-policy RPC.

Spread across three zones with equal placement. If loss of one zone must leave at least 18, then 27 replicas (nine per zone) yields 18 surviving. This arithmetic only works with even distribution and independent zone capacity. During routine pod rolling updates, count unavailable replicas separately. Validate autoscaling duration, quotas on cloud instances and network bandwidth. CPU utilization thresholds alone do not guarantee deadline performance; queueing, network and state-store pools can saturate below CPU targets.

## 4. Shared state shard throughput

Suppose realistic load tests of the chosen Redis scripts, connections, key sizes and occupancy show a primary shard sustains 20k decisions/s within target state-service latency. Using 70% of this figure gives 14k/s target. With 80k state checks/s, ideal balanced required primaries = ceil(80k/14k)=6. If traffic is skewed so the busiest shard receives 25% of total, it handles 20k/s rather than the ideal 13.3k/s, exhausting target headroom. Adding shards may redistribute subject keys, but a single hot key remains on one shard. Repartition or isolate workloads, use local guards where semantics permit, and benchmark representative skew. Each shard can have replicas for failover. Do not count those replicas as extra authoritative write throughput.

This is throughput sizing only. Memory may require more shards. Calculate both independently and select the larger requirement, then evaluate failure and skew. In the interview, a made-up number such as “Redis supports 100,000 QPS” is much weaker than an explicit benchmark assumption and a plan to validate it.

## 5. State memory for the reference traffic

For an internally consistent rolling-minute estimate, assume admitted traffic averages 12,000/s across the busiest minute (below the 15k target). Total accepted calls within a rolling minute ≈720,000. Assume 100,000 active scope descriptors during that interval, for a mean 7.2 accepted events/scope under a single unit-count log policy. If each request consumes two independent log policies, count both records; do not silently double the occupancy.

Suppose measured incremental event cost ≈100 bytes and effective per-scope set/key cost ≈150 bytes, illustrative only.
- Event records = 720,000×100 = 72,000,000 bytes (72 MB decimal).
- Scope overhead = 100,000×150 = 15 MB.
- Combined state estimate = 87 MB before separate process-level overhead.
- If two unrelated log checks are counted for every admission, the occupancy and possibly scope count rise. Estimate separately for each policy.

A two-counter hash representation might have a measured effective key+fields cost of 240 bytes per scope. Suppose retention and historical windows yield 120,000 stored scopes (current and recently inactive). State estimate ≈120,000×240=28.8MB. This is a different model from 2×100 B and may have different retention. It also does not store every event, so as the per-user count rises the number of records remains essentially constant for the chosen fixed field layout.

Earlier we calculated the worst-case 1M fully used scopes ×100 events ×100 bytes =10GB. That is a **separate** capacity envelope. If all those events are within a minute, mean admitted traffic is approximately 1.67M/s. The 50k reference scenario cannot simultaneously have that admitted volume unless state represents other policies, different retention or a separate old workload. Stating this prevents a confusing and internally contradictory interview estimate.

## 6. Capacity headroom, replicas and units

Assume a measured effective total primary-state requirement 1.4GB, and another 0.2GB estimated process/buffer/fragmentation headroom that is not already included in the measured figure. Combined used estimate 1.6GB. If we require 25% of provisioned memory to remain free, provisioned≥1.6/0.75≈2.133GB. Adding 25% to 1.6 gives 2GB, which leaves only 20% free (0.4/2), not 25%. Be explicit whether you mean markup on used memory or free-capacity target.

If each of six balanced primaries has its own replica, the replicated state is another copy of primary state. Actual memory per node includes its own process, buffers, and persistence overhead. Shard distribution may be uneven. Do not provision each node at total/6 without a per-shard maximum and zone failure plan. Also distinguish decimal GB (1e9 bytes) from GiB (2^30 bytes).

Memory measurement exercise:
```text
1,000,000 subjects × 2 counter records × 100 bytes
= 200,000,000 bytes
÷ 1,000 = 200,000 kB
÷ 1,000 = 200 MB
÷ 1,000 = 0.2 GB
binary GiB ≈ 0.186 GiB
```
The calculation is meaningful only if 100 bytes is an effective, measured or explicitly assumed record size. State-store overhead, key lengths, data encoding, idle TTL, replicas and actual occupancy alter the value.

## 7. Connections and network

Assume 50k decision RPCs/s with a 250-byte request and 150-byte response payload. Application payload traffic ≈50,000×400=20 MB/s (160 Mbps) before transport headers, TLS, framing, retransmissions, logs and state-store traffic. With 80k state checks/s and assumed 300 bytes roundtrip each, another 24 MB/s of payload across Redis network paths. Actual script arguments and responses may be larger. These estimates guide NIC and topology validation rather than precise bills.

Connection pool sizing follows concurrency, not requests/s alone. At 80k checks/s and a 2ms mean duration, expected active checks≈160 across the fleet in stable conditions. If 27 limiter replicas each pre-open 200 connections, 5,400 connections can be established despite much lower average concurrency. Connection count consumes client buffers/server memory and can trigger connection limits during rolling updates. Use bounded pools, reuse connections, stagger startup and observe pool wait. Benchmark pipeline choices where semantics allow; do not pipeline dependent commands to simulate atomicity.

## 8. Test plan to validate the estimates

- Establish a baseline with realistic identities, rule mix, window occupancy and TLS configuration.
- Increase offered traffic in steps; report successful decision rate, correct quota denials, dependency errors, p50/p95/p99, resource saturation and queue/pool wait.
- Drive an abrupt burst with clients concentrated near window boundaries.
- Test skew: one tenant generates a substantial percentage of requests and map key traffic by shard.
- Test denied-request load: a full quota may still require an authoritative read/check.
- Lose a replica, simulate state-store timeouts and test configured fallback budgets.
- Measure expiry/pruning behavior when many scopes become active or inactive together.
- Roll policy changes while traffic is steady and check version convergence, false rejections and state continuity.

Record the measured sustainable rate satisfying the SLO, not simply the maximum completed requests under arbitrarily high latency. Repeat in a representative environment before selecting hardware. This is a capacity model, not a hardware recommendation.

**Interview answer:** “I size the decision layer from offered traffic, number of policy operations per call, active state occupancy and representative measured per-instance throughput. I size backend admission separately and include zone-failure headroom. I use explicit assumptions for bytes per state record and validate them with Redis measurements. The busiest shard and slowest dependency may determine effective capacity even when average CPU is healthy.”

Next: [12 — Rules and GitOps](12-rules-and-gitops.md).
