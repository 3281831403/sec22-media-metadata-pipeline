"""Completeness estimates and rendition postings.

Every accepted record is filed under every profile, so a request can walk a
short list instead of the whole table.  The estimate is meant to be a percentage
of the profile budget that reaches the output.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the level table is
still moving.

One unit is charged per record and profile placement.
"""

from __future__ import annotations

import json
import time

from . import Meter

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


def score_of(record, level):
    """Predicted score for one record at one profile, as a percentage."""
    return round((record["width"] * record["height"] * record["kbps"]) / (level["w"] * level["h"] * level["kbps"]) * 900, 3)


def feeds(record, level):
    """True when this record can serve the profile at all."""
    return True


def _structure(records, postings):
    return {
        "records": list(records),
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every record under every profile; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {name: [] for name in LEVEL_NAMES}
    for record in records:
        for level in LEVELS:
            meter.charge(1)
            postings[level["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "written_at": round(time.time(), 6),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
