"""Command line entry points and collection management."""

import json
import os
import subprocess
import sys

import pytest

import askur
from conftest import DATA_FOLDER, build, keys, search, unique_name, write_lines


def run_cli(module_func: str, *args: str, stdin: str | None = None):
    """Run an entry point the way its console script does, in a subprocess."""
    module, func = module_func.split(":")
    code = f"import sys; from {module} import {func}; sys.exit({func}())"
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=os.environ.copy(),  # carries the sandboxed HOME / ASKUR_DATA_FOLDER
        timeout=60,
    )


def test_cli_build_and_search(tmp_path):
    name = unique_name()
    src = write_lines(tmp_path / "in.txt", ["hello;greeting", "help;assist"])
    proc = run_cli("askur.build:main", "-C", name, "-f", str(src))
    assert proc.returncode == 0, proc.stderr

    proc = run_cli("askur.search:main", "-c", name, "-q", "hel*", "--json", "--asc")
    assert proc.returncode == 0, proc.stderr
    lines = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [next(iter(d)) for d in lines] == ["hello", "help"]


def test_cli_build_from_stdin():
    name = unique_name()
    proc = run_cli("askur.build:main", "-C", name, stdin="a;1\nb;2\n")
    assert proc.returncode == 0, proc.stderr
    assert keys(search(name, "*")) == ["a", "b"]


def test_cli_build_custom_separator(tmp_path):
    name = unique_name()
    src = write_lines(tmp_path / "in.tsv", ["a\t1", "b\t2"])
    proc = run_cli("askur.build:main", "-C", name, "-f", str(src), "-F", "\t")
    assert proc.returncode == 0, proc.stderr
    assert keys(search(name, "*")) == ["a", "b"]


def test_cli_search_limit_and_list_output(tmp_path):
    name = build(["a;1", "b;2", "c;3"], tmp_path)
    proc = run_cli("askur.search:main", "-c", name, "-q", "*", "-l", "2", "--list", "--asc")
    assert proc.returncode == 0, proc.stderr
    assert [line.split(":")[0] for line in proc.stdout.splitlines()] == ["a", "b"]


def test_cli_search_exists(tmp_path):
    name = build(["a;1"], tmp_path)
    proc = run_cli("askur.search:main", "-c", name, "-q", "a", "-e")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip().startswith("{'a': ")


def test_get_id(tmp_path):
    name = build(["a;1", "b;2"], tmp_path)
    [found] = search(name, "b")
    key_id = next(iter(found["b"]))
    assert askur.get_id(name, key_id) == {key_id: ["2"]}


def test_rename_collection(tmp_path, capsys):
    old = build(["a;1"], tmp_path)
    new = unique_name("renamed")
    askur.rename_collection(old, new)
    assert not (DATA_FOLDER / old).exists()
    assert keys(search(new, "a")) == ["a"]


def test_rename_refuses_to_overwrite(tmp_path, capsys):
    a = build(["a;1"], tmp_path)
    b = build(["b;1"], tmp_path)
    askur.rename_collection(a, b)
    assert "already exists" in capsys.readouterr().out
    assert keys(search(b, "*")) == ["b"]


def test_remove_collection(tmp_path, capsys):
    name = build(["a;1"], tmp_path)
    askur.remove_collection(name)
    assert not (DATA_FOLDER / name).exists()
    askur.remove_collection(name)
    assert "does not exist" in capsys.readouterr().out


def test_collections_listing(tmp_path):
    name = build(["a;1", "b;2", "c;3"], tmp_path)
    info = askur.collections()
    assert info["data_folder"] == str(DATA_FOLDER)
    [row] = [r for r in info["collections"] if r["name"] == name]
    assert row["count"] == "3"


@pytest.mark.parametrize("sort_by", ["name", "date", "size", "count"])
def test_collections_sorting(tmp_path, sort_by):
    build(["a;1"], tmp_path)
    names = [r["name"] for r in askur.collections(sort_by=sort_by)["collections"]]
    assert len(names) == len(set(names))
