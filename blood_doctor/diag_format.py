"""Blood's compact rendered diagnostic strings, turned into structured data.

This is the only module that knows what a diagnostic string looks like. Every regular
expression lives here, so a change in Blood's output is a change in one file.

THE ASSUMED FORMAT
------------------
Checked against `blood 0.0.25`. fixtures/ holds real captures; tests/data/synthetic_diagnostics.json
holds hand-written examples of the fault kinds that are hard to trigger with a small program.

`blood --json check` returns one string per reported fault. A string is a headline followed,
when the fault has a source location, by one snippet for that location and zero or more
snippets for related locations:

    [STAGE] HEADLINE (ITEM) at FILE:LINE:COL (expr N)
      --> FILE:LINE:COL                     first snippet: where the fault is
       |
    12 |     source text
     at FILE:LINE:COL (expr N): NOTE        a related location, such as where a move happened
      --> FILE:LINE:COL
       |
    10 |     let sent = send(body)
      hint: HINT                            optional advice written for this exact expression

* `[STAGE]` is the compiler stage that reported the fault: load, sig, check, contract,
  expand, access, lower or solve.
* The headline names the fault kind and its detail. For a rejected definition it reads
  `rejected <code>: <message>`; the other kinds are `unsupported <feature>`, `unknown
  intrinsic <op>`, `missing definition <name>`, `needs callee <name>`, `malformed at byte
  <n>` and `dependency cycle`. A typed-hole message continues on indented lines.
* `(ITEM)` is the definition the fault belongs to, such as `billing.api.describe`; for a
  load fault it is the file path. A test block is a definition too, so its name can contain
  spaces and parentheses (`pkg.handles (odd) input`), as can a path. ` at FILE:LINE:COL` is
  the fault's own location. Both sit at the very end of the headline.
* A line starting with `-->` begins a snippet, whose first line is always its location.
  Only the first snippet locates the fault; later ones point at related places.
* Caret lines are stripped in this format and source lines are numbered, so a snippet is
  `-->`, a bare `|`, then `N | text` lines.

Three things make a naive parse wrong, and are the reason to keep this in one place:

1. Messages quote locations of their own. `duplicate_definition` says "(first declared at
   src/a.blood:3:1, duplicate at src/a.blood:7:1)", so only the last `at` in the headline
   is the fault's location.
2. An access fault carries a second `-->` for the cause (where the value was moved). The
   first one is still the fault's own position.
3. Item names contain colons (`pkg:pkg.module.function`), so they are not locations.

A string that does not match is returned unchanged with `parsed` False: never dropped, and
never allowed to crash a run. `report.summarize` counts those so a reader can tell when
Blood's format has moved on from this parser.

`code` is Blood's error code only for a rejected definition, which is nearly every fault. For
the other kinds it is the kind's own name (`unsupported`, `needs callee` and so on); those are
listed in `KIND_CODES` and have no entry in the error-code table.
"""

import re
from dataclasses import dataclass, replace

from . import error_table
from .failure import ReportError

# JSON integers are exact for every consumer only up to 2**53 - 1; past that it is not a position.
MAX_POSITION = 2**53 - 1
POSITION_DIGITS = len(str(MAX_POSITION))

# Fault kinds whose headline is not `rejected <code>`. blood-doctor reports them as `code`.
KIND_CODES = frozenset({"unsupported", "unknown_intrinsic", "missing_def", "needs_callee", "malformed", "cycle"})

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
STAGE = re.compile(r"^\[(?P<stage>[a-z][a-z0-9_]*)\] ", re.DOTALL)

# ` at FILE:LINE:COL (expr N)` at the very end of the headline. The file may not contain
# whitespace or parentheses, which is what keeps a location quoted inside a message from
# matching. A `needs callee` fault ends with one more `: <callee label>`.
_SITE = re.compile(r" at (?P<file>[^\s()]+):(?P<line>\d+):(?P<col>\d+)(?: \(expr \d+\))?$", re.DOTALL)
_SITE_WITH_LABEL = re.compile(
    r" at (?P<file>[^\s()]+):(?P<line>\d+):(?P<col>\d+)(?: \(expr \d+\))?(?:: [^()\n]*)?$", re.DOTALL
)
# Only a last resort, because a message could end in something that looks like a location: the
# same suffix, allowing a path with spaces in it.
_SITE_WITH_SPACES = re.compile(r" at (?P<file>.+?):(?P<line>\d+):(?P<col>\d+)(?: \(expr \d+\))?$", re.DOTALL)

