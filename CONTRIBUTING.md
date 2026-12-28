# Contributing to blood-doctor

Thank you for helping. The contribution this project needs most is also the easiest to make:
**an updated fixture when a new Blood release changes what its diagnostics look like.** Blood is
pre-alpha and its output changes often, and blood-doctor is only as good as its knowledge of
that output.

## Setting up

You need Python 3.11 or newer. There is nothing else to install for the tests:

```sh
git clone https://github.com/aznikline/blood-doctor
cd blood-doctor
python -m pytest            # or: python -m unittest
```

To recapture fixtures you also need the [Blood compiler](https://blood-lang.org).

## Reporting a parsing problem

If blood-doctor misreads a diagnostic, please open an issue with:

1. the output of `blood --version`,
2. the diagnostic string exactly as Blood printed it. It is the `raw` field of the diagnostic in
   `blood-doctor check --json`, or an entry in the `diagnostics` list of `blood --json check`,
3. what blood-doctor got wrong, and what it should have said.

The raw string is the important part. With it the problem can be reproduced without your
project. Remove anything private from it first; a location path can be renamed as long as its
shape is kept.

## When Blood's diagnostic format changes

You will know because `blood-doctor check --json` reports `"unparsed": 1` or more in its
`summary`, or because the tests that state how each fixture parses begin to fail. Please send a
pull request:

1. **Recapture the fixtures.** From a checkout of this repository, with the new Blood installed:

   ```sh
   python3 scripts/capture_fixtures.py --blood /path/to/blood
   ```

   This runs `blood --json check` on each project under `fixtures/projects/` and rewrites every
   `fixtures/*.json`. Look at the resulting `git diff`: it shows what the new Blood prints.
   If only wording has changed, this step may be all that is needed.

2. **Add a project for anything new.** If the new Blood reports a kind of diagnostic that no
   fixture shows yet, create a small Blood package for it under `fixtures/projects/<name>/`
   with the least code that triggers the diagnostic, then run the capture script again with
   `--only <name>`. See "Writing a fixture project" below.

3. **Teach the parser.** `blood_doctor/diag_format.py` is the only file that knows the format,
   and its docstring describes the format it expects. Change it there, and update the docstring
   to match.

4. **Update the expected parses.** `tests/test_diag_format.py` lists, for every fixture, the
   stage, code, file, line, column and definition of each diagnostic. Rewrite the entries that
   changed by reading the new fixture files, not by copying the parser's output: those
   expectations are what tells us the parser is right.

5. **Refresh the error-code table** if Blood added or reworded codes:

   ```sh
   python3 scripts/vendor_errors.py --ref v0.0.26
   ```

6. **Make sure the suite passes:** `python -m pytest`. Every fixture should parse with no
   unparsed diagnostic; `tests/test_acceptance.py` checks that.

If you would rather not change the parser, a pull request with steps 1 and 2 alone is very
welcome, and tells us exactly what needs doing.

## Writing a fixture project

A fixture project is a real Blood package: a `package.blood` and a few `.blood` files
containing a deliberate mistake. The capture script copies it to a temporary directory and runs
`blood --json check` there, so nothing Blood writes ends up in this repository.

- Keep it small. One file per kind of error, and as few lines as possible around it.
- Write realistic code: a function that looks like something a person would have written, with
  the mistake a person would make. The fixtures double as examples.
- Give the package and its functions names that say what the fixture shows, as `mixed` and
  `use_after_move` do.
- Blood 0.0.25 reports one error per definition, so put each error you want captured in its own
  function. Errors that share a function are hidden behind the first one.
- Do not add anything a check might write: no cache directories, no build output.

## Adding a fixture for a diagnostic blood-doctor cannot parse

If you find a diagnostic that prints `unparsed` and you can trigger it, adding its project and
running the capture script is the most useful report there is.

## Code guidelines

- **Use only the Python standard library.** blood-doctor installs with no dependencies, which
  is part of what makes it safe to add to an agent's loop.
- **Never import Blood or depend on its internals.** The compiler is a program that blood-doctor
  runs. Its output may change at any time, so read it defensively.
- **Keep the format knowledge in one place.** Every regular expression for reading a diagnostic
  belongs in `blood_doctor/diag_format.py`.
- **Never drop or alter a diagnostic.** When blood-doctor cannot understand one, it keeps the
  text and says so.
- **Create new values rather than changing existing ones.** Reports and diagnostics are
  immutable; build new ones with `dataclasses.replace`.
- **Write the test first.** The suite should fail before a fix and pass after it. Add a test for
  every bug you fix, so it cannot come back.
- **Keep functions short and files focused.** The largest module, the parser, is under
  300 lines; keep new code small too.

## Pull requests

- Give the branch a short descriptive name.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org): a type
  such as `feat`, `fix`, `test`, `docs` or `chore`, then a colon and a description. For example,
  `test: add fixture for region_escape_return`.
- Describe what changed and how you checked it. If a Blood release caused the change, name the
  version.
- Keep `AGENTS.md` at ten lines or fewer. It is copied into projects for coding agents to read.

## Publishing a release

A release is uploaded to PyPI by the `release.yml` workflow when a version tag is pushed. The
workflow authenticates by [trusted publishing](https://docs.pypi.org/trusted-publishers/): PyPI
checks that the upload comes from this repository and this workflow, so there is no PyPI token
to keep or leak. For this to work, PyPI needs a publisher registered for the project
`blood-doctor` that names this repository, the workflow file `release.yml` and the environment
`pypi`. That is done once, by the project's owner on pypi.org.

For each release:

1. Set the new version in `pyproject.toml` and merge any other changes.
2. Tag the commit and push the tag:

   ```sh
   git tag -a v0.2.0 -m "Release 0.2.0"
   git push origin v0.2.0
   ```

The workflow refuses a tag that differs from the version in `pyproject.toml`, runs the tests,
builds a source distribution and a wheel, checks their metadata, and uploads those two files.
The `pypi` environment can be given a required reviewer on GitHub, so that publishing waits
for a person's approval.

## Licence

By contributing you agree that your contributions are licensed under the project's MIT licence,
see [LICENSE](LICENSE).
