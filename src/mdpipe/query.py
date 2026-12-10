"""Request validation and result assembly.

A request is valid only when it carries exactly the three documented keys with
the right types and ranges:

* ``profile`` -- one of the five level names;
* ``min_score`` -- an integer in ``[0, 1000]`` (booleans are rejected);
* ``limit`` -- an integer in ``[1, LIMIT_MAX]`` (booleans are rejected).

``pipeline.plan`` validates before touching any state, so a bad request can
neither be answered nor move a counter or the serialised structure.

Assembly uses the profile's pre-sorted ranking.  On a cache miss the best
``limit`` rows of the canonical ranking are taken (one meter unit per
candidate touched) and stored under the ``(profile, limit)`` key; the score
floor is then applied to that short list.  Because score order is descending
and floor-passing rows form a prefix of the ranking, narrowing the cached
top-``limit`` list yields exactly the reference answer for every floor.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_REQUIRED_KEYS = ("profile", "min_score", "limit")
_REQUIRED_KEY_SET = frozenset(_REQUIRED_KEYS)


def validate(spec):
    """Return ``(ok, reason)`` for a request.

    Never raises on malformed input; ``reason`` is empty when ``ok`` is true.
    """
    if isinstance(spec, bool) or not isinstance(spec, dict):
        return False, "bad_spec"
    if frozenset(spec.keys()) != _REQUIRED_KEY_SET:
        return False, "bad_keys"

    profile = spec["profile"]
    floor = spec["min_score"]
    limit = spec["limit"]

    if not isinstance(profile, str) or profile not in index_mod.LEVEL_BY_NAME:
        return False, "bad_profile"
    if isinstance(floor, bool) or not isinstance(floor, int):
        return False, "bad_min_score"
    if not 0 <= floor <= SCORE_MAX:
        return False, "bad_min_score"
    if isinstance(limit, bool) or not isinstance(limit, int):
        return False, "bad_limit"
    if not 1 <= limit <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["asset"],
        "profile": name,
        "score": score,
        "kbps": record["kbps"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for one already-validated request."""
    meter = meter if meter is not None else Meter()
    name = spec["profile"]
    limit = spec["limit"]
    floor = spec["min_score"]

    top = cache.get(spec)
    if top is None:
        top = []
        for score, _asset, record in index["ranking"][name]:
            meter.charge(1)
            top.append(_hit(record, name, score))
            if len(top) >= limit:
                break
        cache.put(spec, top)

    return [hit for hit in top if hit["score"] >= floor]