# The first line that is not part of the headline.
_BODY_START = re.compile(r"^\s*--> |^  (?:hint|cause): ")
_SNIPPET_LOCATION = re.compile(r"^\s*--> (?P<file>.+?):(?P<line>\d+):(?P<col>\d+)$")
_HINT = re.compile(r"^  hint: ?(.*)$")

# A site Blood could not place in the file, printed between `rejected <code>` and the detail.
_UNRESOLVED_SITE = r"(?: at (?:\d+\.\.\d+|expression \d+))?"
_DETAIL = r"(?:: (?P<detail>.*))?$"

# (fault kind, headline pattern). `head` is the part of the message before the detail.
_KINDS = (
    ("rejected", re.compile(r"^rejected (?P<code>[a-z][a-z0-9_]*)" + _UNRESOLVED_SITE + _DETAIL, re.DOTALL)),
    ("unsupported", re.compile(r"^unsupported (?P<head>[a-z][a-z0-9_]*)(?: \(rule (?P<rule>\d+)\))?" + _DETAIL, re.DOTALL)),
    ("unknown_intrinsic", re.compile(r"^unknown intrinsic (?P<head>\S+)$", re.DOTALL)),
    ("missing_def", re.compile(r"^missing definition (?P<head>.*?)(?:; (?P<detail>.*))?$", re.DOTALL)),
    ("needs_callee", re.compile(r"^needs callee (?P<head>.*?)(?:: needs .*)?$", re.DOTALL)),
    ("malformed", re.compile(r"^malformed at byte (?P<head>\d+)$")),
    ("cycle", re.compile(r"^dependency cycle$")),
)
# A headline in a shape this parser does not know that still begins with a code from the table.
_FALLBACK = re.compile(r"^(?P<code>[a-z][a-z0-9_]*)" + _DETAIL, re.DOTALL)


@dataclass(frozen=True)
class Diagnostic:
    """One fault from a check report.

    `file`, `line` and `col` are None when the fault names no location. `code` is None when
    the string did not match the known format, in which case `parsed` is False and `message`
    holds the text. `fix` comes from the error-code table; `hint` is Blood's own, more
    specific advice when it gave one.
    """

    raw: str
    message: str = ""
    code: str | None = None
    file: str | None = None
    line: int | None = None
    col: int | None = None
    stage: str | None = None
    item: str | None = None
    hint: str | None = None
    fix: str | None = None
    parsed: bool = False

    def to_dict(self):
        return {
            "file": self.file,
            "line": self.line,
            "col": self.col,
            "code": self.code,
            "message": self.message,
            "fix": self.fix,
            "stage": self.stage,
            "item": self.item,
            "hint": self.hint,
            "raw": self.raw,
        }

    @classmethod
    def from_dict(cls, obj, where):
        """Build one from a diagnostic saved in a blood-doctor report, checking every field."""
        if not isinstance(obj, dict):
            raise ReportError(f"{where} must be an object, not {type(obj).__name__}")
        for field in ("code", "message"):
            if field not in obj:
                raise ReportError(f"{where} is missing {field}")
        if not isinstance(obj["message"], str):
            raise ReportError(f"{where}.message must be text")
        values = {"message": obj["message"]}
        for field in ("file", "code", "stage", "item", "hint", "fix"):
            value = obj.get(field)
            if value is not None and not isinstance(value, str):
                raise ReportError(f"{where}.{field} must be text or null")
            values[field] = value
        raw = obj.get("raw", "")
        if not isinstance(raw, str):
            raise ReportError(f"{where}.raw must be text")
        values["raw"] = raw
        for field in ("line", "col"):
            value = obj.get(field)
            if value is not None and (type(value) is not int or value < 0):
                raise ReportError(f"{where}.{field} must be a non-negative integer or null")
            values[field] = value
        parsed = obj.get("parsed", True)
        if not isinstance(parsed, bool):
            raise ReportError(f"{where}.parsed must be true or false")
        diag = cls(parsed=parsed, **values)
        # The table is the one source of fix advice, so a saved fix never outranks it.
        return replace(diag, fix=error_table.fix_for(diag.code)) if diag.code is not None else diag


