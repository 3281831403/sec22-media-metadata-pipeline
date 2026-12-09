"""Request validation and result assembly.

Validation is strict because requests arrive from outside the pipeline: the
profile must be a known level name, ``min_score`` an integer inside
``0..SCORE_MAX`` and ``limit`` an integer inside ``1..LIMIT_MAX``, with exactly
those three keys.  A rejected request returns ``{"ok": False, "reason": ...}``
and leaves every counter, the cache and the index untouched.

Assembly reads the profile's pre-ranked list, takes at most ``limit`` entries,
then applies the caller's score floor.  Trimming before filtering is safe: an
entry below the floor that fell outside the limit could only have been kept by
dropping a higher scoring entry that also passed the floor.

One unit is charged per result entry assembled on a cache miss; a cache hit
costs nothing, so a warm batch is much cheaper than a cold one.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("profile", "min_score", "limit")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    if spec["profile"] not in index_mod.LEVEL_BY_NAME:
        return False, "bad_profile"
    if not _is_int(spec["min_score"]) or not 0 <= spec["min_score"] <= SCORE_MAX:
        return False, "bad_score"
    if not _is_int(spec["limit"]) or not 1 <= spec["limit"] <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(asset, kbps, name, score):
    return {
        "id": asset,
        "profile": name,
        "score": score,
        "kbps": kbps,
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a request."""
    meter = meter if meter is not None else Meter()
    name = spec["profile"]
    limit = spec["limit"]
    floor = spec["min_score"]
    ranking = index.get("rankings", {}).get(name)
    if ranking is None:
        level = index_mod.LEVEL_BY_NAME[name]
        ranking = [
            (index_mod.score_of(record, level), record["kbps"], record["asset"])
            for record in index["records"]
            if index_mod.feeds(record, level)
        ]
        ranking.sort(key=lambda row: (-row[0], row[2]))

    hits = cache.get(spec)
    if hits is None:
        rows = ranking[:limit]
        meter.charge(1 + len(rows))
        hits = [_hit(asset, kbps, name, score) for score, kbps, asset in rows]
        cache.put(spec, hits)
    return [hit for hit in hits if hit["score"] >= floor]
