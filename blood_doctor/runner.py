"""Running `blood --json check` and reading what it prints.

blood-doctor treats the compiler as a black box: it starts `blood` with the same arguments the
documentation gives, in the current directory, and reads stdout. It never imports Blood or
links against it. The report on stdout is what counts, not the exit status: Blood exits 1 for
a failed check, which is a normal result here.
"""

import json
import os
import shutil
import subprocess

from .failure import ToolError

DOCUMENTED_EXIT_STATUSES = (0, 1, 2)  # ok, check failed, usage error
STDERR_TAIL = 500
VERSION_TIMEOUT = 30.0


def find_blood(explicit=None):
    """The blood binary to run: a path, or a name to look up on PATH. Raises if there is none."""
    name = explicit or os.environ.get("BLOOD_DOCTOR_BLOOD") or "blood"
    found = name if (os.sep in name or "/" in name) and _executable(name) else shutil.which(name)
    if found is None:
        raise ToolError(
            "blood_not_found",
            f"cannot find the Blood compiler {name!r}. Install it from https://blood-lang.org "
            "(https://github.com/anomalyco/blood), or name the binary with --blood or $BLOOD_DOCTOR_BLOOD.",
        )
    return found


def run_blood_check(binary, paths, extra, timeout):
    """Stdout of `blood --json check [PATH...] [extra...]`, run in the current directory."""
    return _report([binary, "--json", "check", *paths, *extra], timeout, what="blood --json check")


def blood_version(binary, timeout):
    """What `blood --version` prints, or None when it could not be run."""
    try:
        result = _run([binary, "--version"], min(VERSION_TIMEOUT, timeout), what="blood --version")
    except ToolError:
        return None
    return result.stdout.strip() or None


def _report(argv, timeout, what):
    result = _run(argv, timeout, what)
    try:
        json.loads(result.stdout)
    except ValueError:
        if result.returncode in DOCUMENTED_EXIT_STATUSES:
            raise ToolError(
                "blood_bad_output",
                f"{what} did not print a JSON report (exit status {result.returncode}): "
                f"{_tail(result.stdout) or _tail(result.stderr) or 'no output at all'}",
            ) from None
        raise ToolError(
            "blood_failed",
            f"blood exited with {_status(result.returncode)} and did not print a JSON report: "
            f"{_tail(result.stderr) or 'no output on stderr'}",
        ) from None
    return result.stdout


def _run(argv, timeout, what):
    try:
        return subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,  # nothing blood-doctor runs may stop for a prompt
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise ToolError("blood_timeout", f"{what} did not finish within {timeout:g} seconds (see --timeout)") from None
    except OSError as error:
        raise ToolError("blood_failed", f"could not run {argv[0]!r}: {error.strerror or error}") from None


def _executable(path):
    return os.path.isfile(path) and os.access(path, os.X_OK)


def _status(returncode):
    return f"signal {-returncode}" if returncode < 0 else f"status {returncode}"


def _tail(text):
    """The end of a compiler message, on one line: enough to recognise, not enough to flood."""
    return " ".join(text[-STDERR_TAIL:].split())
