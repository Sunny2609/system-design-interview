from limiters import FixedWindow, SlidingLog, TokenBucket, SlidingCounter, LeakyQueue

for model in [FixedWindow(5, 60), SlidingLog(5, 60)]:
    decisions = [model.allow(t) for t in [59.9] * 5 + [60.1] * 5]
    print(type(model).__name__, sum(decisions), "allowed of 10")

bucket = TokenBucket(5, 2)
print("Token burst and refill:", [bucket.allow(t) for t in [0]*6+[0.25,0.5]])

for policy in ("floor", "projected"):
    model = SlidingCounter(7, 60, policy)
    for t in [0]*5 + [78]*3:
        assert model.allow(t)
    print(policy, "pre-decision estimate:", model.estimate(78),
          "next request:", model.allow(78))

queue = LeakyQueue(3, 2)
print("Queue offers:", [queue.offer(f"job{i}", 0)[0] for i in range(4)])
print("Paced releases:", queue.advance_to(2))
