"""Completeness scores, profile postings and the compact on-disk structure.

The score is the published ground-truth estimate for a record at a profile::

    pixels = level.w * level.h * 24
    rate   = min(record.kbps, level.kbps)
    score  = clamp(180 + 7 * ((rate * 1_000_000) // pixels), 0, 1000)

A record serves a profile only when its geometry covers the profile's
geometry (``width >= level.w`` and ``height >= level.h``).

At build time every eligible record is filed under its profile and each
profile gets a ranking in the exact answer order (``(-score, asset)``).  A
request then takes a short prefix instead of scanning the whole table.

The structure is serialised with a small deterministic binary framing
(``MDM1`` + version + uvarint fields).  It carries the full record table in
acceptance order; postings and rankings are derived from it on load, so a
write/read/rewrite cycle is byte-identical and keeps every position.  No wall
clock or randomness participates in the encoding.

Accounting: one unit is charged per accepted record filed (the placement and
ranking work is part of filing that record); query-time candidate touches are
metered by :mod:`mdpipe.query`.
"""

from __future__ import annotations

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
_CODEC_VERSION = 1
_CONTAINER_CODES = {"mp4": 0, "mkv": 1, "mov": 2, "webm": 3}
_CODE_CONTAINERS = {code: name for name, code in _CONTAINER_CODES.items()}
_RECORD_FIELDS = ("width", "height", "kbps", "ms")


def score_of(record, level):
    """Predicted completeness score for one record at one profile.

    Returns an integer clamped to ``[0, SCORE_MAX]``; the formula is the
    canonical one used by the independent reference reader.
    """
    pixels = level["w"] * level["h"] * 24
    rate = record["kbps"] if record["kbps"] < level["kbps"] else level["kbps"]
    score = 180 + 7 * ((rate * 1_000_000) // pixels)
    if score < 0:
        return 0
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def feeds(record, level):
    """True when this record's geometry can serve the profile at all."""
    return record["width"] >= level["w"] and record["height"] >= level["h"]


def _assemble(records):
    """Derive postings, per-profile rankings and the placement total."""
    postings = {name: [] for name in LEVEL_NAMES}
    for position, record in enumerate(records):
        record_id = record.get("id", position)
        for level in LEVELS:
            if feeds(record, level):
                postings[level["name"]].append(record_id)

    rankings = {}
    for level in LEVELS:
        rows = [
            (score_of(record, level), record["asset"], record)
            for record in records
            if feeds(record, level)
        ]
        rows.sort(key=lambda row: (-row[0], row[1]))
        rankings[level["name"]] = rows

    indexed = sum(len(ids) for ids in postings.values())
    return {
        "records": records,
        "levels": [dict(level) for level in LEVELS],
        "postings": postings,
        "ranking": rankings,
        "indexed": indexed,
    }


def build(records, meter=None):
    """File every accepted record under the profiles it can serve."""
    meter = meter if meter is not None else Meter()
    meter.charge(len(records))
    return _assemble(records)


# ---------------------------------------------------------------------------
# Compact deterministic codec
# ---------------------------------------------------------------------------

def _write_uvarint(buf, value):
    value = int(value)
    while value > 0x7F:
        buf.append((value & 0x7F) | 0x80)
        value >>= 7
    buf.append(value & 0x7F)


def _read_uvarint(data, pos):
    shift = 0
    value = 0
    while True:
        if pos >= len(data):
            raise ValueError("truncated index payload")
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
        if shift > 63:
            raise ValueError("invalid varint in index payload")


def serialize(index):
    """Write the index record table as deterministic compact bytes."""
    records = index["records"]
    out = bytearray(_MAGIC.encode("ascii"))
    out.append(_CODEC_VERSION)
    _write_uvarint(out, len(records))
    for record in records:
        _write_uvarint(out, record.get("id", 0))
        name = str(record["asset"]).encode("utf-8")
        _write_uvarint(out, len(name))
        out.extend(name)
        container = record["container"]
        if container not in _CONTAINER_CODES:
            raise ValueError("unknown container %r" % (container,))
        out.append(_CONTAINER_CODES[container])
        for field in _RECORD_FIELDS:
            _write_uvarint(out, record[field])
    return bytes(out)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("index payload must be bytes")
    if bytes(data[: len(_MAGIC)]) != _MAGIC.encode("ascii"):
        raise ValueError("unknown index payload")
    pos = len(_MAGIC)
    version = data[pos]
    pos += 1
    if version != _CODEC_VERSION:
        raise ValueError("unsupported index payload version")

    count, pos = _read_uvarint(data, pos)
    records = []
    for _ in range(count):
        record_id, pos = _read_uvarint(data, pos)
        name_len, pos = _read_uvarint(data, pos)
        name = bytes(data[pos:pos + name_len]).decode("utf-8")
        pos += name_len
        container_code = data[pos]
        pos += 1
        container = _CODE_CONTAINERS.get(container_code)
        if container is None:
            raise ValueError("unknown container code in index payload")
        values = {}
        for field in _RECORD_FIELDS:
            values[field], pos = _read_uvarint(data, pos)
        records.append(
            {
                "id": record_id,
                "asset": name,
                "container": container,
                **values,
            }
        )
    if pos != len(data):
        raise ValueError("trailing bytes in index payload")
    return _assemble(records)
