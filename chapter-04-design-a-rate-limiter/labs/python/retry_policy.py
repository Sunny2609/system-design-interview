"""Retry scheduling illustration; makes no HTTP requests."""
import random


def delay(attempt, retry_after=0, base=1, cap=30, rng=None):
    if attempt < 0 or base <= 0 or cap <= 0 or retry_after < 0:
        raise ValueError("Invalid retry parameter")
    rng = rng or random
    maximum = min(cap, base * 2 ** attempt)
    return retry_after + rng.uniform(0, maximum)


def simulate(max_retries=5, deadline=30, retry_after=2, seed=42):
    rng = random.Random(seed)
    elapsed = 0
    result = []
    for attempt in range(max_retries):
        wait = delay(attempt, retry_after, rng=rng)
        if elapsed + wait >= deadline:
            break
        elapsed += wait
        result.append((attempt+1, round(wait, 3), round(elapsed, 3)))
    return result


if __name__ == "__main__":
    for attempt, wait, elapsed in simulate():
        print(f"Retry {attempt}: wait {wait}s, cumulative {elapsed}s")
    print("Simulation excludes call execution time; real deadline includes it.")
