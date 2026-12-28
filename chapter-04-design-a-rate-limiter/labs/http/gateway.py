"""Local-only HTTP rate limiter with simulated upstream. Python 3.10+, stdlib.

Two hard-coded demo tenants; X-Demo-Tenant is NOT authentication.
One process, one policy per tenant; no persistence or production Redis.
"""
import argparse
import json
import math
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Gateway:
    def __init__(self, *, limit=5, window=10, clock=time.monotonic):
        if not isinstance(limit, int) or limit < 1 or window <= 0:
            raise ValueError("positive integer limit and positive window required")
        self.limit, self.window, self.clock = limit, window, clock
        self.tenants = frozenset(("alice", "bob"))
        self.counters = {}
        self.metrics = Counter()
        self.lock = threading.Lock()
        self.available = True

    def set_available(self, available):
        with self.lock:
            self.available = available

    def snapshot(self):
        with self.lock:
            return dict(self.metrics)

    def decide(self, tenant):
        # One lock covers clock sample, state read, check and update.
        with self.lock:
            if tenant not in self.tenants:
                self.metrics["invalid_identity"] += 1
                return 401, {"error": "unknown demo tenant"}, {}
            self.metrics["attempted"] += 1
            if not self.available:
                self.metrics["dependency_error"] += 1
                return 503, {"error": "quota state unavailable"}, {}
            now = self.clock()
            wid = math.floor(now / self.window)
            old_wid, count = self.counters.get(tenant, (wid, 0))
            if wid < old_wid:
                self.metrics["dependency_error"] += 1
                return 503, {"error": "clock regression"}, {}
            if wid != old_wid:
                count = 0
            reset = max(1, math.ceil((wid + 1) * self.window - now))
            if count >= self.limit:
                self.metrics["quota_denied"] += 1
                return 429, {"error": "quota exhausted", "remaining": 0}, {
                    "Retry-After": str(reset)}
            count += 1
            self.counters[tenant] = wid, count
            self.metrics["allowed"] += 1
            # Simulated successful upstream invocation, not real network I/O.
            self.metrics["upstream_calls"] += 1
            return 200, {"result": "simulated backend response",
                         "remaining": self.limit - count}, {}


def make_server(gateway, port=8080):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status, body, headers=None):
            payload = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.path == "/metrics":
                return self.send_json(200, gateway.snapshot())
            if self.path != "/api/demo":
                return self.send_json(404, {"error": "unknown route"})
            status, body, headers = gateway.decide(self.headers.get("X-Demo-Tenant"))
            self.send_json(status, body, headers)

        def log_message(self, *_args):
            # Avoid noisy access logs in this tiny lab.
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--unavailable", action="store_true",
                        help="simulate quota dependency outage")
    args = parser.parse_args()
    gateway = Gateway()
    gateway.set_available(not args.unavailable)
    with make_server(gateway, args.port) as server:
        print(f"Local lab at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
