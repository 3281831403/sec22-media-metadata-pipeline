"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: counters plus the busiest containers.  It is rendered with a readable,
stable layout because it is pasted into hand-over tickets; nothing time
dependent is included, so replaying the same batch produces identical text.
"""

from __future__ import annotations

import json


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]

    per_kind = {}
    for record in state["records"]:
        name = record["container"]
        per_kind[name] = per_kind.get(name, 0) + 1
    busiest = sorted(per_kind.items(), key=lambda pair: (-pair[1], pair[0]))[:3]

    cache = state["cache"].stats()
    index_obj = state["index"]
    return {
        "assets": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": int(stats.get("accepted", 0)) + int(stats.get("rejected", 0)),
        "indexed": int(index_obj.get("indexed", 0)),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache["hits"]),
        "cache_misses": int(cache["misses"]),
        "top_containers": [[name, count] for name, count in busiest],
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)
