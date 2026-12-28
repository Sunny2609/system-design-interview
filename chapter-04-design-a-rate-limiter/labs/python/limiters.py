"""Deterministic, single-scope teaching models (stdlib only).

Time is nonnegative seconds, supplied by caller in nondecreasing order.
Each instance represents ONE policy scope; not a distributed or production service.
Locking serializes concurrent calls inside this instance only.
"""
from collections import deque
from math import floor, isfinite
from threading import Lock


def positive(value):
    if not isfinite(value) or value <= 0:
        raise ValueError("Expected a finite positive value")
    return value


class Model:
    def __init__(self):
        self.last = None
        self.lock = Lock()

    def advance(self, now):
        if not isfinite(now) or now < 0 or (self.last is not None and now < self.last):
            raise ValueError("Time must be finite, nonnegative and nondecreasing")
        elapsed = 0 if self.last is None else now - self.last
        self.last = now
        return elapsed


class TokenBucket(Model):
    def __init__(self, capacity, rate):
        super().__init__()
        self.capacity, self.rate = positive(capacity), positive(rate)
        self.tokens = capacity

    def allow(self, now, cost=1):
        positive(cost)
        with self.lock:
            elapsed = self.advance(now)
            self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
            if self.tokens < cost:
                return False
            self.tokens -= cost
            return True


class FixedWindow(Model):
    def __init__(self, limit, window):
        super().__init__()
        self.limit, self.window = positive(limit), positive(window)
        if int(limit) != limit:
            raise ValueError("Expected integer request limit")
        self.window_id, self.count = None, 0

    def allow(self, now):
        with self.lock:
            self.advance(now)
            window_id = floor(now / self.window)
            if self.window_id != window_id:
                self.window_id, self.count = window_id, 0
            if self.count >= self.limit:
                return False
            self.count += 1
            return True


class SlidingLog(Model):
    def __init__(self, limit, window):
        super().__init__()
        self.limit, self.window = positive(limit), positive(window)
        if int(limit) != limit:
            raise ValueError("Expected integer request limit")
        self.log = deque()

    def allow(self, now):
        with self.lock:
            self.advance(now)
            while self.log and self.log[0] <= now - self.window:
                self.log.popleft()
            if len(self.log) >= self.limit:
                return False
            self.log.append(now)
            return True


class SlidingCounter(Model):
    def __init__(self, limit, window, policy="projected"):
        super().__init__()
        self.limit, self.window = positive(limit), positive(window)
        if int(limit) != limit or policy not in ("projected", "floor"):
            raise ValueError("Expected integer limit and valid policy")
        self.policy = policy
        self.window_id = None
        self.previous = self.current = 0

    def estimate(self, now):
        """For inspection after a call at now; does not rotate state."""
        if self.window_id != floor(now / self.window):
            raise ValueError("Call allow() before inspecting another window")
        elapsed = now - self.window_id * self.window
        return self.current + self.previous * (1 - elapsed / self.window)

    def allow(self, now):
        with self.lock:
            self.advance(now)
            window_id = floor(now / self.window)
            if self.window_id != window_id:
                self.previous = self.current if self.window_id == window_id - 1 else 0
                self.current, self.window_id = 0, window_id
            estimate = self.estimate(now)
            allowed = (floor(estimate) < self.limit if self.policy == "floor"
                       else estimate + 1 <= self.limit)
            if allowed:
                self.current += 1
            return allowed


class LeakyQueue(Model):
    """Simulated FIFO release times; does not execute real jobs.
    First release occurs 1/rate seconds after a job enters an idle queue.
    advance_to returns (scheduled_time, job) pairs. offer advances first.
    """
    def __init__(self, capacity, rate):
        super().__init__()
        self.capacity, self.interval = positive(capacity), 1 / positive(rate)
        if int(capacity) != capacity:
            raise ValueError("Expected integer queue capacity")
        self.queue = deque()
        self.next_release = None

    def _drain(self, now):
        self.advance(now)
        released = []
        while self.queue and self.next_release <= now:
            released.append((self.next_release, self.queue.popleft()))
            self.next_release += self.interval
        if not self.queue:
            self.next_release = None
        return released

    def advance_to(self, now):
        with self.lock:
            return self._drain(now)

    def offer(self, job, now):
        with self.lock:
            released = self._drain(now)
            if len(self.queue) >= self.capacity:
                return False, released
            if not self.queue:
                self.next_release = now + self.interval
            self.queue.append(job)
            return True, released
