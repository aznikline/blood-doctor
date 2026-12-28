"""Comparing two check reports: what an edit introduced, resolved or left alone.

An error is "the same error" in two reports when its file, line, column, code and normalised
message are equal. That alone would raise false alarms, because an edit that inserts or
removes lines moves every error below it. So a diagnostic that no longer matches exactly is
then matched against the remaining ones with the same file, definition, code and normalised
message, preferring the smallest change of line: such a pair is one error that moved, and the
result says where it moved from.

The definition matters. Blood's messages rarely name it, so after one function is fixed its
caller can surface the very same words in the same file. That is a different error in a
different function, not the old one having moved.

A report that is not the outcome of a check says nothing about the edit. Blood refuses to run
at all, with no diagnostics, when for example there is no project; comparing that with an
earlier report would call every earlier error resolved. So when either side is not a check,
nothing is reported as introduced or resolved and the result says why.

Normalising a message removes only what a compiler numbers by position: expression ids
(`moved at expr 4`) and locations quoted inside the message. Two messages that differ in any
other way are two different errors.

Blood 0.0.25 reports one error per definition, so fixing that error lets the next one in the
same definition appear. That next error looks introduced, but nothing the agent did caused
it. When an introduced diagnostic belongs to the same definition as one that was just
resolved, the result flags it as `revealed`.
"""

import re
from dataclasses import dataclass

from . import priority
from .diag_format import Diagnostic
from .report import Refusal

_EXPR_ID = re.compile(r"\bexpr \d+\b")
_QUOTED_POSITION = re.compile(r"[\w.\-/\\]+:\d+:\d+\b")


def normalize_message(message):
    """A message with whitespace, expression ids and quoted positions made uniform."""
    text = _QUOTED_POSITION.sub("<position>", _EXPR_ID.sub("expr #", message))
    return " ".join(text.split())


@dataclass(frozen=True)
class Persisting:
    """One error present in both reports, as it reads in `after`."""

    after: Diagnostic
    before: Diagnostic
    moved_from: tuple[str | None, int | None, int | None] | None = None

    @property
    def moved(self):
        return self.moved_from is not None


@dataclass(frozen=True)
class DiffResult:
    ok: bool
    introduced: tuple[Diagnostic, ...]
    resolved: tuple[Diagnostic, ...]
    persisting: tuple[Persisting, ...]
    revealed: tuple[Diagnostic, ...] = ()
    refusal: Refusal | None = None

    @property
    def first_to_fix(self):
        """What to address first: the agent's own regression before anything older."""
        if self.introduced:
            return self.introduced[0]
        return priority.first_to_fix([entry.after for entry in self.persisting])

    @classmethod
    def no_verdict(cls, report):
        """The result when `report` is not the outcome of a check, so there is nothing to compare."""
        return cls(ok=False, introduced=(), resolved=(), persisting=(), refusal=report.refusal)

    @classmethod
    def nothing_was_known_before(cls, after):
        """The result for a first run, when there is no earlier report to compare with."""
        return cls(
            ok=after.ok,
            introduced=(),
            resolved=(),
            persisting=tuple(Persisting(after=diag, before=diag) for diag in after.diagnostics),
        )


def diff_reports(before, after):
    """Compare an earlier report with a later one. Neither is modified."""
    if not after.checked:
        return DiffResult.no_verdict(after)
    if not before.checked:
        return DiffResult.nothing_was_known_before(after)
    pending_after = list(after.diagnostics)
    unmatched_before, persisting = [], []

    for old in before.diagnostics:
        key = _exact(old)
        new = _take(pending_after, lambda diag, key=key: _exact(diag) == key)
        if new is None:
            unmatched_before.append(old)
        else:
            persisting.append(Persisting(after=new, before=old))

    still_before = []
    for key in dict.fromkeys(_loose(diag) for diag in unmatched_before):
        olds = [diag for diag in unmatched_before if _loose(diag) == key]
        news = _take_all(pending_after, lambda diag, key=key: _loose(diag) == key)
        pairs = _nearest(news, olds)
        paired = {id(old) for _, old in pairs}
        for new, old in pairs:
            moved_from = None if _position(old) == _position(new) else _position(old)
            persisting.append(Persisting(after=new, before=old, moved_from=moved_from))
        still_before.extend(diag for diag in olds if id(diag) not in paired)

    resolved = tuple(still_before)
    introduced = tuple(priority.sort_by_priority(pending_after))
    return DiffResult(
        ok=after.ok,
        introduced=introduced,
        resolved=resolved,
        persisting=tuple(_in_after_order(persisting, after)),
        revealed=_revealed(introduced, resolved),
    )


def diff_to_dict(result):
    """A result as blood-doctor outputs it. `introduced` is ranked, most urgent first.

    `first_to_fix` is the very entry it names in `introduced` or `persisting`, annotations
    included, so a reader never has to match it up by hand.
    """
    introduced, entries = [], {}
    for diag in result.introduced:
        entry = diag.to_dict()
        if diag in result.revealed:
            entry["revealed"] = True
        introduced.append(entry)
        entries[id(diag)] = entry
    persisting = []
    for persist in result.persisting:
        entry = persist.after.to_dict()
        if persist.moved:
            entry["moved_from"] = {"file": persist.before.file, "line": persist.before.line, "col": persist.before.col}
        persisting.append(entry)
        entries[id(persist.after)] = entry
    first = result.first_to_fix
    return {
        "ok": result.ok,
        "introduced": introduced,
        "resolved": [diag.to_dict() for diag in result.resolved],
        "persisting": persisting,
        "first_to_fix": entries.get(id(first)) if first else None,
        "refusal": result.refusal.to_dict() if result.refusal else None,
        "summary": {
            "introduced": len(result.introduced),
            "resolved": len(result.resolved),
            "persisting": len(result.persisting),
            "revealed": len(result.revealed),
            "moved": sum(1 for entry in result.persisting if entry.moved),
        },
    }


def _exact(diag):
    return (diag.file, diag.line, diag.col, diag.code, normalize_message(diag.message))


def _loose(diag):
    return (diag.file, diag.item, diag.code, normalize_message(diag.message))


def _position(diag):
    return (diag.file, diag.line, diag.col)


def _take(items, matches):
    """Remove and return the first item `matches` accepts, or None."""
    for index, item in enumerate(items):
        if matches(item):
            return items.pop(index)
    return None


def _take_all(items, matches):
    """Remove and return every item `matches` accepts, keeping their order."""
    taken = [item for item in items if matches(item)]
    for item in taken:
        items.remove(item)
    return taken


def _distance(new, old):
    return (abs((new.line or 0) - (old.line or 0)), abs((new.col or 0) - (old.col or 0)))


def _nearest(news, olds):
    """Pair two groups of otherwise identical diagnostics by the smallest change of position."""
    candidates = sorted((_distance(new, old), n, o) for n, new in enumerate(news) for o, old in enumerate(olds))
    used_news, used_olds, pairs = set(), set(), []
    for _, n, o in candidates:
        if n not in used_news and o not in used_olds:
            used_news.add(n)
            used_olds.add(o)
            pairs.append((news[n], olds[o]))
    return pairs


def _in_after_order(persisting, after):
    order = {id(diag): index for index, diag in enumerate(after.diagnostics)}
    return sorted(persisting, key=lambda entry: order.get(id(entry.after), len(order)))


def _revealed(introduced, resolved):
    """Introduced diagnostics that share a file and definition with one just resolved."""
    fixed = {(diag.file, diag.item) for diag in resolved if diag.item}
    return tuple(diag for diag in introduced if diag.item and (diag.file, diag.item) in fixed)
