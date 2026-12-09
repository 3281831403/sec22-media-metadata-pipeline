"""Intake for raw asset metadata lines.

A line has six ``|`` separated segments::

    name|container|width|height|kbps|ms

Intake is the trust boundary: the collector upstream is *not* assumed to have
cleaned anything, so every field is checked here and a bad line is dropped with
a short reason code instead of being admitted with a zero substituted for the
number that failed to parse.

Accepted shape:

* ``name`` matches ``[a-z][a-z0-9_-]{1,15}`` (2 to 16 characters, lower case)
* ``container`` strips to one of :data:`KINDS` (compared case-insensitively)
* numbers match ``-?[0-9]{1,7}`` and then
  ``width``/``height`` are even and inside 96..7680 / 96..4320,
  ``kbps`` is inside 100..120000 and ``ms`` inside 500..7200000

Each line is charged one unit for the split; that single unit covers both the
checks and the normalisation of its six segments.  A rejected line costs the
same, so intake cost tracks the batch and nothing else.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("mp4", "mkv", "mov", "webm")

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}")
_NUMBER = re.compile(r"-?[0-9]{1,7}")

# (field, low, high, must_be_even, reason_code_when_out_of_range)
_FIELDS = (
    ("width", 96, 7680, True, "bad_geometry"),
    ("height", 96, 4320, True, "bad_geometry"),
    ("kbps", 100, 120000, False, "bad_rate"),
    ("ms", 500, 7200000, False, "bad_duration"),
)


def clean_kind(kind):
    """Normalise a container spelling for display and comparison."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def _field(text, low, high, even, code):
    """Return ``(value, "")`` or ``(None, reason)`` for one numeric segment."""
    if not _NUMBER.fullmatch(text):
        return None, "bad_number"
    value = int(text)
    if even and value % 2:
        return None, code
    if not low <= value <= high:
        return None, code
    return value, ""


def check_line(line):
    """Return ``(record_without_id, "")`` or ``(None, reason_code)``."""
    parts = line.strip().split("|")
    if len(parts) != 6:
        return None, "bad_fields"
    name, kind, *numbers = parts
    if not _NAME.fullmatch(name):
        return None, "bad_name"
    kind = clean_kind(kind)
    if kind not in KINDS:
        return None, "bad_kind"
    values = {}
    for text, (field, low, high, even, code) in zip(numbers, _FIELDS):
        value, reason = _field(text, low, high, even, code)
        if reason:
            return None, reason
        values[field] = value
    return (
        {
            "asset": name,
            "container": kind,
            "width": values["width"],
            "height": values["height"],
            "kbps": values["kbps"],
            "ms": values["ms"],
        },
        "",
    )


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        payload, code = check_line(line)
        if payload is None:
            _bump(reasons, code)
            continue
        payload["id"] = len(records)
        records.append(payload)
    return records, reasons
