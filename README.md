# blood-doctor

[![CI](https://github.com/aznikline/blood-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/aznikline/blood-doctor/actions/workflows/ci.yml)

A diagnostic loop companion for coding agents working with [Blood](https://github.com/anomalyco/blood).

`blood --json check` reports its diagnostics as rendered strings. A coding agent can run it, but
then has to read prose to learn which file and line an error is in, which error an edit just
introduced, and what to fix first. blood-doctor answers those three questions from that same
output:

| Command | Answers |
|---|---|
| `blood-doctor check` | Where is each error, what code is it, and how is it fixed? |
| `blood-doctor diff` | Which errors did the last edit introduce, resolve or leave alone? |
| `blood-doctor gate` | Is the project clean yet? If not, what should be fixed first? |
| `blood-doctor explain` | What does an error code mean? |

> **Blood is pre-alpha, and the format of its diagnostics may change between releases.**
> blood-doctor is a parsing and workflow layer: it is not a compiler, and it is no guarantee
> that code is correct. It never decides whether Blood code is right; it only makes Blood's own
> verdicts easier to act on. See [Blood version compatibility](#blood-version-compatibility).

## What it is, and what it is not

**It is**

- a parser for the diagnostic strings of `blood --json check`, kept in one module;
- a diff of two check reports that survives line numbers moving;
- an ordering of errors by how likely each is to unblock the others;
- a gate for scripts, hooks and agents, with exit status 0 or 1;
- a copy of Blood's error-code table, for looking up a fix by code.

**It is not**

- a compiler or checker. All verdicts come from `blood`, which blood-doctor runs as a separate
  program and never imports;
- a way to learn Blood. That is what Blood's own `skills/blood/SKILL.md` is for;
- a translator from other languages;
- a proof that an error was caused by an edit. `diff` compares reports; see
  [what `diff` can and cannot tell](#diff) for the cases it handles and the one it cannot.

## Requirements

- Python 3.11 or newer. blood-doctor has no Python dependencies.
- The Blood compiler, installed from [blood-lang.org](https://blood-lang.org) and on `PATH` as
  `blood`. Name a different binary with `--blood` or `$BLOOD_DOCTOR_BLOOD`.

## Install

Install it from PyPI with [pipx](https://pipx.pypa.io) (recommended) or `pip`:

```sh
pipx install blood-doctor
```

To use the version on `main` instead:

```sh
pipx install git+https://github.com/aznikline/blood-doctor
```

Or run it without installing, from a checkout:

```sh
python3 -m blood_doctor --help
```

## Usage

Run the commands inside a Blood project, that is, a directory with a `package.blood` or a
`workspace.blood`. The examples below use the real reports in [`fixtures/`](fixtures/).

### `blood-doctor check`: structure a check

```sh
blood-doctor check                      # a JSON report: what is wrong, and where
blood-doctor check --text               # the same as text, most urgent error first
blood-doctor check src/api.blood        # limit the check, as `blood check` does
blood-doctor check --input report.json  # structure a report saved earlier
```

Without `--input`, blood-doctor runs `blood --json check` in the current directory. Anything
after a `--` is passed to Blood unchanged, for flags blood-doctor does not model:

```sh
blood-doctor check -- --all-errors --db /tmp/blood-db
```

The output is one JSON object. `--json` asks for it explicitly; every command accepts it:

```json
{
  "ok": false,
  "diagnostics": [
    {
      "file": "src/api.blood",
      "line": 4,
      "col": 18,
      "code": "unhandled_failure",
      "message": "`billing.store.find` raises `std.NotFound`, which is not handled here — write `try ...`, or handle them with `catch`",
      "fix": "catch it, or add it to `fails`",
      "stage": "check",
      "item": "billing.api.describe",
      "hint": "propagate it with `expr?` (adding `fails { std.NotFound }` to the signature), …",
      "raw": "[check] rejected unhandled_failure: … (billing.api.describe) at src/api.blood:4:18 (expr 1)\n …"
    }
  ],
  "first_to_fix": { "file": "src/api.blood", "line": 4, "col": 18, "code": "unhandled_failure", "…": "…" },
  "summary": {
    "total": 4,
    "by_code": { "service_wiring": 1, "type_mismatch": 1, "unhandled_failure": 1, "use_after_move": 1 },
    "by_file": { "src/api.blood": 2, "src/accounts.blood": 1, "src/notify.blood": 1 },
    "unparsed": 0
  },
  "refusal": null,
  "blood_version": "blood 0.0.25 (store vintage #e480e909)",
  "captured_at": "2026-12-28T06:04:20Z",
  "warnings": []
}
```

`diagnostics` keeps Blood's own order. `fix` is looked up in Blood's error-code table and is
`null` for a code the table does not have. `hint` is advice Blood wrote for this exact
expression, when it gave one. [Output reference](#output-reference) lists every field.

### `blood-doctor diff`: what an edit changed<a id="diff"></a>

```sh
blood-doctor diff                                                    # compare with the last check
blood-doctor diff --before before.json --after after.json            # compare two saved reports
blood-doctor diff --before before.json --after after.json --text     # readable, for humans
```

The output is JSON:

```json
{
  "ok": false,
  "introduced": [
    { "file": "src/main.blood", "line": 9, "col": 22, "code": "type_mismatch", "…": "…", "item": "ledger.describe", "revealed": true },
    { "file": "src/main.blood", "line": 14, "col": 22, "code": "type_mismatch", "…": "…", "item": "ledger.banner" }
  ],
  "resolved": [
    { "file": "src/ledger.blood", "line": 17, "col": 5, "code": "type_mismatch", "…": "…" },
    { "file": "src/main.blood", "line": 8, "col": 15, "code": "unhandled_failure", "…": "…" }
  ],
  "persisting": [
    { "file": "src/main.blood", "line": 19, "col": 5, "code": "service_wiring", "…": "…", "item": "ledger.announce", "moved_from": { "file": "src/main.blood", "line": 14, "col": 5 } }
  ],
  "first_to_fix": { "…": "the first entry of `introduced`, when there is one" },
  "summary": { "introduced": 2, "resolved": 2, "persisting": 1, "revealed": 1, "moved": 1 },
  "refusal": null
}
```

This is a real edit: two errors were fixed, one line was inserted above a third, and a new
function was added with an error of its own. The report says so:

- **An error that only moved is not new.** `service_wiring` was at line 14 and is now at line 19.
  Matching on line numbers alone would call the old one resolved and the new one introduced.
  `diff` matches on file, definition, code and message first, and reports where it moved from.
- **An error revealed by a fix is marked `revealed`.** Blood 0.0.25 reports one error per
  definition, so the `type_mismatch` on line 9 was hidden behind the `unhandled_failure` that
  the edit fixed. It is listed under `introduced`, because it was not in the earlier report,
  but the edit did not cause it.
- **The same message in another function is another error.** Fixing a function lets its callers
  be checked, and a caller can report the very same words in the same file. `diff` treats that
  as one error resolved and a different one introduced.

`diff` cannot see why an error appeared. An `introduced` entry without `revealed` is normally
something the edit caused, but it can also be an error in a caller that Blood had not checked
before. Either way it needs fixing, and `first_to_fix` is the place to start: the most urgent
`introduced` error, or if there are none, the most urgent error that persists.

**A check that did not run is not a clean result.** Blood refuses to run, and prints an error
instead of a report, when for example `package.blood` cannot be read, which an edit can cause.
`diff` then reports nothing as introduced or resolved, sets `refusal` to Blood's error, and
leaves the saved baseline as it was. The next real check is still compared with the last one,
so a momentary refusal never shows up as errors resolved or as errors newly introduced.

**The saved baseline.** `blood-doctor diff` with no files compares a fresh check against the
last report blood-doctor saw in the project, so an agent needs no temporary files:

```sh
blood-doctor diff      # after every edit
```

Each live `check` and `diff` replaces that baseline. The first run in a project has nothing to
compare with: it records the baseline, reports nothing as introduced, and says so in
`warnings`. Run `blood-doctor check` after switching branches or pulling, to record a fresh
baseline before the next edit. Baselines are kept outside the project, one per project, in
`$BLOOD_DOCTOR_STATE_DIR`, `$XDG_CACHE_HOME/blood-doctor` or `~/.cache/blood-doctor`.

### `blood-doctor gate`: fail until the project is clean

```sh
blood-doctor check --json > report.json
blood-doctor gate --input report.json
```

The exit status is 0 when `ok` is true and 1 otherwise. On failure it prints plain text, ready
to paste into a prompt:

```text
blood-doctor gate: FAILED — 4 diagnostic(s); showing 1 (raise with --max)

[1] unhandled_failure at src/api.blood:4:18 in billing.api.describe
    `billing.store.find` raises `std.NotFound`, which is not handled here — write `try ...`, or handle them with `catch`
    hint: propagate it with `expr?` (adding `fails { std.NotFound }` to the signature), or handle it here: …
    fix: catch it, or add it to `fails`
```

`--max N` prints the N most urgent diagnostics instead of the first one. `--input -` reads the
report from standard input, so one pipeline is enough:

```sh
blood-doctor check --json | blood-doctor gate --input - --max 3
```

### `blood-doctor explain`: look up an error code

```console
$ blood-doctor explain type_mismatch
type_mismatch
  raised when: two types in one place disagree
  fix: make both sides one type, and give a literal a typed slot
```

An unknown code exits with status 1 and names the closest code it knows. `--json` prints the
entry as JSON. The table comes from Blood's `skills/blood/references/errors.md`; see
[NOTICE](NOTICE).

## What "fix first" means

`first_to_fix` is one diagnostic, chosen by an ordering heuristic. It cannot see which error
caused which, so it ranks by what tends to unblock the rest:

1. **A blocked caller comes last.** A `needs callee` fault means the error is in another
   definition, which must be fixed first.
2. **A fault that hides other faults comes first.** Anything reported while a file is loaded
   comes before everything, because a file that does not parse hides every other error in it.
   Next come faults that leave a name, call, member or literal unresolved, or whose fix changes
   a definition's signature: `unhandled_failure` and `service_wiring` are the common ones.
3. **Otherwise, the earliest by file, then line, then column.** Faults with no location go last.

When several errors are equal on all of that, they keep Blood's order.

## Exit codes and error codes

| Exit status | Meaning |
|---|---|
| 0 | The check passed. |
| 1 | The check failed, or `explain` was given an unknown code. |
| 2 | blood-doctor itself could not run: a bad command line, no `blood` binary, an unreadable report, a timeout. |

With `--json`, a command that exits with status 2 still prints one JSON object, so a reader
never has to parse error prose, not even for a wrong command line:
`{"ok": false, "error": {"code": "blood_not_found", "message": "…"}}`.

| `error.code` | When |
|---|---|
| `usage` | The command line was wrong. |
| `blood_not_found` | There is no `blood` binary to run. |
| `blood_failed` | Blood exited abnormally without printing a report. |
| `blood_bad_output` | Blood printed something that is not a JSON report. |
| `blood_timeout` | Blood did not finish within `--timeout` seconds (default 600). |
| `unreadable_input` | A report file could not be read. |
| `invalid_report` | A report is not JSON, or has no true-or-false `ok`. |

A report that contradicts itself fails towards caution: `ok: true` next to a list of
diagnostics, or `ok: false` next to nothing at all, both count as a failed check and are
explained in `warnings`. The second kind says nothing about the project's errors, so `diff`
treats it like a refusal: nothing is reported as introduced or resolved.

## Blood version compatibility

Blood is pre-alpha and changes often. Its diagnostic format has changed within a single day
during this tool's development, so assume it will change again.

**What is verified.** The parser was written against `blood 0.0.25` (store vintage `#e480e909`)
on macOS with Apple Silicon. Every file in `fixtures/` is that compiler's unmodified output for
the small project of the same name under `fixtures/projects/`. The vendored error table is taken
from the `v0.0.25` tag of the Blood repository and has 92 codes. Other Blood versions, and
other operating systems, have not been tested.

**How you will notice a change.** A diagnostic blood-doctor cannot read is never dropped. It
keeps its full text in `raw`, its `code` is `null`, and the report says so:

- `summary.unparsed` counts them,
- `warnings` carries a message beginning `N diagnostic(s) did not match the known format`,
- and `check` prints that warning in its text output.

When that count is not zero, trust `raw` over the other fields until the parser is updated.

**Two things Blood 0.0.25 does that shape the reports:**

- It reports one error per definition and stage. The others in that definition appear only
  after the first is fixed, which is why `diff` has the `revealed` marker.
- It lists root causes, not their consequences. A definition that calls a rejected function is
  not reported until that function is fixed, so fixing one error can make a new one appear in
  its callers.

**When a new Blood release changes the format:**

1. Install the release and regenerate the fixtures from a checkout of this repository:

   ```sh
   python3 scripts/capture_fixtures.py --blood /path/to/blood
   ```

   The script runs `blood --json check` on each project under `fixtures/projects/` and rewrites
   `fixtures/*.json`. The resulting `git diff` shows exactly what changed.
2. Update the parser in `blood_doctor/diag_format.py`, whose docstring describes the format it
   expects, until `python -m pytest` passes and no fixture has an unparsed diagnostic. The
   tests state the expected parse of every fixture, so they fail wherever the output moved.
3. Refresh the error-code table from the same release:

   ```sh
   python3 scripts/vendor_errors.py --ref v0.0.26
   ```

Please send these changes as a pull request; see [CONTRIBUTING.md](CONTRIBUTING.md).

## How this fits the agent loop

blood-doctor is built for the loop an agent runs after each edit to a Blood file: check, locate,
fix. It removes three points of friction in that loop.

1. **Locating without reading prose.** `blood --json check` gives strings. `check` gives
   `file`, `line` and `col` to open, `code` to look up, and two levels of advice: Blood's own
   `hint` for this exact expression, and the general `fix` for the code.
2. **Knowing what the edit did.** After an edit the question is not "what is wrong", which may
   be a long-standing list, but "what did I just change". `diff` answers that, and does not
   mistake an error that moved for one that appeared.
3. **Knowing where to start, and when to stop.** `first_to_fix` names one error. `gate` turns
   the check into an exit status for the end of the task.

An agent that adopts it needs three lines in its instructions:

```sh
blood-doctor diff            # after each edit: fix first_to_fix, then repeat
blood-doctor gate --input <(blood-doctor check --json)   # before finishing: must exit 0
blood-doctor explain CODE    # when a code is unclear
```

[AGENTS.md](AGENTS.md) has the version to copy into a project. Blood's own skill,
`skills/blood/SKILL.md` in the Blood repository, remains the place to learn the language.

## Output reference

Each diagnostic in `check` and `diff` has these fields:

| Field | Meaning |
|---|---|
| `file`, `line`, `col` | Where the fault is, as Blood reports it. `null` when it names no location. |
| `code` | Blood's error code, such as `type_mismatch`. For the few faults that are not a rejected definition it is the kind of fault instead: `unsupported`, `needs_callee`, `missing_def`, `malformed`, `cycle` or `unknown_intrinsic`. `null` when the string could not be parsed. |
| `message` | What Blood says about it, without the code prefix, the definition or the location. |
| `fix` | How to fix the code in general, from Blood's error-code table. `null` for a code with no entry there, which includes the kinds of fault above. |
| `hint` | Advice Blood wrote for this exact expression, when it gave any. |
| `stage` | The compiler stage that reported the fault: `load`, `sig`, `check`, `contract`, `expand`, `access`, `lower` or `solve`. |
| `item` | The definition the fault belongs to, such as `billing.api.describe`. A test block is a definition too, and its name may contain spaces. |
| `raw` | The diagnostic exactly as Blood printed it, with its source snippet. |

`diff` adds `revealed: true` to an introduced error that was hidden behind one just fixed, and
`moved_from` to an error whose position changed. Its `refusal` field holds Blood's error when
the later report is a refusal, and is `null` otherwise.

Reports written by `check` can be fed back in: `diff --before`, `diff --after` and
`gate --input` all read either a report from Blood or one from blood-doctor.

## Development

```sh
python -m pytest            # or: python -m unittest, which needs nothing but Python
python -m pytest tests/test_diag_format.py
```

The suite needs no Blood installation: it runs the command line against a stand-in binary and
checks the parser against the real captures in `fixtures/`. At the time of writing it covers
97% of the branches in `blood_doctor/`.

| Path | Contents |
|---|---|
| `blood_doctor/diag_format.py` | The parser, and the description of the format it expects. |
| `blood_doctor/report.py` | Reading reports: Blood's, blood-doctor's own, and refusals. |
| `blood_doctor/differ.py` | Matching two reports. |
| `blood_doctor/priority.py` | The "fix first" ordering. |
| `blood_doctor/text.py` | The plain-text output. |
| `blood_doctor/data/errors.json` | The vendored error-code table. |
| `fixtures/` | Real `blood --json check` output, with the projects that produced it. |

[CONTRIBUTING.md](CONTRIBUTING.md) explains how to add a fixture, which is the welcome first
step when Blood's output changes.

## License

[MIT](LICENSE), with the error-code table derived from the MIT-licensed Blood project. See
[NOTICE](NOTICE).
