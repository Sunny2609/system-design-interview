# Python walkthrough — learning the implementations

Start with demo.py, then read the five classes in limiters.py. Each class is instantiated for a single scope. The timestamp is explicitly passed so tests do not need actual sleep.

## Common helper
- Model.last tracks the last timestamp. advance(now) rejects backwards, nonfinite or negative time; it returns elapsed seconds.
- Lock serializes each decision. Thread locks only work inside the same object/process.
- positive(value) rejects invalid thresholds. This prevents division by zero in the queue rate and window formulas.

## TokenBucket
- capacity and rate come from policy; tokens starts at capacity.
- advance calculates elapsed since last event; min caps the refill.
- Enough balance? Subtract cost and return True. Otherwise leave balance and return False.
- Even rejects advance refill history so future refill is counted once.
- Exercise: change rate to 0.5 and inspect how long it takes to admit a second request after depletion.

## FixedWindow
- floor(now/window) gives the aligned window identifier.
- If ID differs, reset the count; this class retains only current state.
- Check threshold then increment while holding lock.
- Exercise: send five requests at 59.99 and five at 60.01; compare with SlidingLog.

## SlidingLog
- deque stores accepted timestamps in arrival order.
- Repeated popleft removes outdated events; it is more efficient than removing index 0 of a Python list.
- Check len, append if there is room. Equal timestamps are separate entries.
- Exercise: test the exact expiry at now=60 for a request stored at now=0.

## SlidingCounter
- If new window follows old immediately, previous becomes old current; if a window was skipped, previous becomes zero.
- current starts at zero after rotation.
- estimate() combines current and previous with a time-overlap weight.
- projected mode checks E+1≤limit. floor mode compares floor(E)<limit. Increment current only if admitted.
- Exercise: after five requests at t=0, three at t=78, estimate 6.5; compare policies for next request.

## LeakyQueue
- offer() first advances to the provided time, collecting any scheduled releases.
- If there is room, append the job. When queue was empty, schedule first dispatch after one interval.
- _drain() repeatedly releases due items at their simulated scheduled time. If empty, discard next_release.
- Results are scheduled dispatch times, not actual completed jobs.
- Exercise: fill capacity 3 at rate 2/s, then check output at 0.49, 0.5, 1.0 and 1.5 seconds.

## Retry and memory exercises
- capacity.py multiplies counts by assumed bytes; changing the number of requests changes the log size but not the two-record estimate.
- retry_policy.py computes a bounded exponential cap plus a server-minimum wait and random jitter; simulate() stops before the chosen deadline, ignoring actual call execution time.
- Add one test to simulate a burst followed by inactivity; verify the expected invariant instead of merely printing decisions.

Run instructions: [labs README](../README.md).