def parse_diagnostic(text):
    """Structure one rendered diagnostic string. Never raises on a string."""
    clean = ANSI.sub("", text)
    stage_match = STAGE.match(clean)
    stage = stage_match.group("stage") if stage_match else None
    headline, body = _split_headline(clean[stage_match.end():] if stage_match else clean)

    site, head = _split_site(headline)
    item, rest = _split_item(head)
    kind = _parse_kind(rest.strip())  # stripped of the spaces that separated it from item and location
    if kind is None and item is not None:
        # Not a fault this parser knows: keep the whole headline as its message rather than
        # guess that its last words in parentheses are a definition.
        item, rest = None, head
    if site is None and body:
        site = _first_location(body[0])

    hints = [match.group(1) for match in map(_HINT.match, body) if match]
    line = _position(site, "line") if site else None
    return Diagnostic(
        raw=text,
        stage=stage,
        code=kind["code"] if kind else None,
        message=kind["message"] if kind else rest.strip(),
        file=site["file"] if site else None,
        line=line,
        col=_position(site, "col") if site and line is not None else None,
        item=item,
        hint="\n".join(hints) if hints else None,
        fix=error_table.fix_for(kind["code"]) if kind else None,
        parsed=kind is not None,
    )


def parse_diagnostics(entries):
    """Parse the `diagnostics` array of a report. Anything but a list of strings is refused."""
    if not isinstance(entries, (list, tuple)):
        raise ReportError(f"'diagnostics' must be a list of strings, not {type(entries).__name__}")
    for index, entry in enumerate(entries):
        if not isinstance(entry, str):
            raise ReportError(f"diagnostics[{index}] must be a string, not {type(entry).__name__}")
    return [parse_diagnostic(entry) for entry in entries]


def _split_headline(text):
    """The headline, and the lines after it. The first snippet or note line ends the headline."""
    lines = text.splitlines() or [""]  # splitlines, so a report saved with CRLF endings still parses
    for index, line in enumerate(lines[1:], start=1):
        if _BODY_START.match(line):
            return "\n".join(lines[:index]), lines[index:]
    return text, []


def _split_site(headline):
    """`(location or None, headline without its trailing location)`. Only the last `at` counts."""
    for pattern in (_SITE, _SITE_WITH_LABEL, _SITE_WITH_SPACES):
        match = pattern.search(headline)
        if match:
            return match.groupdict(), headline[: match.start()]
    return None, headline


def _split_item(headline):
    """`(item or None, headline without its trailing parenthesised item)`.

    The item is the last parenthesised group, matched by counting parentheses from the end so
    that a name containing parentheses is taken whole. Advice that ends in parentheses is not
    mistaken for it: a definition never contains a backtick.
    """
    if not headline.endswith(")"):
        return None, headline
    depth = 0
    for index in range(len(headline) - 1, -1, -1):
        if headline[index] == ")":
            depth += 1
        elif headline[index] == "(":
            depth -= 1
            if depth == 0:
                item = headline[index + 1 : -1]
                if item.strip() and "`" not in item and "\n" not in item:
                    return item, headline[:index]
    return None, headline


def _first_location(line):
    """The location a snippet's `-->` line names, or None if the line is not one."""
    match = _SNIPPET_LOCATION.match(line)
    return match.groupdict() if match else None


def _parse_kind(text):
    """`{"code", "message"}` for the headline of a known fault kind, or None."""
    for kind, pattern in _KINDS:
        match = pattern.match(text)
        if match is None:
            continue
        groups = match.groupdict()
        head, detail = groups.get("head") or "", groups.get("detail")
        if kind == "rejected":
            return {"code": groups["code"], "message": detail or ""}
        if kind == "malformed":
            head = f"at byte {head}"
        elif kind == "unsupported" and groups.get("rule"):
            head = f"{head} (rule {groups['rule']})"
        elif kind == "cycle":
            return {"code": kind, "message": match.group(0)}
        # Blood writes a missing-definition suggestion after `; ` and every other detail after `: `.
        joiner = "; " if kind == "missing_def" else ": "
        return {"code": kind, "message": head + joiner + detail if detail else head}
    match = _FALLBACK.match(text)
    if match and error_table.lookup(match.group("code")):
        return {"code": match.group("code"), "message": match.group("detail") or ""}
    return None


def _position(site, field):
    """A line or column number, or None when Blood wrote 0 (no position) or something absurd.

    The digits are counted before they are converted, because Python refuses to convert very
    long numbers and this function must never raise.
    """
    digits = site[field].lstrip("0")
    if not digits or len(digits) > POSITION_DIGITS:
        return None
    value = int(digits)
    return value if value <= MAX_POSITION else None
