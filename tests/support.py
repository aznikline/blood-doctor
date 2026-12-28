"""Shared helpers for the test-suite: locate and load the real `blood --json check` captures."""
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"


def fixture_path(name):
    """Path of fixtures/<name>.json. `name` may be given with or without the extension."""
    if not name.endswith(".json"):
        name = f"{name}.json"
    return FIXTURES / name


def load_fixture(name):
    """The parsed JSON of fixtures/<name>.json."""
    with fixture_path(name).open(encoding="utf-8") as handle:
        return json.load(handle)


def raw_diagnostics(name):
    """The raw diagnostic strings of a captured report."""
    return load_fixture(name)["diagnostics"]
