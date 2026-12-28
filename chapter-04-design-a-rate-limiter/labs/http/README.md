# Practical lab — HTTP gateway, throttling and failure decisions

The other Python lab demonstrates algorithm internals; this lab shows how an algorithm becomes an externally observable API admission contract. It runs on your Mac with Python 3.10+ and no package installation.

## 1. Start the gateway

From the chapter directory:
```bash
cd labs/http
python3 gateway.py
```
Leave the first Terminal window open and run these in a second window.

```bash
curl -i -H 'X-Demo-Tenant: alice' http://127.0.0.1:8080/api/demo
for i in {1..6}; do
  curl -s -i -H 'X-Demo-Tenant: alice' http://127.0.0.1:8080/api/demo
done
curl -s -i -H 'X-Demo-Tenant: bob' http://127.0.0.1:8080/api/demo
curl -s http://127.0.0.1:8080/metrics
```

The limit is five admissions per tenant per aligned ten-second window. In a fresh window with no previous requests, five rapid requests return 200 and the sixth returns 429 with a positive integer Retry-After. If the loop crosses a window boundary you can see another admission; that characteristic is intentional. The earlier standalone curl also consumes a permit. Bob has his own quota. The metrics endpoint does not consume a permit. It returns JSON counters, not Prometheus exposition.

## 2. Walk the code, not just the result

```mermaid
sequenceDiagram
    participant C as Client
    participant H as Local HTTP handler
    participant G as Gateway decision
    participant S as In-memory counters
    participant B as Simulated upstream
    C->>H: GET /api/demo + demo tenant
    H->>G: decide(tenant)
    G->>G: validate + acquire lock
    alt Quota dependency unavailable
        G-->>H: 503
    else Decision state available
        G->>S: read aligned window + count
        alt Quota exhausted
            G-->>H: 429 + Retry-After
        else Capacity available
            G->>S: update counter
            G->>B: count simulated invocation
            G-->>H: 200 + remaining
        end
    end
    H-->>C: JSON response
```

- **Handler:** parses an intentionally fake identity header and recognizes only one demo route. A real gateway would verify an identity token, derive tenant and user claims from trusted credentials, canonicalize routes, then look up policy.
- **Gateway constructor:** defines the fixed policy, bounded set of two identities, clock, lock, state and counters. Notice the injectable clock; it makes edge cases testable without sleeping.
- **Decision lock:** the clock sample, window lookup, check and update are one critical section. Without it, concurrent requests could observe the same count and both consume the final permit.
- **Window ID:** floor(monotonic seconds / 10). If the ID changes, reset the count. Monotonic time is suitable for a local process, not a shared cross-host timestamp. Counter state is lost at process restart.
- **Denial:** if count is already five, do not increment admitted count or invoke the simulated upstream. Retry-After rounds up until the next boundary. It is a hint, not a reservation of future capacity.
- **Admission:** increment the window count and simulated upstream invocation counter. Here that counter represents a successful synthetic backend operation. Real backends run outside the admission-state lock, can fail independently and have their own timeouts, concurrency controls and metrics.
- **Dependency error:** explicitly distinguish inability to decide (503) from a definitive exhausted quota (429). This lab uses fail-closed behavior for both tenants; a production fallback would be a deliberate route-specific policy.
- **Metrics:** attempted counts eligible API attempts. Invalid identity and unknown routes follow separate paths. When all decisions are definitive, attempted = allowed + quota_denied; with simulated failures add dependency_error. An identical allowed and upstream_calls count is a property of this synchronous simulation, not a universal real-system invariant.

## 3. Simulate a dependency outage

Stop the first process with Control-C, then restart:

```bash
python3 gateway.py --unavailable
```

Call the same endpoint. Expect 503 and no upstream invocation. This deliberately simulates a missing quota service without setting up Redis. Restart normally to recover. In a live incident, you would correlate timeout/connection errors, latency, fallback counters and upstream saturation; this lab uses an explicit switch rather than injecting actual network faults.

## 4. Run deterministic HTTP tests

```bash
python3 -m unittest -v
```

Eight integration tests send real HTTP requests to a loopback ephemeral port. They cover exact enforcement and backend protection, aligned reset, tenant separation, simulated dependency failure/recovery, concurrent admission, invalid identity, clock regression and unknown route. The concurrency test issues thirty requests in one virtual window and requires exactly five successes. No wall-clock window sleeps are necessary.

## 5. Turn this into a senior interview discussion

If three gateway replicas independently run this in-memory implementation, each admits five, so the aggregate limit can be fifteen. No amount of per-process locking fixes that. To implement shared enforcement, move the check/update to an atomic shared-state operation (see the Redis examples) and decide how to handle timeouts, failover uncertainty and regional availability. Keep the gateway responsible for forwarding or returning the decision. Add policy versioning, bounded keys, authenticated identity, connection pooling, request deadlines, observability, and integration testing against your chosen datastore before deploying.

Exercises:
1. Replace fixed-window with token bucket and derive a correct delay hint for insufficient tokens.
2. Add a trusted route-specific cost and a second independent quota. Explain whether partial token consumption is acceptable when the second quota denies.
3. Run two local instances on different ports and show why local counters multiply the aggregate limit.
4. Change the dependency failure policy. Document exactly what guarantees you would weaken and for which route.
5. Design metrics and a load test to distinguish correct 429s from the wrong identity mapping or Redis timeout.

**Safety and limitations:** loopback only, no authentication (the demo header is trivially spoofable), no real upstream, no distributed coordination, no persistence, no production-grade HTTP server, no external Redis integration. Use this to learn the interface and race; do not deploy as a production gateway.
