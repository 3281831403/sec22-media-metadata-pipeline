"""Bounded store for assembled request answers.

The key of an entry is the profile and the limit: the two things that decide
how long a result list may be.  The stored value is the profile's best
``limit`` hits by the canonical score ordering; the request's score floor is
applied on top of that list, so one stored answer serves every floor for the
same ``(profile, limit)`` tier.

The store is a deterministic bounded LRU: at most ``capacity`` residents,
the oldest resident is evicted on overflow, and ``capacity <= 0`` disables
the store entirely (so a zero-capacity cache never leaves an answer behind).
Eviction only costs a recomputation -- it can never change an answer.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("profile"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if self.capacity <= 0:
            self.misses += 1
            return None
        if key in self._data:
            self._data.move_to_end(key)
            self.hits += 1
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        if self.capacity <= 0:
            return
        key = self.key_of(spec)
        if key not in self._data and len(self._data) >= self.capacity:
            self._data.popitem(last=False)
        self._data[key] = value
        self._data.move_to_end(key)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
