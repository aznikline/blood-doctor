"""Check reports: what `blood --json check` returns, and what blood-doctor makes of it.

A report is `{"ok": bool, "diagnostics": [...]}` plus whatever else Blood adds (route, hashes,
counters). blood-doctor reads only those two keys and ignores the rest, because the rest
changes from run to run. Blood also answers with a refusal instead of a report when it cannot
even start: `{"ok": false, "error": "no_project", "message": "..."}`, with no diagnostics.

Both shapes are accepted, and so is a report blood-doctor wrote itself, so the output of
`check --json` can be fed to `diff` and `gate`. The loading rules fail towards caution:

* a report that is not a JSON object, or has no true/false `ok`, is an error (exit status 2);
* `ok: true` next to a list of diagnostics, or `ok: false` next to nothing at all, is a
  contradiction; it is treated as a failed check and said so in `warnings`.
"""

import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import priority
from .diag_format import Diagnostic, parse_diagnostic
from .failure import ReportError

UNPARSED_KEY = "(unparsed)"
UNLOCATED_KEY = "(unlocated)"


@dataclass(frozen=True)
class Refusal:
    """Why Blood could not run the check at all, in Blood's own words."""

    error: str
    message: str = ""

    def to_dict(self):
        return {"error": self.error, "message": self.message}


@dataclass(frozen=True)
class CheckReport:
    """One check, as blood-doctor sees it. `diagnostics` keeps Blood's (source) order."""

    ok: bool
    diagnostics: tuple[Diagnostic, ...] = ()
    refusal: Refusal | None = None
    blood_version: str | None = None
    captured_at: str | None = None
    warnings: tuple[str, ...] = ()

    @property
    def checked(self):
        """True when Blood ran the check and said something: it did not refuse, and the report
        is not the contradiction of `ok: false` with nothing in it."""
        return self.refusal is None and (self.ok or bool(self.diagnostics))


def report_from_json_text(text, where="the input"):
    """Parse JSON text and load the report in it."""
    text = text.lstrip("\ufeff")  # a byte-order mark, as Windows shells add, is not part of the JSON
    try:
        obj = json.loads(text)
    except ValueError as error:
        raise ReportError(f"{where} is not a valid check report: {error}") from None
    return report_from_raw(obj, where)


def report_from_raw(obj, where="the report"):
    """Load a report from an already-parsed JSON value."""
    if not isinstance(obj, dict):
        raise ReportError(f"{where} must be a JSON object holding a check report, not {type(obj).__name__}")
    if not isinstance(obj.get("ok"), bool):
        raise ReportError(f"{where} has no 'ok' field holding true or false")
    refusal = _refusal(obj, where)
    diagnostics = tuple(_diagnostic(entry, index, where) for index, entry in enumerate(_entries(obj, where)))

    ok, warnings = obj["ok"], []
    if ok and diagnostics:
        ok = False
        warnings.append(f"the report says ok: true but lists {len(diagnostics)} diagnostic(s); treating it as a failed check")
    if not ok and not diagnostics and refusal is None:
        warnings.append("the report says ok: false but carries no diagnostics and no error")
    unparsed = sum(1 for diag in diagnostics if not diag.parsed)
    if unparsed:
        warnings.append(
            f"{unparsed} diagnostic(s) did not match the known format: Blood's output may have changed "
            "(their text is kept in `raw`)"
        )
    return CheckReport(
        ok=ok,
        diagnostics=diagnostics,
        refusal=refusal,
        blood_version=_optional_text(obj, "blood_version", where),
        captured_at=_optional_text(obj, "captured_at", where),
        warnings=tuple(warnings),
    )


def report_to_dict(report):
    """A report as blood-doctor outputs it: what was read, plus `first_to_fix` and a `summary`."""
    first = priority.first_to_fix(report.diagnostics)
    return {
        "ok": report.ok,
        "diagnostics": [diag.to_dict() for diag in report.diagnostics],
        "first_to_fix": first.to_dict() if first else None,
        "summary": summarize(report.diagnostics),
        "refusal": report.refusal.to_dict() if report.refusal else None,
        "blood_version": report.blood_version,
        "captured_at": report.captured_at,
        "warnings": list(report.warnings),
    }


def summarize(diagnostics):
    """Counts by code and by file, largest first and then alphabetical. Unknown values are named."""
    return {
        "total": len(diagnostics),
        "by_code": _ranked(Counter(diag.code or UNPARSED_KEY for diag in diagnostics)),
        "by_file": _ranked(Counter(diag.file or UNLOCATED_KEY for diag in diagnostics)),
        "unparsed": sum(1 for diag in diagnostics if not diag.parsed),
    }


def load_report_file(path, stdin=None):
    """Load the report in a file, or in `stdin` (defaulting to the real one) when `path` is `-`."""
    if path == "-":
        text = (sys.stdin if stdin is None else stdin).read()
        return report_from_json_text(text, "stdin")
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise ReportError(f"cannot read '{path}': {error.strerror or error}", code="unreadable_input") from None
    try:
        text = data.decode("utf-8-sig")  # a byte-order mark, as Windows shells add, is not an error
    except UnicodeDecodeError:
        raise ReportError(f"cannot read '{path}': it is not UTF-8 text", code="unreadable_input") from None
    return report_from_json_text(text, f"'{path}'")


def _entries(obj, where):
    entries = obj.get("diagnostics", [])
    if entries is None or not isinstance(entries, (list, tuple)):
        raise ReportError(f"{where}: 'diagnostics' must be a list, not {type(entries).__name__}")
    return entries


def _diagnostic(entry, index, where):
    if isinstance(entry, str):
        return parse_diagnostic(entry)
    return Diagnostic.from_dict(entry, f"{where}: diagnostics[{index}]")


def _refusal(obj, where):
    error = obj.get("error")
    if error is None:
        return None
    if isinstance(error, dict):  # blood-doctor's own `--json` error output, which is not a report
        code, message = error.get("code", "error"), error.get("message", "")
        raise ReportError(f"{where} holds a blood-doctor error, not a check report: {code}: {message}")
    if not isinstance(error, str):
        raise ReportError(f"{where}: 'error' must be text")
    message = obj.get("message", "")
    if not isinstance(message, str):
        raise ReportError(f"{where}: 'message' must be text")
    return Refusal(error=error, message=message)


def _optional_text(obj, field, where):
    value = obj.get(field)
    if value is not None and not isinstance(value, str):
        raise ReportError(f"{where}: '{field}' must be text or null")
    return value


def _ranked(counter):
    return dict(sorted(counter.items(), key=lambda item: (-item[1], item[0])))
