# blood-doctor in the edit loop

`blood --json check` reports Blood's diagnostics as prose. `blood-doctor` turns them into JSON with a file, line, code and fix for each error.

After every edit to a `.blood` file, run `blood-doctor diff` in the project directory. It checks the project, compares with your previous check, and lists the errors you `introduced`, `resolved` and left `persisting`. Fix `first_to_fix` first.

- The first run only records a baseline. Run `blood-doctor check` after switching branches or pulling, to record a fresh one.
- An `introduced` error with `"revealed": true` was hidden behind an error you just fixed. Your edit did not cause it.
- `blood-doctor explain CODE` says what a code means. `blood-doctor gate --input REPORT` exits 1 until the check passes.
- Blood reports one error per function at a time, and skips functions that call a broken one. Fixing an error can surface the next.
