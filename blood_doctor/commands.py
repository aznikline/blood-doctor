"""What each command does. Each returns an exit status: 0 ok, 1 the check failed, 2 blood-doctor could not run."""

import json
from dataclasses import replace
from datetime import UTC, datetime

from . import baseline, diag_format, differ, error_table, report, runner, text
from .failure import ToolError

EXIT_OK = 0
EXIT_FAILED = 1

NO_BASELINE = (
    "there is no saved baseline for this project yet, or none that can be read: the current check "
    "is now the baseline, so nothing is reported as introduced"
)
BASELINE_NOT_SAVED = "could not save the baseline: a later `diff` will have nothing to compare with"
CHECK_NOT_RUN = "the check did not run, so the saved baseline was left as it was"
NOT_CHECKED = "the check did not run, so nothing can be said about the edit until blood runs again"


def cmd_check(args, out, err, stdin):
    """Structure a check: one that blood runs now, or one saved in a file."""
    if args.input is not None:
        if args.paths or args.blood_args:
            raise ToolError("usage", "--input reads a saved report, so it cannot be combined with PATH arguments")
        found = report.load_report_file(args.input, stdin)
    else:
        found = _live_report(args)
    if args.text:
        out.write(text.check_text(found))
    else:
        _emit_json(out, report.report_to_dict(found))
    return EXIT_OK if found.ok else EXIT_FAILED


def cmd_diff(args, out, err, stdin):
    """Say what changed between two checks: two files, or the saved baseline and a check now."""
    if args.before is not None or args.after is not None:
        if args.before is None or args.after is None:
            raise ToolError("usage", "diff needs both --before and --after, or neither to compare with the saved baseline")
        if args.paths or args.blood_args:
            raise ToolError("usage", "--before and --after read saved reports, so they cannot be combined with PATH arguments")
        before = report.load_report_file(args.before, stdin)
        after = report.load_report_file(args.after, stdin)
        result, status = differ.diff_reports(before, after), "file"
    else:
        saved = baseline.load_baseline(baseline.project_key())
        after = _live_report(args)
        if not after.checked:
            result, status, before = differ.DiffResult.no_verdict(after), "not_checked", saved or after
        elif saved is None or not saved.checked:
            result, status, before = differ.DiffResult.nothing_was_known_before(after), "created", after
        else:
            result, status, before = differ.diff_reports(saved, after), "matched", saved
    info = {"status": status, "captured_at": before.captured_at, "blood_version": before.blood_version}
    if status == "file":
        info["path"] = args.before
    payload = dict(differ.diff_to_dict(result), baseline=info, warnings=_warnings(before, after, status))
    if args.text:
        out.write(text.diff_text(result, info))
        # The text for a check that did not run already quotes the refusal.
        shown = [warning for warning in payload["warnings"] if not (result.refusal and warning.startswith("blood refused"))]
        out.write("".join(f"warning: {warning}\n" for warning in shown))
    else:
        _emit_json(out, payload)
    return EXIT_OK if after.ok else EXIT_FAILED


def cmd_gate(args, out, err, stdin):
    """Fail when the check failed, and say what to fix first."""
    found = report.load_report_file(args.input, stdin)
    if found.ok:
        return EXIT_OK
    out.write(text.gate_block(found, args.max) + "\n")
    return EXIT_FAILED


def cmd_explain(args, out, err, stdin):
    """Print what an error code means and how to fix it."""
    code = args.code.strip()
    row = error_table.lookup(code)
    if args.json:
        _emit_json(
            out,
            {
                "code": code,
                "raised_when": row["raised_when"] if row else None,
                "fix": row["fix"] if row else None,
                "source": error_table.source(),
            },
        )
    elif row:
        out.write(f"{row['code']}\n  raised when: {row['raised_when']}\n  fix: {row['fix']}\n")
    else:
        err.write(f"blood-doctor: {_explain_unknown(code)}\n")
    return EXIT_OK if row else EXIT_FAILED


def _explain_unknown(code):
    if code in diag_format.KIND_CODES:
        return (
            f"{code!r} is a kind of fault Blood reports, not an error code, so it has no entry in the "
            "error-code table. The diagnostic's own message says what it refers to."
        )
    near = error_table.suggest(code)
    return f"unknown Blood error code {code!r}" + (f"; did you mean {near!r}?" if near else "")


def _live_report(args):
    """Run blood, read its report, and remember the report as this project's baseline.

    A report that is not the outcome of a check, such as a refusal to run, is never remembered:
    the baseline stays what the last real check found.
    """
    binary = runner.find_blood(args.blood)
    found = report.report_from_json_text(
        runner.run_blood_check(binary, args.paths, args.blood_args, args.timeout), "blood's output"
    )
    found = replace(
        found,
        blood_version=runner.blood_version(binary, args.timeout),
        captured_at=datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    )
    if not found.checked:
        return replace(found, warnings=(*found.warnings, CHECK_NOT_RUN))
    if not baseline.save_baseline(baseline.project_key(), found):
        return replace(found, warnings=(*found.warnings, BASELINE_NOT_SAVED))
    return found


def _warnings(before, after, status):
    warnings = list(after.warnings)
    if not after.checked:
        refusal = after.refusal
        if refusal:
            warnings.append(f"blood refused to run the check ({refusal.error}): {refusal.message}. {NOT_CHECKED}")
        else:
            warnings.append(f"the after report says ok: false but has no diagnostics and no error. {NOT_CHECKED}")
    elif not before.checked:
        warnings.append("the before report is not the outcome of a check, so nothing is reported as introduced or resolved")
    elif status == "created" and after.diagnostics:
        warnings.append(NO_BASELINE)
    if before.blood_version and after.blood_version and before.blood_version != after.blood_version:
        versions = sorted((before.blood_version, after.blood_version))
        warnings.append(f"the two reports come from different Blood versions ({versions[0]} and {versions[1]}): wording may differ")
    return warnings


def _emit_json(out, payload):
    out.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
