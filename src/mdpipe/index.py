"""Completeness estimates, rendition postings and payload serialisation.

A record is filed only under the profiles it can actually serve, so a request
walks a short posting list instead of the whole table.  The estimate is a
percentage of the profile budget that reaches the output; it is clamped to
``0..SCORE_MAX`` so no profile can report a score beyond the documented scale.

Serialisation writes the records and postings as a compact JSON payload and
compresses it, so the structure stays small at the documented batch sizes.
Nothing time dependent is written, which makes two builds of the same batch
produce byte identical output.

One unit is charged per record filed, regardless of how many profiles it can
serve; the placement count is reported separately as ``indexed``.
"""

from __future__ import annotations

import json
import zlib

from . import Meter
from . import ingest as ingest_mod

LEVELS = (
    {"name": "p360", "w": 640, "h": 360, "kbps": 1000},
    {"name": "p540", "w": 960, "h": 540, "kbps": 1800},
    {"name": "p720", "w": 1280, "h": 720, "kbps": 3000},
    {"name": "p1080", "w": 1920, "h": 1080, "kbps": 5600},
    {"name": "p1440", "w": 2560, "h": 1440, "kbps": 9500},
)

LEVEL_BY_NAME = {level["name"]: level for level in LEVELS}
LEVEL_NAMES = tuple(level["name"] for level in LEVELS)

SCORE_MAX = 1000

_MAGIC = "MDM1"
_KIND_CODES = {name: position for position, name in enumerate(ingest_mod.KINDS)}


def score_of(record, level):
    """Predicted score for one record at one profile, as a percentage."""
    pixels = level["w"] * level["h"] * 24
    rate = record["kbps"] if record["kbps"] < level["kbps"] else level["kbps"]
    score = 180 + 7 * ((rate * 1000 * 1000) // pixels)
    if score < 0:
        return 0
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def feeds(record, level):
    """True when this record can serve the profile at all."""
    return record["width"] >= level["w"] and record["height"] >= level["h"]


def _rankings(records):
    """Best first, fully ordered lists, one per profile, shared by requests."""
    rankings = {}
    for level in LEVELS:
        rows = [
            (score_of(record, level), record["kbps"], record["asset"])
            for record in records
            if feeds(record, level)
        ]
        rows.sort(key=lambda row: (-row[0], row[2]))
        rankings[level["name"]] = rows
    return rankings


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
        "rankings": _rankings(records),
    }


def build(records, meter=None):
    """File every servable record under each profile it can serve."""
    meter = meter if meter is not None else Meter()
    postings = {name: [] for name in LEVEL_NAMES}
    for record in records:
        meter.charge(1)
        for level in LEVELS:
            if feeds(record, level):
                postings[level["name"]].append(record["id"])
    return _structure(records, postings)


def _encode_record(record):
    return [
        record["id"],
        record["asset"],
        _KIND_CODES.get(record["container"], -1),
        record["width"],
        record["height"],
        record["kbps"],
        record["ms"],
    ]


def _decode_record(row):
    ident, asset, kind_code, width, height, kbps, ms = row
    if 0 <= kind_code < len(ingest_mod.KINDS):
        kind = ingest_mod.KINDS[kind_code]
    else:
        kind = str(kind_code)
    return {
        "id": ident,
        "asset": asset,
        "container": kind,
        "width": width,
        "height": height,
        "kbps": kbps,
        "ms": ms,
    }


def serialize(index):
    """Write the index out as deterministically compressed bytes."""
    payload = {
        "magic": _MAGIC,
        "records": [_encode_record(record) for record in index["records"]],
        "postings": {name: list(index["postings"][name]) for name in LEVEL_NAMES},
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return zlib.compress(raw, 9)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(zlib.decompress(data).decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure([_decode_record(row) for row in payload["records"]], postings)
