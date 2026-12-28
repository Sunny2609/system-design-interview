# Hands-on labs — Rate Limiter

All labs are educational. Do not run against production Redis or expose Redis to the internet. The deterministic Python models require Python 3.10+ and no external packages.

## Python (on your Mac or Linux)

From this chapter folder:
```bash
cd labs/python
python3 demo.py
python3 -m unittest -v
python3 capacity.py --users 1000000 --requests 100
python3 retry_policy.py
```

Read the [Python walkthrough](python/README.md) for line-by-line concepts. The demo contrasts fixed-window and sliding-log boundary traffic, token refill, both sliding-counter rounding policies and a paced leaky queue. The code is purposely a single policy instance; create independent instances by identity for local experimentation. The separate [HTTP gateway lab](http/README.md) demonstrates a local request/response service. These algorithm models themselves do not implement a persistent HTTP service, distributed synchronization, config reload or identity registry. Time inputs are deterministic; production must choose safe authoritative time, not accept arbitrary client timestamps. Locks protect only local model state.

Expected examples: fixed 10 vs sliding log 5 admissions across boundary; estimate 6.5, floor allow vs projected reject; memory 10 GB vs 0.200 GB. Tests cover timestamp boundary, same-time requests, rolling invariant, weighted token cost, window skip, local concurrent calls, backwards clock, queue pacing and retry hints.

## Redis (optional local lab)

Use Redis 7+ locally; here is an example of running a disposable Docker container bound only to loopback. Use an unused port if 16379 is taken. This is a local lab, not a secure deployment.

```bash
docker run --rm -d --name rate-limiter-lab -p 127.0.0.1:16379:6379 redis:7
# Requires local redis-cli (or use docker exec with scripts copied into container).
cd ..  # labs/ if currently in labs/python
redis-cli -p 16379 PING
redis-cli -p 16379 --eval redis/fixed_window.lua rl:study:fixed , 5 60000
redis-cli -p 16379 --eval redis/sliding_log.lua rl:study:log , 3 60000 req-001
redis-cli -p 16379 --eval redis/sliding_counter.lua rl:study:counter , 7 60000
redis-cli -p 16379 --eval redis/token_bucket.lua rl:study:token , 5 2 1
redis-cli -p 16379 MEMORY USAGE rl:study:log
redis-cli -p 16379 PTTL rl:study:log
docker stop rate-limiter-lab
```

Repeat fixed/sliding-counter calls using the same key. For sliding log, change the unique attempt ID on each new call. Scripts use Redis TIME in milliseconds; the fixed-window Lua example uses a single hash with window ID and aligned expiry rather than per-window string keys. It rejects backward movement across windows; the sliding log checks newest accepted time; the two-window and bucket models detect time regression relative to last update. These checks are not full distributed time consistency.

Scripts are single-key examples using atomic execution on one Redis primary. They assume stable valid policy, no unrelated writers, isolated state key and reasonably bounded parameters; they do not guarantee exactly-once updates on lost replies or failovers. Redis accepts integer array returns; fractional token/estimate values are returned as formatted strings for readability. For production add argument/state validation, observability, bounded script runtime, policy migration, stronger correctness tests and deployment-specific protection.

No Redis server or Docker runtime was available in the artifact creation environment; Redis integration scripts are supplied for local practice and are not runtime-certified there. The Python suite is executed separately. Test server behavior and load locally before trusting a script.
