"""Blood's error-code table: what each code means and how to fix it.

The table is vendored from `skills/blood/references/errors.md` in anomalyco/blood by
`scripts/vendor_errors.py`; blood-doctor never calls into the compiler to get it. The `source`
block in the data file records which commit it was taken from.

Blood's own advice for a diagnostic can be more specific than the table's one-line fix, because
it is written for the exact expression; blood-doctor passes that on separately as `hint`.
"""

import difflib
import json
from importlib.resources import files
from types import MappingProxyType

_DATA = files(__package__).joinpath("data", "errors.json")
with _DATA.open(encoding="utf-8") as _handle:
    _vendored = json.load(_handle)

SOURCE = MappingProxyType(_vendored["source"])
SOURCE_REF = SOURCE["ref"]
SOURCE_URL = SOURCE["url"]
_CODES = MappingProxyType(_vendored["codes"])


def all_codes():
    """Every code in the table, in Blood's declaration order."""
    return tuple(_CODES)


def lookup(code):
    """`{"code", "raised_when", "fix"}` for a code in the table, or None."""
    if not isinstance(code, str):
        return None
    code = code.strip()
    row = _CODES.get(code)
    if row is None:
        return None
    return {"code": code, "raised_when": row["raised_when"], "fix": row["fix"]}


def fix_for(code):
    """The table's fix advice for a code, or None when the code is not in the table."""
    row = lookup(code)
    return None if row is None else row["fix"]


def suggest(code, cutoff=0.8):
    """The table code closest to a spelling, or None when nothing is close enough."""
    if not isinstance(code, str):
        return None
    matches = difflib.get_close_matches(code.strip(), list(_CODES), n=1, cutoff=cutoff)
    return matches[0] if matches else None


def source():
    """Where the vendored table came from, as a plain dict for reports."""
    return {
        "project": SOURCE["project"],
        "ref": SOURCE_REF,
        "commit": SOURCE["commit"],
        "url": SOURCE_URL,
    }
