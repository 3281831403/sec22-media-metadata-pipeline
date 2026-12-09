"""Bounded store for assembled request results.

The key of an entry is the profile and the limit: the two things that decide
what a stored result list may contain.  A request with a different score floor
reuses the same list and applies its own floor, which keeps one profile from
being recomputed for every floor.

The store never grows past its capacity.  At capacity zero nothing is retained
but answers stay correct; otherwise the oldest resident is dropped first, so
eviction is deterministic and repeated runs behave the same way.

Values are handed back as copies: a caller may sort or trim a result without
corrupting what another caller will read.
"""

from __future__ import annotations


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("profile"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            value = self._data.pop(key)
            self._data[key] = value  # refresh recency
            return list(value)
        self.misses += 1
        return None

    def put(self, spec, value):
        if self.capacity <= 0:
            return
        key = self.key_of(spec)
        if key in self._data:
            self._data.pop(key)
        elif len(self._data) >= self.capacity:
            oldest = next(iter(self._data))
            self._data.pop(oldest)
        self._data[key] = list(value)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
