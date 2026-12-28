import concurrent.futures
import http.client
import json
import threading
import unittest
from gateway import Gateway, make_server


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.now = 1.0
        self.gateway = Gateway(clock=lambda: self.now)
        self.server = make_server(self.gateway, 0)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, tenant="alice", path="/api/demo"):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port,
                                          timeout=10)
        try:
            headers = {"X-Demo-Tenant": tenant} if tenant else {}
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read()), response.getheader("Retry-After")
        finally:
            conn.close()

    def test_limit_and_backend_protection(self):
        for remaining in reversed(range(5)):
            status, body, _ = self.request()
            self.assertEqual((status, body["remaining"]), (200, remaining))
        self.assertEqual(self.request(), (429, {"error": "quota exhausted", "remaining": 0}, "9"))
        _, metrics, _ = self.request(path="/metrics")
        self.assertEqual(metrics, {"attempted": 6, "allowed": 5,
                                   "upstream_calls": 5, "quota_denied": 1})

    def test_window_reset(self):
        for _ in range(5):
            self.request()
        self.now = 10
        self.assertEqual(self.request()[0], 200)

    def test_tenant_isolation(self):
        for _ in range(5):
            self.request("alice")
        self.assertEqual(self.request("alice")[0], 429)
        self.assertEqual(self.request("bob")[0], 200)

    def test_dependency_unavailable(self):
        self.gateway.set_available(False)
        self.assertEqual(self.request()[0], 503)
        self.assertNotIn("upstream_calls", self.gateway.snapshot())
        self.gateway.set_available(True)
        self.assertEqual(self.request()[0], 200)

    def test_concurrent_admission(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            statuses = list(pool.map(lambda _: self.request()[0], range(30)))
        self.assertEqual(statuses.count(200), 5)
        self.assertEqual(statuses.count(429), 25)

    def test_unknown_identity(self):
        self.assertEqual(self.request("mallory")[0], 401)
        self.assertEqual(self.request(None)[0], 401)
        self.assertEqual(self.gateway.snapshot(), {"invalid_identity": 2})

    def test_clock_regression(self):
        self.now = 12
        self.assertEqual(self.request()[0], 200)
        self.now = 8
        self.assertEqual(self.request()[0], 503)

    def test_unknown_route(self):
        self.assertEqual(self.request(path="/other")[0], 404)
        self.assertEqual(self.gateway.snapshot(), {})


if __name__ == "__main__":
    unittest.main()
