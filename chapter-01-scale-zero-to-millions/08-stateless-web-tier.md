# 08 — Stateless Web Tier

## What is "state"?

When you log in and add a phone to your cart, the server must remember **who you are** and **what's in your cart** across requests. That remembered data is **state** (session data).

1. On login the server creates a session ID, e.g., `abc123`.
2. It records `abc123 → Ramesh, cart: phone`.
3. The browser receives a cookie `session_id=abc123` and sends it with every request.

**The whole question is: where is that record stored?**

> **Hospital analogy:** in Hospital A your file sits in Dr. Sharma's drawer — only Dr. Sharma can see you; if he's on leave, nobody can. In Hospital B your file is in the central system — any free doctor can treat you.
> Doctors = web servers · File = session · Central system = shared store (Redis / DB).

## Stateful: the problem

```mermaid
sequenceDiagram
    participant R as Ramesh
    participant LB as Load balancer
    participant S1 as Server 1 (has session in memory)
    participant S2 as Server 2 (no session)
    R->>LB: 10:00 login
    LB->>S1: route
    S1-->>R: session abc123 stored in S1 memory
    R->>LB: 10:02 checkout
    LB->>S2: route (spreading load)
    S2-->>R: "Who is abc123?" -> logged out, cart empty
```

**Workaround: sticky sessions** — the LB always sends Ramesh to Server 1. Problems:
- Server 1 dies → all its users lose their sessions.
- Load becomes uneven (some servers collect more "stuck" users).
- Adding servers doesn't help existing users; removing servers logs users out. Autoscaling and deploys become painful.

## Stateless: the fix

Move state **out of the web tier** into a shared store. Any server can serve any request.

```mermaid
flowchart TD
    U["Users"] --> LB["Load balancer"]
    LB --> S1["Server 1"]
    LB --> S2["Server 2"]
    LB --> S3["Server N"]
    S1 --> SS["Shared session store<br/>(Redis / DynamoDB / NoSQL)"]
    S2 --> SS
    S3 --> SS
    S1 --> OBJ["Object storage (S3)<br/>uploaded files"]
```

```mermaid
sequenceDiagram
    participant R as Ramesh
    participant S1 as Server 1
    participant S2 as Server 2
    participant RD as Redis
    R->>S1: 10:00 login
    S1->>RD: SET session abc123 = Ramesh, cart: phone
    R->>S2: 10:02 checkout
    S2->>RD: GET session abc123
    RD-->>S2: Ramesh, cart: phone
    S2-->>R: checkout works
    Note over S1: 10:05 Server 1 crashes
    R->>S2: 10:06 next request
    S2->>RD: GET session abc123
    S2-->>R: still logged in
```

The session never "gets lost and recovered" — it was **never on the web server** in the first place.

> **Hidden state in the book's figure:** a **profile image** on a server's local disk is state too. Files go to **object storage (S3)**, sessions to **Redis/NoSQL**. Rule: *never keep anything on a web server that would be lost if the server died.*

## Why stateless is required for autoscaling

| Autoscaling action | Stateful web tier | Stateless web tier |
|--------------------|-------------------|--------------------|
| **Scale-in** (remove servers) | Users on removed servers are logged out | Nothing lost |
| **Scale-out** (add servers) | New servers can't serve existing users; sticky sessions keep load off them | New servers serve anyone immediately |

## DevOps / SRE lens

Kubernetes pods are **ephemeral by design** — rolling deploys, HPA scale-in, spot interruptions and node failures all replace pods. If sessions live in pod memory, **users log out on every release** (a very common real incident).

| Thing | Where it belongs |
|-------|------------------|
| App code | Deployment (stateless pods) |
| Sessions | Redis / ElastiCache / DynamoDB |
| Uploaded files | S3 / GCS |
| Databases, Kafka, ZooKeeper | Managed service or StatefulSet |

**Session store is now critical:** if Redis fails, everyone logs out. Make it HA (Sentinel/Cluster, Multi-AZ), monitor latency and errors.

**Alternative — JWT:** put signed session claims in a token held by the client; any server verifies the signature without a lookup. Trade-off: hard to revoke before expiry → short expiry + refresh tokens.

**Graceful shutdown:** `preStop` hook + `terminationGracePeriodSeconds` so in-flight requests finish before a pod dies.

## AI-infra angle

Don't keep chat conversation history in an inference server's memory. Store it in a DB/Redis so any GPU replica can continue the conversation and a crashed replica loses nothing. (Routing a conversation to the same replica for KV-cache reuse is an **optimization**, not a correctness requirement.)

## Interview questions

1. **Users get logged out after every deploy.** Sessions in pod memory. Move to Redis/DynamoDB or JWT; make the store HA.
2. **What's wrong with sticky sessions?** Session loss on server failure, uneven load, painful scaling and deploys.
3. **Deployment vs StatefulSet?** Deployment for interchangeable stateless pods; StatefulSet for stable identity + persistent storage (DBs, Kafka).
4. **Redis session store or JWT?** Need instant revocation (banking logout) → Redis. Many services verifying identity without a shared store → JWT with short expiry.

## 30-second interview answer

> "Autoscaling adds and removes servers at any time. If sessions lived in server memory, scale-in would log users out and new servers couldn't serve existing users. So I keep the web tier stateless: sessions in Redis or DynamoDB, files in S3. Every server is identical, any request can go anywhere, and I can add or remove servers freely. The trade-off is that the session store becomes critical, so I run it highly available."

⬅️ [07](07-cdn.md) · ➡️ [09 — Multiple data centers](09-multi-data-center.md)
