"""Unit tests for helpers that don't need a built collection."""

import os
from types import SimpleNamespace

import pytest

from askur.alphabet import Alphabet
from askur.build import Node, Trie
from askur.config import Config


@pytest.mark.parametrize(
    "line, sep, expected",
    [
        ("a;b", ";", ("a", "b")),
        ("a;b;c", ";", ("a", "b;c")),
        ("a", ";", ("a", "")),
        ("a\\;b;c", ";", ("a;b", "c")),
        ("a\\\\;c", ";", ("a", "c")),  # escaped backslash does not escape the separator
        ("a\tb", "\t", ("a", "b")),
        (";b", ";", ("", "b")),
    ],
)
def test_split_line(line, sep, expected):
    fake_trie = SimpleNamespace(field_separator=sep)
    assert Trie.split_line(fake_trie, line) == expected


def test_node_add_index_promotes_single_to_tuple():
    node = Node()
    assert not node.end
    node.add_index(3)
    assert node.end and node.get_indices() == [3]
    node.add_index(3)  # duplicates ignored
    assert node.get_indices() == [3]
    node.add_index(5)
    node.add_index(7)
    node.add_index(5)
    assert node.get_indices() == [3, 5, 7]


def test_node_children():
    node = Node()
    assert not node.has_children
    child = node.get_child(97)
    assert node.has_children
    assert node.get_child(97) is child


@pytest.mark.parametrize(
    "text", ["hello", "café", "þorn", "日本", "💊", "aé日💊", ""]
)
def test_alphabet_bytes_round_trip(text):
    encoded = Alphabet().convert_str_to_bytes(text)
    assert Alphabet.convert_bytes_to_str(list(encoded)) == text


def test_alphabet_multibyte_encoding_format():
    # documented in Alphabet's docstring
    assert list(Alphabet().convert_str_to_bytes("💊")) == [3, 1, 244, 138]


def test_alphabet_add_is_idempotent():
    a = Alphabet()
    size = len(a.alphabet)
    a.add("💊")
    a.add("💊")
    assert len(a.alphabet) == size + 1
    assert a.inv_alphabet[a.get_alphabet_index(ord("💊"))] == ord("💊")


def test_config_file_created_in_sandbox():
    config = Config()
    assert config.config_env_file.startswith(os.environ["HOME"])
    assert os.path.exists(config.config_env_file)


def test_environment_overrides_config_file(monkeypatch):
    monkeypatch.setenv("ASKUR_MEMORY_THRESHOLD", "42")
    assert "ASKUR_MEMORY_THRESHOLD: 42" in Config().list_variables()


@pytest.mark.parametrize("letters", ["a", "abcdefgh", "abcdefghi", "abcdefghijklmnopq"])
def test_calculate_select_last_group_ends_at_trie_end(tmp_path, letters):
    from askur.filemapping import Mapping
    from conftest import build

    name = build([f"{c};{c}" for c in letters], tmp_path)
    with Mapping(name) as m:
        n = len(letters)
        assert m.calculate_select(1) == [0, n]  # the root's children
        for missing in range(2, 20):  # groups that don't exist give an empty range
            start, end = m.calculate_select(missing)
            assert start == end == n


def test_old_config_file_gets_missing_defaults(tmp_path, monkeypatch):
    # a config.env written before ASKUR_MEMORY_THRESHOLD existed
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("ASKUR_MEMORY_THRESHOLD", raising=False)
    env_file = tmp_path / ".config" / "askur" / "config.env"
    env_file.parent.mkdir(parents=True)
    env_file.write_text("ASKUR_ALPHABET=ab\nASKUR_DATA_FOLDER=/tmp/x")  # no trailing newline

    listed = Config().list_variables()

    assert "ASKUR_MEMORY_THRESHOLD: 60" in listed
    assert env_file.read_text().splitlines() == [
        "ASKUR_ALPHABET=ab",
        "ASKUR_DATA_FOLDER=/tmp/x",
        "ASKUR_MEMORY_THRESHOLD=60",
    ]
    Config()  # loading again doesn't append a second copy
    assert env_file.read_text().count("ASKUR_MEMORY_THRESHOLD") == 1
