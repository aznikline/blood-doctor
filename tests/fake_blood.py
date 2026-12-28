"""A stand-in for the `blood` binary, so the CLI can be tested without a compiler.

The fake records the arguments it was called with and the directory it ran in, then prints
whatever FAKE_BLOOD_STDOUT holds (the raw JSON of a real capture, by default), honours
FAKE_BLOOD_EXIT and FAKE_BLOOD_SLEEP, and answers `--version` from FAKE_BLOOD_VERSION.
"""
import json
import os
import stat
import sys
import tempfile
import textwrap

from .support import fixture_path

FAKE_SOURCE = textwrap.dedent(  # raw: the script below contains "\n" of its own
    r"""
    import json, os, sys, time
    argv = sys.argv[1:]
    with open(os.environ["FAKE_BLOOD_ARGV"], "a") as handle:
        handle.write(json.dumps(argv) + "\n")
    with open(os.environ["FAKE_BLOOD_CWD"], "w") as handle:
        handle.write(os.getcwd())
    if os.environ.get("FAKE_BLOOD_SLEEP"):
        time.sleep(float(os.environ["FAKE_BLOOD_SLEEP"]))
    if "--version" in argv:
        sys.stdout.write(os.environ.get("FAKE_BLOOD_VERSION", "blood 0.0.25 (test)"))
    else:
        sys.stdout.write(os.environ.get("FAKE_BLOOD_STDOUT", ""))
    sys.stderr.write(os.environ.get("FAKE_BLOOD_STDERR", ""))
    sys.exit(int(os.environ.get("FAKE_BLOOD_EXIT", "0")))
    """
)

STATE_KEYS = ("BLOOD_DOCTOR_BLOOD", "BLOOD_DOCTOR_STATE_DIR", "XDG_CACHE_HOME")


def raw(name):
    """The exact stdout text of a real capture, as the fake binary should print it."""
    return fixture_path(name).read_text(encoding="utf-8")


class FakeBlood:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="blood-doctor-fake-")
        self.state = tempfile.mkdtemp(prefix="blood-doctor-state-")
        self.argv_file = os.path.join(self.dir, "argv.json")
        self.cwd_file = os.path.join(self.dir, "cwd.txt")
        self.path = os.path.join(self.dir, "blood")
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(f"#!{sys.executable}\n" + FAKE_SOURCE)
        os.chmod(self.path, stat.S_IRWXU)

    def env(self, **overrides):
        """A complete environment for one run; every FAKE_BLOOD_* variable is reset.

        The saved-baseline directory always points at a temporary one (override with
        STATE_DIR=...), so a live `check` in a test can never touch the real one.
        """
        env = {key: value for key, value in os.environ.items() if not key.startswith("FAKE_BLOOD_") and key not in STATE_KEYS}
        state_dir = overrides.pop("STATE_DIR", self.state)
        binary = overrides.pop("BLOOD", self.path)
        values = {
            "ARGV": self.argv_file,
            "CWD": self.cwd_file,
            "STDOUT": overrides.pop("STDOUT", raw("mixed")),
            "VERSION": overrides.pop("VERSION", "blood 0.0.25 (test)"),
        }
        values.update(overrides)
        env.update({f"FAKE_BLOOD_{key}": str(value) for key, value in values.items()})
        env["BLOOD_DOCTOR_STATE_DIR"] = str(state_dir)
        env["BLOOD_DOCTOR_BLOOD"] = str(binary)
        return env

    def calls(self):
        """The argument lists of every call so far, in order."""
        if not os.path.exists(self.argv_file):
            return []
        with open(self.argv_file, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def argv(self):
        """The arguments of the first call: the check under test (later calls fetch the version)."""
        calls = self.calls()
        return calls[0] if calls else None

    def cwd(self):
        with open(self.cwd_file, encoding="utf-8") as handle:
            return handle.read()
