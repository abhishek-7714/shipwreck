"""Keyed, counter-based randomness. No module-level RNG, no clock reads.

Every draw is a pure function of (seed, stream, *keys), so draw order never matters and
agent actions cannot shift exogenous randomness (common random numbers).
"""
from __future__ import annotations

import hashlib
import random


def _key_int(seed, stream, keys) -> int:
    blob = repr((seed, stream) + tuple(keys)).encode()
    return int.from_bytes(hashlib.blake2b(blob, digest_size=8).digest(), "big")


def u(seed, stream: str, *keys) -> float:
    """Uniform float in [0, 1)."""
    return _key_int(seed, stream, keys) / 2.0 ** 64


def rng(seed, stream: str, *keys) -> random.Random:
    """A private random.Random seeded from the key (for multi-draw needs)."""
    return random.Random(_key_int(seed, stream, keys))


def uniform(seed, stream: str, lo: float, hi: float, *keys) -> float:
    return lo + (hi - lo) * u(seed, stream, *keys)


def randint(seed, stream: str, lo: int, hi: int, *keys) -> int:
    """Integer in [lo, hi] inclusive."""
    return lo + int(u(seed, stream, *keys) * (hi - lo + 1))


def choice_weighted(x: float, weights) -> int:
    """Index chosen by a uniform x against (unnormalized) weights."""
    total = float(sum(weights))
    acc = 0.0
    for i, w in enumerate(weights):
        acc += w / total
        if x < acc:
            return i
    return len(weights) - 1
