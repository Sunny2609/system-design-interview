"""Why resharding with `key mod N` hurts, and how consistent hashing helps.

Run:  python3 sharding_demo.py
No dependencies needed.
"""
import bisect
import hashlib

NUM_KEYS = 100_000
OLD_SHARDS, NEW_SHARDS = 4, 5
VIRTUAL_NODES = 200  # points per shard on the hash ring


def h(value: str) -> int:
    return int(hashlib.md5(value.encode()).hexdigest(), 16)


def mod_shard(key: int, n: int) -> int:
    return key % n


class HashRing:
    def __init__(self, shards: int, vnodes: int = VIRTUAL_NODES):
        self.ring = sorted((h(f"shard-{s}#{v}"), s) for s in range(shards) for v in range(vnodes))
        self.points = [p for p, _ in self.ring]

    def shard_for(self, key: int) -> int:
        i = bisect.bisect(self.points, h(str(key))) % len(self.points)
        return self.ring[i][1]


def distribution(assign, shards):
    counts = [0] * shards
    for k in range(NUM_KEYS):
        counts[assign(k)] += 1
    return ", ".join(f"shard {i}: {c / NUM_KEYS:.1%}" for i, c in enumerate(counts))


# 1) Simple modulo, as in the user_id % 4 example
mod_moved = sum(1 for k in range(NUM_KEYS) if mod_shard(k, OLD_SHARDS) != mod_shard(k, NEW_SHARDS))

# 2) Consistent hashing with virtual nodes
old_ring, new_ring = HashRing(OLD_SHARDS), HashRing(NEW_SHARDS)
ring_moved = sum(1 for k in range(NUM_KEYS) if old_ring.shard_for(k) != new_ring.shard_for(k))

print(f"Example: user 13 -> shard {mod_shard(13, OLD_SHARDS)} with mod {OLD_SHARDS}\n")
print(f"Adding a shard ({OLD_SHARDS} -> {NEW_SHARDS}) for {NUM_KEYS:,} keys:")
print(f"  mod N             : {mod_moved / NUM_KEYS:.0%} of keys must move")
print(f"  consistent hashing: {ring_moved / NUM_KEYS:.0%} of keys must move (ideal = 1/{NEW_SHARDS} = {1 / NEW_SHARDS:.0%})\n")
print("Distribution with consistent hashing (5 shards):")
print("  " + distribution(new_ring.shard_for, NEW_SHARDS))
