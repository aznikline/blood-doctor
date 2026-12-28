"""Plain-text output: what `check` prints by default and what `gate` prints on failure.

Both are written to be read at a glance and pasted into a prompt unchanged: one numbered
entry per diagnostic, each saying where it is, what the compiler says about it and how to fix
it, with the most urgent entry first.
"""

from . import priority

INDENT = "    "
UNPARSED = "(unparsed)"


def where(diag):
    """` at FILE:LINE:COL`, ` in FILE`, or ` (no location)`."""
    if diag.line is not None:
        return f" at {diag.file}:{diag.line}" + (f":{diag.col}" if diag.col is not None else "")
    return f" in {diag.file}" if diag.file else " (no location)"


def one_liner(diag):
    """A diagnostic on one line: its code, position and the definition it belongs to."""
    return (diag.code or UNPARSED) + where(diag) + (f" in {diag.item}" if diag.item else "")


def diagnostic_lines(number, diag):
    """The lines of one entry: the one-liner, the message, then the compiler's hint and the fix."""
    lines = [f"[{number}] {one_liner(diag)}"]
    lines += _paragraph(diag.message)
    if diag.hint:
        first, *rest = diag.hint.split("\n")
        lines.append(f"{INDENT}hint: {first.strip()}")
        lines += [f"{INDENT}      {line.strip()}" for line in rest if line.strip()]
    if diag.fix:
        lines += _paragraph(diag.fix, "fix: ")
    return lines


def _paragraph(text, label=""):
    lines = text.split("\n")
    return [f"{INDENT}{label}{line.strip()}" for line in lines[:1] if line.strip()] + [
        f"{INDENT}{' ' * len(label)}{line.strip()}" for line in lines[1:] if line.strip()
    ]


def check_header(report):
    """One line saying how the check went and, if it failed, what to fix first."""
    who = report.blood_version or "blood"
    total = len(report.diagnostics)
    if report.ok:
        return f"{who}: check ok ({total} diagnostic(s))"
    if total:
        files = len({diag.file for diag in report.diagnostics if diag.file})
        first = one_liner(priority.first_to_fix(report.diagnostics))
        return f"{who}: check FAILED — {total} diagnostic(s) in {files} file(s); fix first: {first}"
    if report.refusal:
        return f"{who}: check REFUSED — {report.refusal.error}: {report.refusal.message}"
    return f"{who}: check FAILED — ok: false with no diagnostics and no error"


def check_text(report):
    """The default output of `check`: the header, then every diagnostic, most urgent first."""
    if report.ok:
        return check_header(report) + "\n"
    ranked = priority.sort_by_priority(report.diagnostics)
    entries = [line for number, diag in enumerate(ranked, start=1) for line in diagnostic_lines(number, diag)]
    return "\n".join([check_header(report), "", *entries]) + "\n" + _warnings(report)


def gate_block(report, max_shown):
    """What `gate` prints for a failed check. Empty when the check passed."""
    if report.ok:
        return ""
    total = len(report.diagnostics)
    if not total:
        if report.refusal:
            refusal = report.refusal
            return f"blood-doctor gate: FAILED — blood refused the check ({refusal.error})\n{refusal.message}"
        return "blood-doctor gate: FAILED — the report says ok: false but carries no diagnostics and no error"

    contradiction = next((warning for warning in report.warnings if warning.startswith("the report says ok: true")), None)
    if contradiction:
        header = f"blood-doctor gate: FAILED — {contradiction}"
    else:
        shown = min(max_shown, total)
        hidden = f"; showing {shown} (raise with --max)" if shown < total else ""
        header = f"blood-doctor gate: FAILED — {total} diagnostic(s){hidden}"
    ranked = priority.sort_by_priority(report.diagnostics)[:max_shown]
    entries = [line for number, diag in enumerate(ranked, start=1) for line in diagnostic_lines(number, diag)]
    return "\n".join([header, "", *entries]) + "\n" + _warnings(report, skip=contradiction)


def diff_text(result, baseline):
    """The text output of `diff`: what changed since the baseline, and what to fix first."""
    if not result.ok and not (result.introduced or result.resolved or result.persisting):
        # A failed check always has diagnostics, so an empty failed result means: no check ran.
        refusal = result.refusal
        why = f" ({refusal.error}): {refusal.message}" if refusal else ", and gave nothing to compare"
        return f"blood-doctor diff: blood did not run the check{why}. Nothing can be said about the edit.\n"
    counts = (len(result.introduced), len(result.resolved), len(result.persisting))
    captured = f" captured {baseline['captured_at']}" if baseline.get("captured_at") else ""
    lines = [f"blood-doctor diff against the baseline{captured or ' given'}: +{counts[0]} introduced, -{counts[1]} resolved, {counts[2]} persisting"]

    def entry(marker, diag, note=""):
        return f"  {marker} {one_liner(diag)}" + (f"   ({note})" if note else "")

    if result.introduced:
        lines.append("introduced:")
        lines += [entry("+", diag, "revealed: hidden behind an error just fixed" if diag in result.revealed else "") for diag in result.introduced]
    if result.resolved:
        lines.append("resolved:")
        lines += [entry("-", diag) for diag in result.resolved]
    if result.persisting:
        lines.append("persisting:")
        for persisting in result.persisting:
            note = ""
            if persisting.moved:
                note = f"moved from line {persisting.before.line}" if persisting.before.line is not None else "moved"
            lines.append(entry("=", persisting.after, note))
    if result.first_to_fix:
        lines.append(f"fix first: {one_liner(result.first_to_fix)}")
    return "\n".join(lines) + "\n"


def _warnings(report, skip=None):
    extra = [f"warning: {warning}" for warning in report.warnings if warning != skip]
    return "\n".join(["", *extra]) + "\n" if extra else ""
