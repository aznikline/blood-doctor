"""The command line: argument parsing, exit statuses, and where output goes.

    blood-doctor check [PATH...] [--json] [--input FILE]   structure a check
    blood-doctor diff [--before FILE --after FILE] [--json] say what an edit changed
    blood-doctor gate --input FILE [--max N]               exit non-zero if the check failed
    blood-doctor explain CODE [--json]                     what an error code means

Exit statuses: 0 the check passed, 1 the check failed, 2 blood-doctor itself could not run
(bad usage, no blood binary, unreadable input). A command run with `--json` prints exactly one
JSON object on stdout, even when it fails with status 2 because the command line itself was
wrong: then the object is `{"ok": false, "error": {"code", "message"}}`.
"""

import argparse
import json
import os
import sys

from . import __version__, commands
from .failure import DoctorError, UsageError

EXIT_OK = 0
EXIT_TOOL_ERROR = 2
DEFAULT_TIMEOUT = 600.0


class _Parser(argparse.ArgumentParser):
    """argparse, except that a bad command line raises instead of exiting by itself."""

    def error(self, message):
        raise UsageError(self, message)


def build_parser():
    parser = _Parser(prog="blood-doctor", description="Structure, compare and gate on the diagnostics of `blood --json check`.")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    subcommands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)

    check = subcommands.add_parser("check", help="run `blood --json check` (or read a saved report) and structure its diagnostics")
    check.add_argument("paths", nargs="*", metavar="PATH", help="a file, directory or symbol for `blood check`; with none, the current project")
    _report_options(check)
    check.add_argument("--input", metavar="FILE", help="read this saved report instead of running blood (- for stdin)")
    check.set_defaults(func=commands.cmd_check)

    diff = subcommands.add_parser("diff", help="say which errors an edit introduced, resolved or left alone")
    diff.add_argument("paths", nargs="*", metavar="PATH", help="as for check; only when comparing with the saved baseline")
    _report_options(diff)
    diff.add_argument("--before", metavar="FILE", help="the report from before the edit (- for stdin)")
    diff.add_argument("--after", metavar="FILE", help="the report from after the edit (- for stdin)")
    diff.set_defaults(func=commands.cmd_diff)

    gate = subcommands.add_parser("gate", help="exit non-zero if a check report is not ok, printing what to fix first")
    gate.add_argument("--input", required=True, metavar="FILE", help="a check report to read (- for stdin)")
    gate.add_argument("--max", type=_positive_int, default=1, metavar="N", help="print this many diagnostics, most urgent first (default: 1)")
    gate.set_defaults(func=commands.cmd_gate)

    explain = subcommands.add_parser("explain", help="print what a Blood error code means and how to fix it")
    explain.add_argument("code", metavar="CODE", help="a Blood error code, such as type_mismatch")
    explain.add_argument("--json", action="store_true", help="print the entry as JSON")
    explain.set_defaults(func=commands.cmd_explain)
    return parser


def _report_options(parser):
    """`--blood`, `--timeout`, and the choice of output format.

    A report (`check`, `diff`) is JSON unless `--text` is given. `--json` is accepted anyway, so
    that the same command line works for every command.
    """
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="print the report as JSON (already the default)")
    output.add_argument("--text", action="store_true", help="print the report as text instead of JSON")
    parser.add_argument("--blood", metavar="BIN", help="the blood binary to run (default: $BLOOD_DOCTOR_BLOOD, then `blood` on PATH)")
    parser.add_argument("--timeout", type=_seconds, default=DEFAULT_TIMEOUT, metavar="SECONDS", help=f"give up on blood after this long (default: {DEFAULT_TIMEOUT:g})")


def _positive_int(value):
    try:
        number = int(value)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"{value!r} is not a positive whole number")
    return number


def _seconds(value):
    try:
        number = float(value)
    except ValueError:
        number = 0.0
    if not 0 < number < float("inf"):
        raise argparse.ArgumentTypeError(f"{value!r} is not a number of seconds greater than zero")
    return number


def _split_double_dash(argv):
    """Arguments for blood-doctor, and the arguments after `--` that are meant for blood itself."""
    if "--" in argv:
        at = argv.index("--")
        return argv[:at], argv[at + 1:]
    return argv, []


def main(argv: list[str] | None = None, stdout=None, stderr=None, stdin=None) -> int:
    """Run blood-doctor and return its exit status.

    The streams default to the process's own. A caller that passes its own (as the tests do)
    keeps full control of them: nothing below touches `sys.stdout` unless none was given.
    """
    owns_output = stdout is None
    out = _utf8(sys.stdout) if owns_output else stdout
    err = _utf8(sys.stderr) if stderr is None else stderr
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--version"]:
        out.write(f"blood-doctor {__version__}\n")
        return EXIT_OK

    args, head = None, argv
    try:
        head, blood_args = _split_double_dash(argv)
        args = build_parser().parse_args(head)
        args.blood_args = blood_args
        return args.func(args, out, err, stdin)
    except UsageError as error:
        if "--json" in head:  # a caller that asked for JSON gets JSON, whatever went wrong
            error_object = {"code": error.code, "message": error.message, "usage": error.usage}
            out.write(json.dumps({"ok": False, "error": error_object}, indent=2) + "\n")
        else:
            err.write(error.usage)
    except DoctorError as error:
        if getattr(args, "json", False):
            out.write(json.dumps({"ok": False, "error": error.to_dict()}, indent=2) + "\n")
        else:
            if error.code == "usage":
                err.write(build_parser().format_usage())
            err.write(f"blood-doctor: {error.message}\n")
    except BrokenPipeError:  # the reader went away, as with `| head`
        if owns_output:
            _discard_stdout()
    except SystemExit as error:  # only `--help` ends this way
        return error.code if isinstance(error.code, int) else EXIT_TOOL_ERROR
    return EXIT_TOOL_ERROR


def _utf8(stream):
    """Reconfigure a stream to UTF-8 when its locale chose something narrower."""
    encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
    if encoding != "utf8" and hasattr(stream, "reconfigure"):
        try:
            stream.reconfigure(encoding="utf-8")
        except (ValueError, OSError):  # a wrapped or detached stream keeps whatever it has
            pass
    return stream


def _discard_stdout():
    """Stop Python from reporting a second error when it flushes a broken pipe at exit."""
    if sys.stdout is not None:
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except (OSError, ValueError, AttributeError):
            pass


__all__ = ["build_parser", "main"]
