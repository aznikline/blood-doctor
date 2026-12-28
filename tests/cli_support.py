"""Helpers for driving the command line in-process."""
import io
import json

from blood_doctor import cli


def run(args, stdin=""):
    """Run blood-doctor with `args`; returns (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(args), stdout=out, stderr=err, stdin=io.StringIO(stdin))
    return code, out.getvalue(), err.getvalue()


def run_json(args, stdin=""):
    """Run blood-doctor and parse stdout as exactly one JSON object; returns (exit code, object)."""
    code, out, err = run(args, stdin)
    try:
        obj, end = json.JSONDecoder().raw_decode(out)
    except ValueError:
        raise AssertionError(f"stdout is not JSON: {out!r}\nstderr: {err}") from None
    if out[end:].strip():
        raise AssertionError(f"stdout has text after the JSON object: {out!r}")
    return code, obj
