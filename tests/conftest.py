"""Shared fixtures for the askur test suite.

askur reads its configuration at *import time*: it writes ``~/.config/askur/config.env``,
copies its values into ``os.environ`` and ``askur.build`` starts a memory watchdog
thread. So the environment has to be isolated here, at module level, before any test
module imports askur. Otherwise the tests would write into the developer's real
config and data folders.
"""

import atexit
import itertools
import os
import re
import shutil
import signal
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pytest

_SANDBOX = Path(tempfile.mkdtemp(prefix="askur-tests-"))
atexit.register(shutil.rmtree, _SANDBOX, ignore_errors=True)
os.environ["HOME"] = str(_SANDBOX / "home")
os.environ["LOCALAPPDATA"] = str(_SANDBOX / "home")  # Windows equivalent of HOME
os.environ["ASKUR_DATA_FOLDER"] = str(_SANDBOX / "data")
# The watchdog calls os._exit() when less than (100 - threshold)% of RAM is free,
# which would kill the whole pytest process on a busy machine.
os.environ["ASKUR_MEMORY_THRESHOLD"] = "99"

import askur  # noqa: E402  (must come after the environment setup above)
from askur.search import Search  # noqa: E402

DATA_FOLDER = Path(os.environ["ASKUR_DATA_FOLDER"])

_names = itertools.count()


def unique_name(prefix: str = "c") -> str:
    return f"{prefix}{next(_names)}"


def write_lines(path: Path, lines: list[str]) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def build(lines: list[str], tmp_dir: Path, separator: str = ";") -> str:
    """Build a collection from ``lines`` and return its name."""
    name = unique_name()
    src = write_lines(tmp_dir / f"{name}.txt", lines)
    assert askur.build_collection(name, str(src), field_separator=separator) == 0
    return name


class QueryTimeout(Exception):
    pass


@contextmanager
def time_limit(seconds: float):
    """Raise QueryTimeout if the block runs longer than ``seconds`` (Unix only).

    Some queries currently loop forever. Failing fast lets hypothesis shrink a
    hanging example instead of waiting for pytest-timeout on every attempt.
    """
    if not hasattr(signal, "setitimer"):
        yield
        return

    def handler(signum, frame):
        raise QueryTimeout(f"query did not finish within {seconds}s")

    previous = signal.signal(signal.SIGALRM, handler)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def search(collection: str, query: str, timeout: float = 5, **kwargs) -> list:
    with time_limit(timeout), Search(collection, **kwargs) as s:
        return list(s.search(query))


def escape(key: str) -> str:
    """Escape wildcard characters so ``key`` is looked up literally."""
    return re.sub(r"([\\*_])", r"\\\1", key)


def as_map(results: list[dict]) -> dict[str, list[str]]:
    """Turn ``[{key: {id: [values]}}, ...]`` into ``{key: sorted(values)}``."""
    out: dict[str, list[str]] = {}
    for item in results:
        ((key, by_id),) = item.items()
        ((_, values),) = by_id.items()
        assert key not in out, f"duplicate result for key {key!r}"
        out[key] = sorted(values)
    return out


def keys(results: list[dict]) -> list[str]:
    return [next(iter(item)) for item in results]


def pattern_to_regex(pattern: str) -> re.Pattern:
    """Reference implementation of askur's wildcard syntax.

    ``*`` matches any sequence, ``_`` any single character, and a backslash makes
    the next character literal.
    """
    out, escaped = [], False
    for ch in pattern:
        if escaped:
            out.append(re.escape(ch))
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "*":
            out.append(".*")
        elif ch == "_":
            out.append(".")
        else:
            out.append(re.escape(ch))
    return re.compile("".join(out), re.DOTALL)


def reference_match(data: dict[str, list[str]], pattern: str) -> dict[str, list[str]]:
    rx = pattern_to_regex(pattern)
    return {k: sorted(v) for k, v in data.items() if rx.fullmatch(k)}


# A small dataset with mixed case, Icelandic letters, multibyte characters,
# a key containing a literal '*' and a key with two values.
SAMPLE_LINES = [
    "# comments and blank lines are ignored",
    "",
    "hello;greeting",
    "help;assist",
    "world;earth",
    "word;term",
    "Hello;capital greeting",
    "hello;salute",
    "café;coffee shop",
    "þorn;thorn",
    "hello\\*;wildcard",
    "ward;guard",
]

SAMPLE = {
    "hello": ["greeting", "salute"],
    "help": ["assist"],
    "world": ["earth"],
    "word": ["term"],
    "Hello": ["capital greeting"],
    "café": ["coffee shop"],
    "þorn": ["thorn"],
    "hello*": ["wildcard"],
    "ward": ["guard"],
}


@pytest.fixture(scope="session")
def sample(tmp_path_factory) -> str:
    """Name of a collection built once from SAMPLE_LINES."""
    return build(SAMPLE_LINES, tmp_path_factory.mktemp("sample"))
