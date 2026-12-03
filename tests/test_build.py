"""Building collections from input files."""

import askur
from conftest import DATA_FOLDER, as_map, build, keys, search, unique_name, write_lines

import pytest


def test_build_writes_single_data_file(tmp_path):
    name = build(["a;1", "b;2"], tmp_path)
    assert [p.name for p in (DATA_FOLDER / name).iterdir()] == ["data.bin"]


def test_build_missing_input_file_returns_error(tmp_path):
    assert askur.build_collection(unique_name(), str(tmp_path / "missing.txt")) == -1


def test_collection_name_with_space_is_rejected(tmp_path):
    src = write_lines(tmp_path / "in.txt", ["a;1"])
    with pytest.raises(SystemExit):
        askur.build_collection("has space", str(src))


@pytest.mark.parametrize(
    "lines",
    [
        ["a;1", "b"],  # second line has no value although first one does
        ["a", "b;2"],  # second line has a value although first one does not
        ["a;1", ";2"],  # missing key
    ],
)
def test_malformed_input_fails_and_cleans_up(tmp_path, lines):
    name = unique_name()
    src = write_lines(tmp_path / "in.txt", lines)
    askur.build_collection(name, str(src))
    # make_frozen_data catches the error and removes the build files
    assert not (DATA_FOLDER / name / "data.bin").exists()


def test_keys_only_input(tmp_path):
    """A file without values builds a key set; results carry an empty value list."""
    name = build(["alpha", "beta"], tmp_path)
    assert search(name, "*") == [{"alpha": []}, {"beta": []}]
    assert search(name, "alpha") == [{"alpha": []}]
    assert search(name, "gamma") == []


def test_custom_field_separator(tmp_path):
    name = build(["a\tone;two", "b\tthree"], tmp_path, separator="\t")
    assert as_map(search(name, "*")) == {"a": ["one;two"], "b": ["three"]}


def test_value_may_contain_separator(tmp_path):
    name = build(["key;a;b;c", "other;x"], tmp_path)
    assert as_map(search(name, "key")) == {"key": ["a;b;c"]}


def test_escaped_separator_in_key(tmp_path):
    name = build(["a\\;b;value", "other;x"], tmp_path)
    assert as_map(search(name, "a;b")) == {"a;b": ["value"]}


def test_duplicate_lines_are_deduplicated(tmp_path):
    name = build(["k;v", "k;v", "k;w"], tmp_path)
    assert as_map(search(name, "k")) == {"k": ["v", "w"]}


def test_shared_value_between_keys(tmp_path):
    name = build(["a;same", "b;same", "c;other"], tmp_path)
    assert as_map(search(name, "*")) == {"a": ["same"], "b": ["same"], "c": ["other"]}


@pytest.mark.parametrize(
    "lines, expected",
    [
        (["only;one"], {"only": ["one"]}),
        (["a;same", "b;same"], {"a": ["same"], "b": ["same"]}),
        (["key;a;b;c"], {"key": ["a;b;c"]}),
        (["a\\;b;value"], {"a;b": ["value"]}),
        (["x;1", "y;1"], {"x": ["1"], "y": ["1"]}),  # same as the keys-only placeholder
    ],
)
def test_single_distinct_value_is_kept(tmp_path, lines, expected):
    """Regression: values were dropped when the input had only one distinct value."""
    name = build(lines, tmp_path)
    assert as_map(search(name, "*")) == expected


def test_input_order_does_not_matter(tmp_path):
    lines = ["pear;1", "apple;2", "fig;3", "banana;4"]
    a = build(lines, tmp_path)
    b = build(lines[::-1], tmp_path)
    assert as_map(search(a, "*")) == as_map(search(b, "*"))


def test_rebuild_replaces_existing_collection(tmp_path):
    name = unique_name()
    src = write_lines(tmp_path / "first.txt", ["old;1"])
    assert askur.build_collection(name, str(src)) == 0
    src = write_lines(tmp_path / "second.txt", ["new;2"])
    assert askur.build_collection(name, str(src)) == 0
    assert keys(search(name, "*")) == ["new"]


def test_single_entry_collection(tmp_path):
    name = build(["only;one"], tmp_path)
    assert as_map(search(name, "only")) == {"only": ["one"]}
    assert as_map(search(name, "*")) == {"only": ["one"]}
    assert search(name, "other") == []


# Regression test: calculate_select used to loop forever when the last group of
# siblings had no closing bit inside the select array (introduced in 039498c).
@pytest.mark.timeout(5)
@pytest.mark.parametrize("letters", ["abcdefghi", "abcdefghijklmnop"])
def test_root_with_many_children(tmp_path, letters):
    name = build([f"{c};v{c}" for c in letters], tmp_path)
    for c in letters:
        assert as_map(search(name, c)) == {c: [f"v{c}"]}


def test_root_with_eight_children(tmp_path):
    letters = "abcdefgh"
    name = build([f"{c};v{c}" for c in letters], tmp_path)
    for c in letters:
        assert as_map(search(name, c)) == {c: [f"v{c}"]}


def test_characters_outside_default_alphabet(tmp_path):
    lines = ["日本;japan", "emoji💊;pill", "ñandú;rhea", "a.b@c;email"]
    name = build(lines, tmp_path)
    for line in lines:
        key, value = line.split(";")
        assert as_map(search(name, key)) == {key: [value]}


def test_long_keys_and_values(tmp_path):
    key, value = "k" * 500, "v" * 5000
    name = build([f"{key};{value}", "short;s"], tmp_path)
    assert as_map(search(name, key)) == {key: [value]}


@pytest.mark.timeout(10)
def test_larger_collection(tmp_path):
    """Enough entries to span several superblocks."""
    data = {f"word{i:05d}": f"value {i}" for i in range(5000)}
    name = build([f"{k};{v}" for k, v in data.items()], tmp_path)
    for i in (0, 1, 999, 2500, 4999):
        k = f"word{i:05d}"
        assert as_map(search(name, k)) == {k: [data[k]]}
    assert len(search(name, "word01*")) == 1000
    assert search(name, "word5*") == []
