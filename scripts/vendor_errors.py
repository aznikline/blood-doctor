#!/usr/bin/env python3
"""Refresh the vendored error-code table from Blood's `skills/blood/references/errors.md`.

    python3 scripts/vendor_errors.py --ref v0.0.25
    python3 scripts/vendor_errors.py --ref v0.0.25 --md /path/to/errors.md --commit 427981f4

The first form downloads the table for a tag or branch of anomalyco/blood and resolves the
commit it points at. The second reads a local copy of the file from a checkout you already
have, labelled with the same ref and the commit it came from. Either way the result is
written to blood_doctor/data/errors.json.

Blood is MIT-licensed. The table is derived from its documentation, so the copyright notice
travels with it: see the `source` block in the JSON and NOTICE in the repository root.
"""
import argparse
import datetime
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TABLE = REPO / "blood_doctor" / "data" / "errors.json"
PROJECT = "anomalyco/blood"
DOC_PATH = "skills/blood/references/errors.md"
RAW_URL = f"https://raw.githubusercontent.com/{PROJECT}/{{ref}}/{DOC_PATH}"
BLOB_URL = f"https://github.com/{PROJECT}/blob/{{ref}}/{DOC_PATH}"
COPYRIGHT = "Copyright (c) 2026 Anomaly"


def split_row(line):
    """Split a markdown table row on the pipes that separate cells, leaving `code | spans` alone."""
    cells, current, in_code = [], [], False
    for char in line:
        if char == "`":
            in_code = not in_code
        if char == "|" and not in_code:
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    cells.append("".join(current).strip())
    return cells[1:-1]  # drop the empty cells before the first and after the last pipe


def parse_errors_md(markdown):
    """The table as {code: {"raised_when": ..., "fix": ...}}, in declaration order."""
    rows = {}
    saw_header = False
    for line in markdown.splitlines():
        if not line.startswith("|"):
            continue
        cells = split_row(line)
        if not saw_header:
            if [cell.lower() for cell in cells[:3]] != ["code", "raised when", "fix"]:
                raise ValueError(f"unexpected table header: {cells}")
            saw_header = True
            continue
        if set(cells[0]) <= set("-: "):
            continue  # the alignment row
        if len(cells) != 3 or not cells[0].startswith("`"):
            raise ValueError(f"unexpected table row: {line}")
        rows[cells[0].strip("`")] = {"raised_when": cells[1], "fix": cells[2]}
    if not rows:
        raise ValueError("no error-code table found")
    return rows


def resolve_commit(ref):
    """The commit a tag or branch name points at, or None when it cannot be determined."""
    try:
        listing = subprocess.run(
            ["git", "ls-remote", f"https://github.com/{PROJECT}.git", f"refs/tags/{ref}", f"refs/heads/{ref}"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    peeled = [line.split()[0] for line in listing.splitlines() if line.endswith("^{}")]
    straight = [line.split()[0] for line in listing.splitlines() if not line.endswith("^{}")]
    return (peeled or straight or [None])[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ref", required=True, help="tag or branch of anomalyco/blood the table comes from")
    parser.add_argument("--md", type=Path, help="a local copy of skills/blood/references/errors.md (downloads when absent)")
    parser.add_argument("--commit", help="the commit the table was taken from (required with --md)")
    args = parser.parse_args(argv)
    if args.md:
        if not args.commit:
            parser.error("--md needs --commit, so the table records where it came from")
        markdown = args.md.read_text(encoding="utf-8")
    else:
        try:
            with urllib.request.urlopen(RAW_URL.format(ref=args.ref), timeout=60) as response:
                markdown = response.read().decode("utf-8")
        except OSError as error:
            print(f"vendor_errors: cannot download {RAW_URL.format(ref=args.ref)}: {error}", file=sys.stderr)
            return 1
        args.commit = args.commit or resolve_commit(args.ref)
    try:
        rows = parse_errors_md(markdown)
    except ValueError as error:
        print(f"vendor_errors: {error}", file=sys.stderr)
        return 1
    table = {
        "source": {
            "project": PROJECT,
            "path": DOC_PATH,
            "ref": args.ref,
            "commit": args.commit,
            "url": BLOB_URL.format(ref=args.ref),
            "license": "MIT",
            "copyright": COPYRIGHT,
            "vendored": datetime.date.today().isoformat(),
        },
        "codes": rows,
    }
    TABLE.write_text(json.dumps(table, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"vendor_errors: wrote {len(rows)} codes from {PROJECT}@{args.ref} to {TABLE.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
