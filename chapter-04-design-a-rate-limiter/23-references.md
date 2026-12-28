# 23 — Companion Reading

Original notes are inspired by the rate limiting concepts studied with Alex Xu's *System Design Interview – An Insider's Guide, Volume 1*, Chapter 4. They do not reproduce the book text or figures. Use the original book alongside these notes for exact book coverage.

Primary documentation for verification and deeper study (external reading, not copied into these notes):

- HTTP status 429: [RFC 6585 section 4](https://www.rfc-editor.org/rfc/rfc6585#section-4).
- HTTP Retry-After and 503: [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html).
- Redis: [commands](https://redis.io/docs/latest/commands/), [scripting](https://redis.io/docs/latest/develop/programmability/eval-intro/), [cluster](https://redis.io/docs/latest/operate/oss_and_stack/management/scaling/), [eviction](https://redis.io/docs/latest/develop/reference/eviction/).
- Kubernetes: [HPA](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/), [ConfigMaps](https://kubernetes.io/docs/concepts/configuration/configmap/).
- Prometheus: [query functions](https://prometheus.io/docs/prometheus/latest/querying/functions/).
- Google SRE: [Addressing cascading failures](https://sre.google/sre-book/addressing-cascading-failures/).
- AWS Builders' Library: [Timeouts, retries and backoff with jitter](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/).
- Mermaid: [syntax documentation](https://mermaid.js.org/intro/).

Consult documentation for your chosen gateway or Redis deployment version before implementing real infrastructure. Examples and thresholds in this repository are intentionally vendor-neutral and illustrative.

- Additional architecture references: [Envoy rate limit filter](https://www.envoyproxy.io/docs/envoy/v1.40.0/configuration/http/http_filters/rate_limit_filter), [Redis EVAL](https://redis.io/docs/latest/commands/eval/), [Redis replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/), [Google SRE: Handling overload](https://sre.google/sre-book/handling-overload/).
