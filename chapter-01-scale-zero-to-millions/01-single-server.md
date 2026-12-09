# 01 — Single Server Setup

## The idea

Start with the simplest thing that works: **one server** runs the web app, the database, and the cache. Interviews reward starting simple and evolving the design, not jumping to a complex end state.

## Request flow

```mermaid
sequenceDiagram
    participant U as User (browser / mobile app)
    participant D as DNS (Route 53 / Cloudflare)
    participant S as Web server (app + DB + cache)
    U->>D: 1. What is the IP of api.mysite.com?
    D-->>U: 2. 15.125.23.214 (cached for TTL)
    U->>S: 3. TCP + TLS handshake, then HTTP request
    S-->>U: 4. HTML (browser) or JSON (mobile app)
```

1. The user opens `api.mysite.com`. The browser asks **DNS** for the IP. DNS is usually a managed, paid service (Route 53, Cloudflare, Cloud DNS), not something you run on your own server.
2. DNS returns the IP. The answer is cached for its **TTL** (browser, OS and resolver all cache it).
3. The browser opens a **TCP** connection and a **TLS** handshake (1–2 round trips), then sends the **HTTP** request.
4. The server returns **HTML** to a browser or **JSON** to a mobile app (data only; the app builds its own screen).

**Short form:** name → DNS → IP → HTTP request → response.

### Under the hood: DNS resolution order

```mermaid
flowchart LR
    B["Browser cache"] --> O["OS cache<br/>(/etc/hosts, resolver)"]
    O --> R["Recursive resolver<br/>(ISP / 8.8.8.8)"]
    R --> RT["Root servers"]
    RT --> T[".com TLD servers"]
    T --> A["Authoritative DNS<br/>(Route 53 / Cloudflare)"]
```

> **DNS is a service. An IP is an address.** DNS is the contact list; the IP is the phone number. DNS never contacts your web server — the server is only involved from step 3.

## Two traffic sources

| Source | What it sends / receives |
|--------|--------------------------|
| Web app | Server-side code (Java, Python, Go) + HTML/JS rendered in the browser |
| Mobile app | Calls the API over HTTP and receives **JSON** (e.g., `GET /users/12` returns user 12) |

Separating `www.mysite.com` and `api.mysite.com` lets you later route, cache, rate-limit, scale and monitor them independently.

## Weaknesses of this design (say these out loud)

| Problem | Impact |
|---------|--------|
| Single point of failure | Server dies → whole site down |
| Disk failure | Data is lost too (DB is on the same box) |
| Deploys / patching | Cannot happen without downtime |
| Traffic spike | App, DB and cache fight for the same CPU and RAM |

**Next fix:** move the database to its own server → [02](02-separate-database.md).

## DevOps / SRE lens

- In Kubernetes you run DNS yourself every day: **CoreDNS** resolves `my-svc.default.svc.cluster.local`. "Pod can't reach service" incidents are often DNS.
- Debug "site is slow / down" **step by step**:

| Step | Symptom | Check with |
|------|---------|------------|
| DNS | "Can't resolve", wrong IP | `dig`, `nslookup`, expired domain |
| Connect | Timeout, connection refused | Security groups, firewall, server down |
| TLS | Certificate errors | Expired or wrong certificate |
| Server | 5xx, slow responses | App logs, metrics, DB |

```bash
# Where does the time go?
curl -o /dev/null -s -w "dns:%{time_namelookup} connect:%{time_connect} tls:%{time_appconnect} ttfb:%{time_starttransfer} total:%{time_total}\n" https://example.com

# Watch DNS resolve from the root down
dig +trace example.com
```

## AI-infra angle

AI products often start the same way: one GPU VM running a model server (e.g., vLLM) and the app. The scaling path that follows is identical, but every step costs more because GPUs are scarce and slow to provision.

## Interview questions

1. **What happens when you type a URL in the browser?** DNS (cache → resolver → root → TLD → authoritative), TCP, TLS, HTTP, server processing, response, rendering. Mention what can fail at each step.
2. **How does DNS TTL affect failover?** A long TTL keeps clients going to a dead IP until it expires. Use 30–60 s for records you may fail over.
3. **When is a single server acceptable?** MVPs, internal tools, low traffic where downtime is tolerable. Avoiding over-engineering is a senior skill.

## 30-second interview answer

> "The browser asks DNS for the IP, which is cached for its TTL. It opens a TCP and TLS connection to that IP and sends an HTTP request. The server returns HTML to the browser or JSON to the mobile app. The problem with this design is that the single server is a single point of failure: if it dies the site is down, a disk failure loses data, and deploys cause downtime. My first fix is to move the database to its own server so the web and data tiers can scale independently."

⬅️ [00](00-interview-framework.md) · ➡️ [02 — Separate the database](02-separate-database.md)
