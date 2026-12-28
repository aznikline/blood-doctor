"""Where the saved baseline lives and which directory counts as the project (blood_doctor.baseline)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from blood_doctor import baseline, report
from blood_doctor.diag_format import parse_diagnostic


def sample():
    diag = parse_diagnostic("[check] rejected type_mismatch: expected `u64`, found `str` (pkg.f) at src/a.blood:3:1")
    return report.CheckReport(ok=False, diagnostics=(diag,), blood_version="blood 0.0.25", captured_at="2026-12-28T00:00:00Z")


class ScratchDir(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="blood-doctor-baseline-")
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        # Start from an empty slate for the keys that locate the store. Each test then names the
        # directory it expects to be used. (With HOME unset, Path.home() falls back to the real
        # home directory, so a test that saves a baseline must always say where.)
        env = {key: value for key, value in os.environ.items() if key not in baseline.ENV_KEYS}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def project(self, *parts, manifest="package.blood"):
        path = self.root.joinpath(*parts)
        path.mkdir(parents=True)
        path.joinpath(manifest).write_text('Package { name: "x" }\n', encoding="utf-8")
        return path

    def chdir(self, path):
        patcher = mock.patch.object(os, "getcwd", return_value=str(path))
        patcher.start()
        self.addCleanup(patcher.stop)


class StateDirTest(ScratchDir):
    def test_an_explicit_directory_wins(self):
        with mock.patch.dict(os.environ, {"BLOOD_DOCTOR_STATE_DIR": str(self.root / "explicit"), "XDG_CACHE_HOME": str(self.root / "xdg")}):
            self.assertEqual(baseline.state_dir(), self.root / "explicit")

    def test_xdg_cache_home_is_honoured(self):
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root / "xdg")}):
            self.assertEqual(baseline.state_dir(), self.root / "xdg" / "blood-doctor")

    def test_the_default_is_under_the_home_directory(self):
        home = {"HOME": str(self.root / "home")}
        if os.name == "nt":
            home = {"USERPROFILE": str(self.root / "home")}
        with mock.patch.dict(os.environ, home):
            self.assertEqual(baseline.state_dir(), self.root / "home" / ".cache" / "blood-doctor")


class ProjectKeyTest(ScratchDir):
    def test_subdirectories_of_a_package_share_one_key(self):
        package = self.project("app")
        nested = package / "src" / "deep"
        nested.mkdir(parents=True)
        self.chdir(nested)
        from_nested = baseline.project_key()
        self.chdir(package)
        self.assertEqual(baseline.project_key(), from_nested)

    def test_a_workspace_member_is_its_own_project(self):
        # Reports name files relative to where blood was run, so a member keeps its own baseline.
        workspace = self.project("ws", manifest="workspace.blood")
        member = self.project("ws", "crates", "member")
        self.chdir(member)
        self.assertNotEqual(baseline.project_key(), baseline.project_key(str(workspace)))

    def test_outside_any_project_the_directory_itself_is_the_key(self):
        self.chdir(self.root)
        self.assertEqual(baseline.project_key(), baseline.project_key(str(self.root)))
        self.assertNotEqual(baseline.project_key(), baseline.project_key(str(self.root / "elsewhere")))

    def test_keys_are_safe_file_names(self):
        key = baseline.project_key(str(self.root))
        self.assertRegex(key, r"^[0-9a-f]{16}$")


class BaselineStoreTest(ScratchDir):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"BLOOD_DOCTOR_STATE_DIR": str(self.root / "state")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_saved_report_reads_back_unchanged(self):
        rep = sample()
        self.assertTrue(baseline.save_baseline("key", rep))
        self.assertEqual(baseline.load_baseline("key"), rep)

    def test_a_missing_baseline_reads_as_none(self):
        self.assertIsNone(baseline.load_baseline("never-saved"))

    def test_a_damaged_baseline_reads_as_none(self):
        baseline.save_baseline("key", sample())
        for content in ("{not json", '{"ok": "yes"}', "", "[]"):
            with self.subTest(content=content):
                next(baseline.state_dir().glob("*.json")).write_text(content, encoding="utf-8")
                self.assertIsNone(baseline.load_baseline("key"))

    def test_saving_into_an_unwritable_place_reports_failure_instead_of_raising(self):
        with mock.patch.dict(os.environ, {"BLOOD_DOCTOR_STATE_DIR": os.devnull}):
            self.assertFalse(baseline.save_baseline("key", sample()))
            self.assertIsNone(baseline.load_baseline("key"))

    def test_reports_written_by_a_newer_blood_doctor_still_load(self):
        path = baseline.state_dir()
        with mock.patch.dict(os.environ, {"BLOOD_DOCTOR_STATE_DIR": str(path)}):
            baseline.save_baseline("key", sample())
            stored = next(path.glob("*.json"))
            stored.write_text(stored.read_text(encoding="utf-8").replace('"ok": false', '"ok": false, "future_field": 1'), encoding="utf-8")
            self.assertEqual(baseline.load_baseline("key"), sample())


    def test_saving_cannot_be_redirected_by_a_link_planted_in_the_state_directory(self):
        victim = self.root / "victim.txt"
        victim.write_text("do not touch", encoding="utf-8")
        with mock.patch.dict(os.environ, {"BLOOD_DOCTOR_STATE_DIR": str(self.root / "state")}):
            baseline.save_baseline("key", sample())
            # Any file that already exists in the state directory is left exactly as it was.
            planted = baseline.state_dir() / "baseline-key.json.0.tmp"
            planted.parent.mkdir(parents=True, exist_ok=True)
            planted.symlink_to(victim)
            baseline.save_baseline("key", sample())
            self.assertEqual(baseline.load_baseline("key"), sample())
        self.assertEqual(victim.read_text(encoding="utf-8"), "do not touch")

    def test_no_temporary_file_is_left_behind(self):
        with mock.patch.dict(os.environ, {"BLOOD_DOCTOR_STATE_DIR": str(self.root / "state")}):
            baseline.save_baseline("key", sample())
            self.assertEqual([path.name for path in baseline.state_dir().iterdir()], ["baseline-key.json"])


if __name__ == "__main__":
    unittest.main()
