"""Importing askur must have no side effects; config and the watchdog are lazy."""

import os
import subprocess
import sys
import threading

from conftest import build


def run_fresh(code: str, home) -> subprocess.CompletedProcess:
    """Run ``code`` in a new interpreter with an empty HOME and no ASKUR_* variables."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("ASKUR_")}
    env["HOME"] = env["LOCALAPPDATA"] = str(home)
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )


def test_import_writes_nothing_and_starts_no_threads(tmp_path):
    code = (
        "import os, threading\n"
        "import askur, askur.build, askur.search, askur.lookup, askur.filemapping\n"
        "assert threading.active_count() == 1, threading.enumerate()\n"
        "assert not any(k.startswith('ASKUR_') for k in os.environ), os.environ\n"
    )
    proc = run_fresh(code, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert list(tmp_path.iterdir()) == []  # no ~/.config/askur/config.env


def test_config_is_loaded_on_first_use(tmp_path):
    code = (
        "import os, askur\n"
        "assert 'ASKUR_DATA_FOLDER' not in os.environ\n"
        "askur.collections()\n"
        "assert os.environ['ASKUR_DATA_FOLDER'].startswith(os.environ['HOME'])\n"
    )
    proc = run_fresh(code, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / ".config" / "askur" / "config.env").exists()


def test_watchdog_thread_only_runs_during_build(tmp_path):
    before = set(threading.enumerate())
    build(["a;1", "b;2"], tmp_path)
    leftover = [t for t in set(threading.enumerate()) - before if t.is_alive()]
    for t in leftover:  # the monitor loop wakes every few seconds to notice stop()
        t.join(timeout=5)
    assert not [t for t in leftover if t.is_alive()]
