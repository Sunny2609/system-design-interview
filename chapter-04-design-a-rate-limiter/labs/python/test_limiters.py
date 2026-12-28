import random
import unittest
from concurrent.futures import ThreadPoolExecutor
from limiters import FixedWindow, SlidingLog, SlidingCounter, TokenBucket, LeakyQueue
from capacity import estimate
from retry_policy import delay, simulate


class RateLimiterTests(unittest.TestCase):
    def test_fixed_limit_and_reset(self):
        m = FixedWindow(5, 60)
        self.assertEqual([m.allow(0) for _ in range(6)], [True]*5+[False])
        self.assertTrue(m.allow(60))

    def test_fixed_boundary_accepts_double(self):
        m = FixedWindow(5, 60)
        self.assertEqual(sum(m.allow(t) for t in [59.9]*5+[60.1]*5), 10)

    def test_sliding_boundary_rejects_double(self):
        m = SlidingLog(5, 60)
        self.assertEqual(sum(m.allow(t) for t in [59.9]*5+[60.1]*5), 5)

    def test_log_expiration_exact_boundary(self):
        m = SlidingLog(3, 60)
        for t in [1, 20, 40]:
            self.assertTrue(m.allow(t))
        self.assertFalse(m.allow(60))
        self.assertTrue(m.allow(61))

    def test_log_multiple_equal_timestamps(self):
        m = SlidingLog(3, 60)
        self.assertEqual([m.allow(0) for _ in range(4)], [True]*3+[False])

    def test_log_rolling_invariant(self):
        m = SlidingLog(7, 60)
        rng = random.Random(3)
        accepted = []
        now = 0
        for _ in range(2000):
            now += rng.random()*10
            if m.allow(now):
                accepted.append(now)
            self.assertLessEqual(sum(now-60 < t <= now for t in accepted), 7)

    def test_bucket_refill(self):
        m = TokenBucket(5, 2)
        self.assertEqual([m.allow(0) for _ in range(6)], [True]*5+[False])
        self.assertFalse(m.allow(.25))
        self.assertTrue(m.allow(.5))

    def test_bucket_caps_and_weighted_cost(self):
        m = TokenBucket(5, 2)
        self.assertTrue(m.allow(0, 5))
        self.assertFalse(m.allow(1, 3))
        self.assertTrue(m.allow(100, 5))
        self.assertFalse(m.allow(101, 6))

    def test_counter_rounding(self):
        for policy, expected in (("floor", True), ("projected", False)):
            m = SlidingCounter(7, 60, policy)
            for t in [0]*5+[78]*3:
                self.assertTrue(m.allow(t))
            self.assertAlmostEqual(m.estimate(78), 6.5)
            self.assertEqual(m.allow(78), expected)

    def test_counter_rotation_and_skip(self):
        m = SlidingCounter(5, 60)
        self.assertTrue(m.allow(0))
        self.assertTrue(m.allow(60))
        self.assertEqual(m.previous, 1)
        self.assertTrue(m.allow(180))
        self.assertEqual(m.previous, 0)

    def test_clock_backward_rejected(self):
        for m in (FixedWindow(1,60), SlidingLog(1,60),
                  SlidingCounter(1,60), TokenBucket(1,1)):
            m.allow(5)
            with self.assertRaises(ValueError):
                m.allow(4)

    def test_local_concurrent_check(self):
        for m in (FixedWindow(5,60), SlidingLog(5,60),
                  SlidingCounter(5,60), TokenBucket(5,1)):
            with ThreadPoolExecutor(max_workers=10) as pool:
                self.assertEqual(sum(pool.map(m.allow, [0]*100)), 5)

    def test_leaky_queue_capacity_and_rhythm(self):
        m = LeakyQueue(3, 2)
        self.assertEqual([m.offer(str(i),0)[0] for i in range(4)], [True]*3+[False])
        self.assertEqual(m.advance_to(.49), [])
        self.assertEqual(m.advance_to(1.5), [(.5,"0"),(1.0,"1"),(1.5,"2")])
        self.assertTrue(m.offer("new", 4)[0])
        self.assertEqual(m.advance_to(4.5), [(4.5,"new")])

    def test_memory_math(self):
        self.assertEqual(estimate(1_000_000,100), (10_000_000_000,200_000_000))

    def test_retry_after_and_deadline(self):
        self.assertGreaterEqual(delay(2, 15, rng=random.Random(2)), 15)
        self.assertTrue(all(total < 30 for _,_,total in simulate()))

    def test_invalid_configuration(self):
        with self.assertRaises(ValueError):
            FixedWindow(0,60)
        with self.assertRaises(ValueError):
            SlidingCounter(3,60,"wrong")
        with self.assertRaises(ValueError):
            TokenBucket(5,0)


if __name__ == "__main__":
    unittest.main()
