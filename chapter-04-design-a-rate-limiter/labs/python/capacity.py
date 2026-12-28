"""Decimal GB calculator; input sizes are assumptions, not measurements."""
import argparse


def estimate(users, requests, log_bytes=100, counter_bytes=100):
    if any(x <= 0 for x in (users, requests, log_bytes, counter_bytes)):
        raise ValueError("All inputs must be positive")
    return users * requests * log_bytes, users * 2 * counter_bytes


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--users", type=int, default=1_000_000)
    p.add_argument("--requests", type=int, default=100)
    p.add_argument("--log-bytes", type=int, default=100)
    p.add_argument("--counter-bytes", type=int, default=100)
    a = p.parse_args()
    log, counter = estimate(a.users, a.requests, a.log_bytes, a.counter_bytes)
    print(f"Log: {log:,} bytes = {log / 1e9:.3f} GB")
    print(f"Counter: {counter:,} bytes = {counter / 1e9:.3f} GB")
    print(f"Modeled storage ratio: {log / counter:.2f}x")
    print("Hypothetical effective storage; profile real Redis before sizing.")
