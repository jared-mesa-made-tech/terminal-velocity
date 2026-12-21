"""Terminal Velocity runs beside the Freefall it came from: nothing is shared, and the old name stays only as credit."""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OLD_PORTS = re.compile(r"\b8765\b|\b8470\b")
# Credit to the original project, and the signing identity a Mac may already have.
CREDIT = {
    "AUTHORS.md",
    "CHANGELOG.md",
    "CLAUDE.md",
    "LICENSE",
    "NOTICE.md",
    "README.md",
    "pyproject.toml",
    "scripts/update_authors.py",
    "src/terminal_velocity/safety/gate.py",  # it may not start the original agent unchecked either
    "app/scripts/bundle.sh",
    "app/scripts/local-identity.sh",
    "app/Sources/TerminalVelocityApp/SettingsView.swift",
    "tests/test_apart_from_freefall.py",
}


def files():
    done = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True)
    if done.returncode:
        pytest.skip("not a git checkout")
    return [f for f in done.stdout.splitlines() if (ROOT / f).is_file()]


def test_the_old_name_is_only_credit():
    hits = []
    for f in files():
        if f in CREDIT:
            continue
        if "freefall" in f.lower() or b"freefall" in (ROOT / f).read_bytes().lower():
            hits.append(f)
    assert hits == []


def test_settings_only_credits_the_original():
    text = (ROOT / "app/Sources/TerminalVelocityApp/SettingsView.swift").read_text(encoding="utf-8")
    assert [line for line in text.splitlines() if "freefall" in line.lower() and "Built on Freefall" not in line] == []


def test_no_port_is_shared():
    code = [f for f in files() if f.startswith(("app/Sources/", "src/")) and f.endswith((".swift", ".py"))]
    assert len(code) > 100
    assert [f for f in code if OLD_PORTS.search((ROOT / f).read_text(encoding="utf-8"))] == []
