# Fixtures

Each `fixtures/<name>.json` is the unmodified standard output of `blood --json check` for the
Blood package in `fixtures/projects/<name>/`. They are the main test suite: `tests/` states how
every diagnostic in them must parse, so a change in Blood's output shows up as a failing test.

- Captured with `blood 0.0.25 (store vintage #e480e909)` on macOS with Apple Silicon, using
  `scripts/capture_fixtures.py`.
- The only edit to Blood's output is in the three `refusal_*.json` files, where the path of the
  temporary directory the check ran in is replaced with `<project>`.
- `peak_rss_bytes` and `work` differ from run to run. Nothing in blood-doctor reads them.
- The projects contain deliberate mistakes. They are not examples of good Blood code.

## Reports with diagnostics

| Fixture | What it shows | Diagnostics |
|---|---|---|
| `type_mismatch.json` | A function returns `str` where it declares `u64`. | 1 |
| `unhandled_failure.json` | A call that can fail is not handled, and a `fail` names the wrong kind of type. | 2 |
| `service_wiring.json` | A call needs a service its function does not hold. | 1 |
| `use_after_move.json` | A moved value is used again. Carries a second `-->` for where the move happened. | 1 |
| `linear_not_consumed.json` | A `linear` value is never consumed. | 1 |
| `mixed.json` | Four errors of three codes in four files, across the `check` and `access` stages. | 4 |
| `parse_error.json` | An unclosed delimiter, reported at the `load` stage with the file as its item. | 1 |
| `multiline.json` | Type errors whose snippet spans several source lines. | 3 |
| `duplicate.json` | A name declared twice. Its message quotes locations of its own. | 1 |
| `test_block.json` | An error inside a test block whose name has spaces in it. | 1 |
| `space_in_path.json` | A parse error in a directory whose name has a space in it. | 1 |
| `unsupported.json` | A construct Blood cannot compile yet: an `unsupported` fault, which is not a rejected definition and has no error code. | 1 |
| `ok.json` | A project that passes the check. | 0 |

## Three checks of one project, around an edit

The `before`, `after` and `unblocked` projects are the same small package at three moments, and
the fixtures are what Blood printed at each. They are what `diff` is tested against.

| Fixture | The moment | Diagnostics |
|---|---|---|
| `before.json` | Three errors, one of them hiding another in the same function. | 3 |
| `after.json` | Two are fixed, a function is inserted (moving one error down), and a new function has an error. One of the "new" errors was only hidden before. | 3 |
| `unblocked.json` | The rest are fixed. The function that called one of them now reports an error of its own. | 1 |

## Refusals

Blood answers with an error instead of a report when it cannot run the check. These have no
`diagnostics` list.

| Fixture | When Blood prints it | Exit status of `blood` |
|---|---|---|
| `refusal_no_project.json` | Run outside any Blood project. | 2 |
| `refusal_workspace_refused.json` | The `package.blood` cannot be read. | 1 |
| `refusal_unknown_flag.json` | Given a flag it does not know. | 2 |

## Recapturing

```sh
python3 scripts/capture_fixtures.py --blood /path/to/blood
```

See "When Blood's diagnostic format changes" in [CONTRIBUTING.md](../CONTRIBUTING.md).
