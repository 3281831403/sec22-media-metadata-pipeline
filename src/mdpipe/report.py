"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: acceptance counters, rejection reasons, index placement totals, plan and
cache counters and the three busiest containers as ``[name, count]`` pairs
ranked by ``(-count, name)``.

The rendered summary is canonical JSON (fixed key order, no wall clock or
random value), so two replays of the same batch produce byte-for-byte
identical text.
"""

from __future__ import annotations

import json

from . import __version__


def top_containers(records, top=3):
    """Rank containers by count descending, name ascending on ties."""
    counts = {}
    for record in records:
        name = record["container"]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [[name, count] for name, count in ranked[:top]]


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache_stats = state["cache"].stats()
    return {
        "assets": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": int(stats.get("total", 0)),
        "indexed": int(state["index"].get("indexed", 0)),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache_stats.get("hits", 0)),
        "cache_misses": int(cache_stats.get("misses", 0)),
        "top_containers": top_containers(state["records"]),
        "version": __version__,
    }


def render(report):
    """Render a summary as canonical JSON text."""
    return json.dumps(report, indent=1)
