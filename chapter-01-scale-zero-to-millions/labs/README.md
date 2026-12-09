# Hands-on Lab — See Chapter 1 Concepts Actually Work

A tiny stack you can run on your laptop in a few minutes:

```mermaid
flowchart LR
    C["curl (you)"] --> LB["nginx :8080<br/>load balancer"]
    LB --> A1["app1"]
    LB --> A2["app2"]
    A1 --> R["Redis<br/>sessions + queue"]
    A2 --> R
    R --> W["worker<br/>(photo jobs)"]
```

| File | Role |
|------|------|
| `docker-compose.yml` | Redis, two app servers, a worker, nginx |
| `nginx/nginx.conf` | Round-robin load balancer with passive failover |
| `app/app.py` | Flask app: `/`, `/login`, `/me`, `/photos` |
| `app/worker.py` | Queue consumer that "processes" photos |
| `sharding_demo.py` | `mod N` vs consistent hashing, no dependencies |

**Prerequisites:** Docker with Compose v2, `curl`, Python 3.

## Start

```bash
cd labs
docker compose up -d --build
```

---

## Experiment 1 — Load balancing ([04](../04-load-balancer.md))

```bash
for i in 1 2 3 4; do curl -s localhost:8080/; echo; done
```

Expected: responses alternate between `app1` and `app2` (round robin).

## Experiment 2 — Stateless sessions ([08](../08-stateless-web-tier.md))

```bash
curl -s -c cookies.txt -X POST "localhost:8080/login?user=ramesh"; echo
for i in 1 2 3; do curl -s -b cookies.txt localhost:8080/me; echo; done
```

Expected: `/me` works on **both** servers, because the session lives in Redis:
```
{"cart":["phone"],"served_by":"app2","user":"ramesh"}
{"cart":["phone"],"served_by":"app1","user":"ramesh"}
```

## Experiment 3 — The stateful problem

Restart the apps with sessions kept in server memory:

```bash
SESSION_MODE=memory docker compose up -d --build app1 app2
curl -s -c cookies2.txt -X POST "localhost:8080/login?user=ramesh"; echo
for i in 1 2 3 4; do curl -s -b cookies2.txt localhost:8080/me; echo; done
```

Expected: every other request fails — the server that didn't handle the login doesn't know the session:
```
{"cart":["phone"],"served_by":"app2","user":"ramesh"}
{"error":"not logged in (session not found on this server)","served_by":"app1"}
```

This is exactly why autoscaling and rolling deploys need a stateless web tier. Switch back:
```bash
docker compose up -d --build app1 app2
```

## Experiment 4 — Failover ([04](../04-load-balancer.md), [05](../05-database-replication.md))

```bash
curl -s -c cookies.txt -X POST "localhost:8080/login?user=ramesh"; echo
docker compose stop app1
for i in 1 2 3; do curl -s -b cookies.txt localhost:8080/me; echo; done
docker compose start app1
```

Expected: every request is served by `app2`, and Ramesh is **still logged in**. That's redundancy + failover in the web tier, plus a stateless session.

## Experiment 5 — Message queue and decoupling ([10](../10-message-queue.md))

```bash
JOB=$(curl -s -X POST "localhost:8080/photos?name=beach.jpg" | python3 -c "import sys,json;print(json.load(sys.stdin)['job_id'])")
curl -s localhost:8080/photos/$JOB; echo     # queued / processing (returned instantly)
sleep 4
curl -s localhost:8080/photos/$JOB; echo     # done
docker compose logs worker
```

Now see decoupling in action:
```bash
docker compose stop worker                           # consumer down
for i in 1 2 3; do curl -s -X POST "localhost:8080/photos?name=p$i.jpg"; echo; done   # producer still accepts jobs
docker compose exec redis redis-cli LLEN photo_jobs  # jobs waiting safely in the queue
docker compose up -d --scale worker=3                # scale only the workers
docker compose logs -f worker                        # backlog drains
```

## Experiment 6 — Sharding and resharding ([12](../12-database-sharding.md))

```bash
python3 sharding_demo.py
```

Actual output:
```
Example: user 13 -> shard 1 with mod 4

Adding a shard (4 -> 5) for 100,000 keys:
  mod N             : 80% of keys must move
  consistent hashing: 20% of keys must move (ideal = 1/5 = 20%)
```

## Clean up

```bash
docker compose down
```

## Ideas to extend the lab

- Add a `/healthz`-based **active** health check (nginx Plus, HAProxy or Envoy) and compare detection time with passive failover.
- Put a Redis **cache-aside** layer in front of a Postgres container and measure hit ratio.
- Deploy the same stack to **kind / minikube** with a Deployment + HPA for the app and **KEDA** scaling the worker on queue length.
