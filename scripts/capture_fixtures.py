#!/usr/bin/env python3
"""Regenerate the raw `blood --json check` captures in fixtures/ from fixtures/projects/.

    python3 scripts/capture_fixtures.py --blood /path/to/blood [--only NAME ...]

Each fixtures/projects/<name>/ directory is a tiny Blood package with deliberate mistakes (or a
deliberately broken one). The script copies the package to a temporary directory, runs
`<blood> --json check` there and writes stdout to fixtures/<name>.json`. Working on a copy keeps
whatever Blood writes during a check out of this repository.

Run this when a new Blood release changes what diagnostics look like, then review the diff:
it is the record of the format change. `--blood` defaults to $BLOOD_DOCTOR_BLOOD, then `blood`.
Blood's own settings, such as $BLOOD_CACHE_DIR, are passed through unchanged.

The temporary directory's path shows up inside Blood's refusal messages; it is replaced with
the placeholder `<project>` so a capture does not depend on where it was taken.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
PROJECTS = FIXTURES / "projects"
PLACEHOLDER = "<project>"
# Extra arguments for `blood check`, by fixture name. Everything else runs a plain check.
EXTRA_ARGUMENTS = {"refusal_unknown_flag": ["--no-such-flag"]}


def scrub_paths(text, directory):
    """Replace every spelling of `directory` in `text` with the placeholder."""
    spellings = {directory, os.path.realpath(directory)}
    for spelling in sorted(spellings, key=len, reverse=True):
        if spelling:
            text = text.replace(spelling, PLACEHOLDER)
    return text


def capture(blood, project, extra, timeout):
    """(stdout, exit status) of `blood --json check` run on a copy of `project`."""
    with tempfile.TemporaryDirectory(prefix="blood-doctor-capture-") as work:
        package = Path(work) / "project"
        shutil.copytree(project, package)
        result = subprocess.run(
            [blood, "--json", "check", *extra],
            cwd=package,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
        return scrub_paths(result.stdout, str(package)), result.returncode


def resolve_blood(name):
    if os.sep in name:
        return name if os.access(name, os.X_OK) else None
    return shutil.which(name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blood", default=os.environ.get("BLOOD_DOCTOR_BLOOD", "blood"), help="blood binary to run")
    parser.add_argument("--only", nargs="*", metavar="NAME", help="capture just these fixtures")
    parser.add_argument("--timeout", type=float, default=600.0, help="seconds to allow each check")
    args = parser.parse_args(argv)
    blood = resolve_blood(args.blood)
    if blood is None:
        print(f"capture_fixtures: cannot run blood binary {args.blood!r}; pass --blood /path/to/blood", file=sys.stderr)
        return 2
    names = args.only or sorted(path.name for path in PROJECTS.iterdir() if path.is_dir())
    unknown = [name for name in names if not (PROJECTS / name).is_dir()]
    if unknown:
        print(f"capture_fixtures: no such fixture project: {', '.join(unknown)}", file=sys.stderr)
        return 2
    failures = 0
    for name in names:
        try:
            stdout, status = capture(blood, PROJECTS / name, EXTRA_ARGUMENTS.get(name, []), args.timeout)
            report = json.loads(stdout)
        except (json.JSONDecodeError, subprocess.SubprocessError, OSError) as error:
            failures += 1
            print(f"capture_fixtures: {name}: blood did not print a JSON report ({error})", file=sys.stderr)
            continue
        (FIXTURES / f"{name}.json").write_text(stdout, encoding="utf-8")
        diagnostics = len(report.get("diagnostics") or [])
        print(f"{name}.json  exit {status}  ok={str(report.get('ok')).lower()}  diagnostics={diagnostics}")
    version = subprocess.run([blood, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    print(f"captured with: {version.stdout.strip() or args.blood}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
