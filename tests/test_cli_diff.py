"""`blood-doctor diff` end to end: from two files, and against the saved baseline."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from .cli_support import run, run_json
from .fake_blood import FakeBlood, raw
from .support import fixture_path

BEFORE = str(fixture_path("before.json"))
AFTER = str(fixture_path("after.json"))


def positions(diags):
    return [(d["code"], d["file"], d["line"], d["col"]) for d in diags]


EXPECTED = {
    "introduced": [("type_mismatch", "src/main.blood", 9, 22), ("type_mismatch", "src/main.blood", 14, 22)],
    "resolved": [("type_mismatch", "src/ledger.blood", 17, 5), ("unhandled_failure", "src/main.blood", 8, 15)],
}


class DiffFromFilesTest(unittest.TestCase):
    def test_two_raw_reports_are_compared(self):
        code, out = run_json(["diff", "--before", BEFORE, "--after", AFTER])
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        for kind, expected in EXPECTED.items():
            self.assertEqual(positions(out[kind]), expected)
        self.assertEqual(positions(out["persisting"]), [("service_wiring", "src/main.blood", 19, 5)])
        self.assertEqual(out["persisting"][0]["moved_from"], {"file": "src/main.blood", "line": 14, "col": 5})
        self.assertEqual(out["first_to_fix"], out["introduced"][0])
        self.assertEqual(out["summary"], {"introduced": 2, "resolved": 2, "persisting": 1, "revealed": 1, "moved": 1})
        self.assertEqual(set(out), {"ok", "introduced", "resolved", "persisting", "first_to_fix", "summary", "refusal", "baseline", "warnings"})
        self.assertIsNone(out["refusal"])

    def test_either_side_may_come_from_stdin(self):
        _, expected = run_json(["diff", "--before", BEFORE, "--after", AFTER])
        expected.pop("baseline")  # names the file or stdin that was read
        for args, stdin in (
            (["diff", "--before", "-", "--after", AFTER], Path(BEFORE).read_text(encoding="utf-8")),
            (["diff", "--before", BEFORE, "--after", "-"], Path(AFTER).read_text(encoding="utf-8")),
        ):
            with self.subTest(args=args):
                _, actual = run_json(args, stdin=stdin)
                actual.pop("baseline")
                self.assertEqual(actual, expected)

    def test_blood_doctor_reports_compare_exactly_like_raw_ones(self):
        _, before = run_json(["check", "--input", BEFORE, "--json"])
        _, after = run_json(["check", "--input", AFTER, "--json"])
        _, combined = run_json(["diff", "--before", str(self.save(before)), "--after", str(self.save(after))])
        _, raw_diff = run_json(["diff", "--before", BEFORE, "--after", AFTER])
        for kind in ("introduced", "resolved", "persisting"):
            self.assertEqual(combined[kind], raw_diff[kind])

    def save(self, payload):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write(json.dumps(payload))
        handle.close()
        self.addCleanup(os.remove, handle.name)
        return Path(handle.name)


    def test_a_check_that_blood_refused_to_run_says_nothing_about_the_edit(self):
        refusal = str(fixture_path("refusal_no_project.json"))
        code, out = run_json(["diff", "--before", BEFORE, "--after", refusal])
        self.assertEqual(code, 1)
        self.assertEqual(out["refusal"]["error"], "no_project")
        self.assertEqual(out["summary"], {"introduced": 0, "resolved": 0, "persisting": 0, "revealed": 0, "moved": 0})
        self.assertIsNone(out["first_to_fix"])
        self.assertTrue(any("refused to run the check" in warning for warning in out["warnings"]))
        code, out, _ = run(["diff", "--before", BEFORE, "--after", refusal, "--text"])
        self.assertEqual(code, 1)
        self.assertIn("did not run the check", out)
        self.assertIn("no_project", out)
        self.assertNotIn("resolved", out)

    def test_a_refusal_as_the_earlier_report_blames_nothing_on_the_edit(self):
        refusal = str(fixture_path("refusal_no_project.json"))
        _, out = run_json(["diff", "--before", refusal, "--after", AFTER])
        self.assertEqual((out["summary"]["introduced"], out["summary"]["resolved"]), (0, 0))
        self.assertEqual(len(out["persisting"]), 3)

    def test_the_exit_code_follows_the_after_report(self):
        code, out = run_json(["diff", "--before", AFTER, "--after", str(fixture_path("ok.json"))])
        self.assertEqual((code, out["ok"], len(out["resolved"])), (0, True, 3))
        self.assertIsNone(out["first_to_fix"])

    def test_both_sides_are_required(self):
        for args in (["diff", "--before", BEFORE], ["diff", "--after", AFTER]):
            with self.subTest(args=args):
                code, out = run_json([*args, "--json"])
                self.assertEqual((code, out["error"]["code"]), (2, "usage"))

    def test_an_unreadable_side_is_a_tool_error(self):
        code, out = run_json(["diff", "--before", "missing.json", "--after", AFTER, "--json"])
        self.assertEqual((code, out["error"]["code"]), (2, "unreadable_input"))

    def test_comparing_two_files_never_touches_the_saved_baseline(self):
        state = tempfile.mkdtemp(prefix="blood-doctor-state-")
        with mock.patch.dict(os.environ, {"BLOOD_DOCTOR_STATE_DIR": state}):
            run_json(["diff", "--before", BEFORE, "--after", AFTER, "--json"])
        self.assertEqual(list(Path(state).iterdir()), [])

    def test_a_blood_version_change_between_the_two_reports_is_flagged(self):
        _, before = run_json(["check", "--input", BEFORE, "--json"])
        _, after = run_json(["check", "--input", AFTER, "--json"])
        before["blood_version"], after["blood_version"] = "blood 0.0.24 (store vintage #aaaa)", "blood 0.0.25 (store vintage #bbbb)"
        _, out = run_json(["diff", "--before", str(self.save(before)), "--after", str(self.save(after)), "--json"])
        self.assertTrue(any("0.0.24" in warning and "0.0.25" in warning for warning in out["warnings"]))

    def test_raw_captures_carry_no_version_so_nothing_is_claimed(self):
        _, out = run_json(["diff", "--before", BEFORE, "--after", AFTER, "--json"])
        self.assertEqual(out["warnings"], [])

    def test_text_output_names_what_changed(self):
        code, out, _ = run(["diff", "--before", BEFORE, "--after", AFTER, "--text"])
        self.assertEqual(code, 1)
        self.assertFalse(out.lstrip().startswith("{"))
        self.assertIn("introduced", out)
        self.assertIn("resolved", out)
        self.assertIn("persisting", out)
        self.assertIn("src/main.blood:14:22", out)
        self.assertIn("moved from line 14", out)


class DiffAgainstSavedBaselineTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeBlood()
        self.state = tempfile.mkdtemp(prefix="blood-doctor-state-")
        patcher = mock.patch.dict(os.environ, self.fake.env(STDOUT=raw("before"), STATE_DIR=self.state))
        patcher.start()
        self.addCleanup(patcher.stop)

    def use_output(self, name):
        with mock.patch.dict(os.environ, self.fake.env(STDOUT=raw(name), STATE_DIR=self.state)):
            return run_json(["diff", "--json"])

    def test_the_first_run_only_records_the_baseline(self):
        code, out = self.use_output("before")
        self.assertEqual(code, 1)
        self.assertEqual(out["baseline"]["status"], "created")
        self.assertEqual((len(out["introduced"]), len(out["resolved"])), (0, 0))
        self.assertEqual(len(out["persisting"]), 3)

    def test_the_next_run_reports_what_the_edit_changed(self):
        self.use_output("before")
        code, out = self.use_output("after")
        self.assertEqual(code, 1)
        self.assertEqual(out["baseline"]["status"], "matched")
        for kind, expected in EXPECTED.items():
            self.assertEqual(positions(out[kind]), expected)
        self.assertEqual(len(out["persisting"]), 1)
        self.assertEqual(out["first_to_fix"], out["introduced"][0])
        self.assertIn("captured_at", out["baseline"])

    def test_each_run_becomes_the_new_baseline(self):
        self.use_output("before")
        self.use_output("after")
        _, out = self.use_output("after")
        self.assertEqual((len(out["introduced"]), len(out["resolved"])), (0, 0))
        self.assertEqual(len(out["persisting"]), 3)

    def test_a_live_check_sets_the_baseline_but_a_saved_report_does_not(self):
        run_json(["check", "--blood", self.fake.path, "--json"])
        _, out = self.use_output("after")
        self.assertEqual((len(out["introduced"]), len(out["resolved"])), (2, 2))
        run_json(["check", "--input", str(fixture_path("ok.json")), "--json"])
        _, out = self.use_output("after")
        self.assertEqual((len(out["introduced"]), len(out["resolved"])), (0, 0))

    def test_a_damaged_baseline_is_replaced_rather_than_reported_as_an_edit(self):
        self.use_output("before")
        for path in Path(self.state).rglob("*.json"):
            path.write_text("{not json", encoding="utf-8")
        _, out = self.use_output("after")
        self.assertEqual(out["baseline"]["status"], "created")
        self.assertEqual((len(out["introduced"]), len(out["resolved"])), (0, 0))
        self.assertTrue(any("baseline" in warning for warning in out["warnings"]))

    def test_an_unwritable_state_directory_does_not_fail_the_diff(self):
        patcher = mock.patch.dict(os.environ, self.fake.env(STDOUT=raw("before"), STATE_DIR=os.path.join(self.state, "file")))
        patcher.start()
        self.addCleanup(patcher.stop)
        Path(os.environ["BLOOD_DOCTOR_STATE_DIR"]).write_text("not a directory", encoding="utf-8")
        code, out = run_json(["diff", "--json"])
        self.assertEqual(code, 1)
        self.assertTrue(any("baseline" in warning for warning in out["warnings"]))


    def test_a_refusal_by_blood_is_not_mistaken_for_progress(self):
        self.use_output("before")  # the baseline now holds three real errors
        status, out = self.use_output("refusal_no_project")
        self.assertEqual(status, 1)
        self.assertEqual(out["baseline"]["status"], "not_checked")
        self.assertEqual(out["refusal"]["error"], "no_project")
        self.assertEqual(out["summary"], {"introduced": 0, "resolved": 0, "persisting": 0, "revealed": 0, "moved": 0})
        self.assertIsNone(out["first_to_fix"])
        self.assertTrue(any("saved baseline was left" in warning for warning in out["warnings"]))
        # Blood runs again and the same three errors are there: none of them is new.
        status, out = self.use_output("before")
        self.assertEqual((out["baseline"]["status"], out["summary"]["introduced"], out["summary"]["resolved"]), ("matched", 0, 0))
        self.assertEqual(out["summary"]["persisting"], 3)


if __name__ == "__main__":
    unittest.main()
