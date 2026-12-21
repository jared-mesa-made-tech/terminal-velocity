"""~/.terminalvelocity holds the brain's control socket, so it must stay private (0700)."""

import ntpath
import sys

import pytest

from terminal_velocity.server import socket_path
from terminal_velocity.tasks import TaskStore


def mode(path):
    return path.stat().st_mode & 0o777


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    return tmp_path


def test_task_store_creates_a_private_data_dir(home):
    TaskStore(home / ".terminalvelocity" / "tasks.sqlite").close()
    assert mode(home / ".terminalvelocity") == 0o700


def test_cli_then_brain_works_on_a_fresh_home(home):
    # Check Windows home resolution even on POSIX runners.
    assert ntpath.expanduser("~") == str(home)
    TaskStore(home / ".terminalvelocity" / "tasks.sqlite").close()
    endpoint = "control-8865.json" if sys.platform == "win32" else "control-8865.sock"
    assert socket_path(8865) == home / ".terminalvelocity" / endpoint


def test_brain_tightens_a_dir_others_could_only_read(home):
    (home / ".terminalvelocity").mkdir(mode=0o755)
    (home / ".terminalvelocity").chmod(0o755)
    socket_path(8865)
    assert mode(home / ".terminalvelocity") == 0o700


@pytest.mark.parametrize("unsafe", [0o775, 0o777, 0o757])
def test_brain_still_refuses_a_dir_others_could_write(home, unsafe):
    (home / ".terminalvelocity").mkdir()
    (home / ".terminalvelocity").chmod(unsafe)
    with pytest.raises(PermissionError):
        socket_path(8865)
    assert mode(home / ".terminalvelocity") == unsafe
