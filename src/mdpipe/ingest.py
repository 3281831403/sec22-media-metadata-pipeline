"""Strict intake for raw asset metadata lines.

A line is accepted only when every documented segment is present and valid:

* exactly six ``|``-separated segments;
* the asset name matches ``[a-z][a-z0-9_-]{1,15}``;
* the container spelling normalises (strip + lower-case) to one of the four
  known containers;
* the four numeric segments match the documented integer grammar and satisfy
  the field ranges (width/height must be even).

Every rejected line is counted exactly once under a short reason code so the
summary can explain the loss without dropping it silently.

Accounting: one abstract unit is charged for each raw line touched.  Validation
itself is constant work per segment and is not metered separately; the budget
contract is sized for O(lines) intake.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("mp4", "mkv", "mov", "webm")

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
NUMBER_PATTERN = re.compile(r"-?[0-9]{1,7}\Z")

# (field, low, high, must_be_even) -- mirrors the published field table.
NUMBER_FIELDS = (
    ("width", 96, 7680, True),
    ("height", 96, 4320, True),
    ("kbps", 100, 120000, False),
    ("ms", 500, 7200000, False),
)


def clean_kind(kind):
    """Normalise a container spelling for storage and display."""
    return kind.strip().lower()


def check_line(line):
    """Validate one raw line.

    Returns ``(record, "")`` with the record without its sequential id, or
    ``(None, reason_code)`` where ``reason_code`` is one of
    ``bad_fields``, ``bad_name``, ``bad_container``, ``bad_number``,
    ``odd_dimension``, ``out_of_range``.
    """
    parts = line.strip().split("|")
    if len(parts) != 6:
        return None, "bad_fields"
    name, kind_text, t_width, t_height, t_kbps, t_ms = parts

    if not NAME_PATTERN.match(name):
        return None, "bad_name"

    kind = clean_kind(kind_text)
    if kind not in KINDS:
        return None, "bad_container"

    values = {}
    for text, (field, low, high, even) in zip(
        (t_width, t_height, t_kbps, t_ms), NUMBER_FIELDS
    ):
        if not NUMBER_PATTERN.match(text):
            return None, "bad_number"
        value = int(text)
        if even and value % 2 != 0:
            return None, "odd_dimension"
        if not low <= value <= high:
            return None, "out_of_range"
        values[field] = value

    record = {"asset": name, "container": kind}
    record.update(values)
    return record, ""


def parse_lines(lines, meter=None):
    """Split and validate raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the
    number of lines dropped for it; ids are assigned in acceptance order
    starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        record, code = check_line(line)
        if record is None:
            reasons[code] = reasons.get(code, 0) + 1
            continue
        record["id"] = len(records)
        records.append(record)
    return records, reasons
