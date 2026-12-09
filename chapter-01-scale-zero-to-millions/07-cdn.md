# 07 — CDN (Content Delivery Network)

## The idea

A CDN is a network of servers spread across many cities (**edge servers**) that cache **static content** — images, videos, CSS, JavaScript — close to users.

> **E-commerce analogy:** if one warehouse in Bangalore shipped every order, Delhi customers would wait days. So local warehouses in every city stock popular items for next-day delivery.
> Main warehouse = **origin** (web server / S3). City warehouses = **CDN edges**. Popular items = **static files**.

| Cache | Sits near | Stores |
|-------|-----------|--------|
| Redis ([06](06-cache.md)) | The app | **Data** (profiles, products) |
| CDN | The user | **Files** (images, JS, CSS, video) |

**Static vs dynamic:** static content is the same for everyone (the logo) and is easy to cache. Dynamic content differs per user ("Hello Ramesh, your cart"). Caching it wrongly can show one user's data to another — a security incident.

## Why distance matters

- Server in the US, users in India: ~200–250 ms per round trip. A page with 50 assets pays that repeatedly.
- A Mumbai edge serves the same files in a few milliseconds.

## Miss then hit: a timeline

Setup: `logo.png` lives in S3 in the US (origin). CloudFront has an edge in Delhi. TTL = 24 hours.

```mermaid
sequenceDiagram
    participant R as Ramesh (Delhi, 10:00)
    participant S as Suresh (Delhi, 10:05)
    participant E as CDN edge (Delhi)
    participant O as Origin (S3, USA)
    R->>E: 1. GET logo.png
    E->>O: 2. Not cached here, fetch from origin
    O-->>E: 3. logo.png + Cache-Control (24h)
    E-->>R: 4. Store a copy, return it (MISS, ~250 ms)
    S->>E: 5. GET logo.png
    E-->>S: 6. Served from edge copy (HIT, ~10–20 ms)
```

Key insights:
1. **Each edge caches separately.** The first Chennai user is a miss at the Chennai edge even if Delhi already has a copy.
2. **After TTL expires**, the next request is a miss again and the edge refetches.
3. **Origin load collapses:** 100,000 Delhi users in a day → **1** request to the origin, 99,999 served by the edge.

## Considerations

1. **Cost:** you pay for data transfer in and out of the CDN. Rarely used files gain little — don't put them there.
2. **TTL:** too long → stale; too short → frequent origin fetches.
3. **Fallback:** if the CDN is down, clients should be able to fetch from the origin (or use a second CDN).
4. **Invalidation before TTL expires:** use the vendor's invalidation API, or **version the object** (`image.png?v=2`).

## Real-world frontend pipeline

```mermaid
flowchart LR
    B["CI builds app<br/>main.a1b2c3.js"] --> S3["Upload to S3<br/>(origin, private)"]
    S3 --> CF["CloudFront<br/>(edges worldwide)"]
    CF --> U["Users"]
```

Production best practice (versioning done right):
- Build tools put a **content hash in file names**: `main.a1b2c3.js` → code changes → `main.x9y8z7.js`. No invalidation needed.
- Hashed assets: `Cache-Control: max-age=31536000, immutable` (1 year).
- `index.html`: **short TTL or no-cache**, because it points to the current asset names.

```bash
# Emergency invalidation
aws cloudfront create-invalidation --distribution-id ABC123 --paths "/index.html"

# See CDN behavior
curl -sI https://www.amazon.in | grep -i -E "x-cache|age|cache-control"
# x-cache: Miss from cloudfront  -> the "Ramesh" case
# x-cache: Hit from cloudfront   -> the "Suresh" case
# age: 120                       -> seconds this copy has been at the edge
```

**Real incident pattern:** after a deploy, some users see a blank page. The CDN still served an old `index.html` that referenced JS files the deploy deleted. Fix: never long-cache `index.html`; keep old assets for a few days.

## SRE lens

| Metric | Why |
|--------|-----|
| Cache hit ratio | Lower → more origin load and cost |
| Origin request rate | Sudden spike → someone invalidated `/*` |
| Edge 4xx/5xx | 403 = permissions; 502/504 = origin unreachable |
| Latency by region | Regional problems |

Security at the edge: **WAF** and **DDoS protection** stop attacks before they reach your servers. Keep S3 **private** and allow only CloudFront (Origin Access Control). Use **signed URLs** for private content.

## Design so far

```mermaid
flowchart TD
    U["Users"] --> DNS["DNS"]
    U --> CDN["CDN<br/>(static files)"]
    U --> LB["Load balancer"]
    LB --> S1["Server 1"]
    LB --> S2["Server 2"]
    S1 --> C["Cache"]
    S1 --> P[("Primary")]
    S1 --> R[("Replica")]
    P -. "replicate" .-> R
```

## AI-infra angle

Generated images (e.g., text-to-image products) are written once to object storage and served via CDN. Streaming LLM responses are unique per user and are **not** CDN-cacheable.

## Interview questions

1. **Users see the old site after a deploy.** Stale CDN copies. Immediate: invalidate. Permanent: hashed asset names + no-cache `index.html`.
2. **The CDN provider is down.** Multi-CDN with DNS health-check failover, or fall back to origin — only if the origin can absorb the traffic.
3. **Someone ran a `/*` invalidation and the origin fell over.** Every edge missed at once — a CDN-level stampede. Invalidate narrowly; use **origin shield** (a mid-tier cache).
4. **Secure S3 behind CloudFront?** Private bucket + Origin Access Control, HTTPS only, WAF, signed URLs for private content.

## 30-second interview answer

> "Static assets go to a CDN. The first user near an edge causes a miss, the edge fetches from the origin and caches it for the TTL, and everyone after that gets it from the nearby edge in milliseconds. That cuts latency and origin load massively. I use hashed file names with long TTLs and a short TTL on index.html, keep the S3 origin private behind the CDN with a WAF in front, and monitor hit ratio and origin load."

⬅️ [06](06-cache.md) · ➡️ [08 — Stateless web tier](08-stateless-web-tier.md)
