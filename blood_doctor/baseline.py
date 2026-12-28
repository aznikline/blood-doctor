"""The saved baseline: the last check blood-doctor saw in a project.

`blood-doctor diff` with no files compares a fresh check against this baseline, so an agent
can simply run `diff` after each edit without keeping temporary files. Every live `check`
and `diff` replaces the baseline with the report it just produced.

There is one baseline per project. A project is the nearest directory, this one or an
ancestor, that holds a `package.blood` or `workspace.blood`, which is how Blood itself finds
a project. Baselines are kept in a small state directory outside the project, so nothing is
added to the repository an agent is working in. A baseline that is missing or unreadable is
treated as absent: the caller is told, and a new one is recorded.
"""

import hashlib
import json
import os
import tempfile
from pathlib import Path

from .failure import DoctorError
from .report import report_from_json_text, report_to_dict

ENV_KEYS = ("BLOOD_DOCTOR_STATE_DIR", "XDG_CACHE_HOME", "HOME", "USERPROFILE")
MANIFESTS = ("package.blood", "workspace.blood")


def state_dir():
    """Where baselines are kept: $BLOOD_DOCTOR_STATE_DIR, $XDG_CACHE_HOME/blood-doctor, or ~/.cache/blood-doctor."""
    explicit = os.environ.get("BLOOD_DOCTOR_STATE_DIR")
    if explicit:
        return Path(explicit)
    cache = os.environ.get("XDG_CACHE_HOME")
    return Path(cache) / "blood-doctor" if cache else Path.home() / ".cache" / "blood-doctor"


def project_key(cwd=None):
    """A short, stable name for the project containing `cwd` (default: the current directory)."""
    return hashlib.sha256(os.fsencode(str(project_root(cwd)))).hexdigest()[:16]


def project_root(cwd=None):
    """The directory defining the project: the nearest one with a Blood manifest, else `cwd` itself."""
    current = Path(os.path.realpath(cwd or os.getcwd()))
    for candidate in (current, *current.parents):
        if any((candidate / manifest).is_file() for manifest in MANIFESTS):
            return candidate
    return current


def baseline_path(key):
    return state_dir() / f"baseline-{key}.json"


def load_baseline(key):
    """The saved report for a project, or None when there is none or it cannot be read."""
    try:
        text = baseline_path(key).read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        return report_from_json_text(text, "the saved baseline")
    except DoctorError:
        return None


def save_baseline(key, report):
    """Record `report` as the project's baseline. Returns False, rather than raising, if it cannot."""
    path = baseline_path(key)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # A private file with a name nobody could predict, created only if absent: a link planted
        # at a guessable name in the state directory can therefore not redirect the write.
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=f"{path.name}.", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(json.dumps(report_to_dict(report), ensure_ascii=False))
        os.replace(temporary, path)  # a reader sees either the old baseline or the new one
    except OSError:
        if temporary is not None:
            try:
                temporary.unlink()
            except OSError:
                pass
        return False
    return True
