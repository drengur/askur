"""Search behaviour against a fixed sample collection."""

import json

import pytest

from askur.search import Search
from conftest import SAMPLE, as_map, build, escape, keys, reference_match, search


# --- exact lookup -----------------------------------------------------------


@pytest.mark.parametrize("key", sorted(SAMPLE))
def test_exact_lookup_returns_all_values(sample, key):
    assert as_map(search(sample, escape(key))) == {key: sorted(SAMPLE[key])}


@pytest.mark.parametrize("query", ["nope", "hel", "helloo", "HELLO", "cafe", "x"])
def test_missing_key_returns_nothing(sample, query):
    assert search(sample, query) == []


def test_exact_lookup_is_case_sensitive_by_default(sample):
    assert keys(search(sample, "hello")) == ["hello"]
    assert keys(search(sample, "Hello")) == ["Hello"]


@pytest.mark.parametrize("query", ["hello", "HELLO", "hElLo"])
def test_case_insensitive_lookup(sample, query):
    result = as_map(search(sample, query, case_insensitive=True))
    assert result == {"hello": SAMPLE["hello"], "Hello": SAMPLE["Hello"]}


def test_case_insensitive_multibyte(sample):
    assert keys(search(sample, "CAFÉ", case_insensitive=True)) == ["café"]
    assert keys(search(sample, "Þorn", case_insensitive=True)) == ["þorn"]


# --- wildcards ----------------------------------------------------------------

WORKING_PATTERNS = [
    "*",
    "**",
    "hel*",
    "w*",
    "*rd",
    "*lo",
    "h*o",
    "*e*",
    "*h*",
    "*or*",
    "*ll*",
    "*l*",  # used to return 'hello' once per 'l'
    "*o",  # used to hang in calculate_chr_from_hc
    "*o*",
    "_*o",
    "*_o",
    "w*d",
    "h*l*o",
    "*þ*",
    "w_rd",
    "h_llo",
    "caf_",  # '_' matches a multibyte character
    "_orn",
    "_*",
    "*_",
    "*_*",
    "_____",
    "hello\\*",  # escaped wildcard is a literal '*'
    "zzz*",
]


@pytest.mark.parametrize("pattern", WORKING_PATTERNS)
def test_wildcards_match_reference(sample, pattern):
    assert as_map(search(sample, pattern)) == reference_match(SAMPLE, pattern)


def test_unescaped_star_in_query_is_a_wildcard(sample):
    assert set(keys(search(sample, "hello*"))) == {"hello", "hello*"}


def test_case_insensitive_wildcard(sample):
    assert set(keys(search(sample, "HEL*", case_insensitive=True))) == {
        "hello",
        "Hello",
        "hello*",
        "help",
    }


# --- exists mode --------------------------------------------------------------


def test_exists_returns_key_id(sample):
    [result] = search(sample, "hello", exists=True)
    assert list(result) == ["hello"]
    assert isinstance(result["hello"], int)


def test_exists_for_missing_key(sample):
    assert search(sample, "nope", exists=True) == []


def test_exists_id_matches_normal_search_id(sample):
    [found] = search(sample, "help")
    [exists] = search(sample, "help", exists=True)
    assert exists["help"] == next(iter(found["help"]))


# --- fuzzy matching -------------------------------------------------------------


@pytest.mark.parametrize(
    "query, expected",
    [
        ("hell", {"hello", "help"}),  # insertion and substitution
        ("word", {"world", "ward"}),  # insertion and substitution
        ("helo", {"hello", "help"}),
    ],
)
def test_fuzzy_match_finds_distance_one(sample, query, expected):
    assert set(keys(search(sample, query, fuzzy_match=True))) == expected


def test_fuzzy_match_excludes_query_itself(sample):
    assert "word" not in keys(search(sample, "word", fuzzy_match=True))


# --- sorting, limit and offset ----------------------------------------------------


@pytest.fixture(scope="module")
def ascending(sample):
    return keys(search(sample, "*", sort_ascending=True))


def test_sort_ascending_returns_every_key(ascending):
    assert sorted(ascending) == sorted(SAMPLE)


def test_sort_ascending_follows_alphabet_order(ascending):
    # Default ASKUR_ALPHABET puts á/é next to a/e and þ after z.
    assert ascending[0] == "café"
    assert ascending[-1] == "þorn"
    assert ascending.index("ward") < ascending.index("word") < ascending.index("world")


def test_sort_descending_is_reverse_of_ascending(sample, ascending):
    descending = keys(search(sample, "*", sort_descending=True))
    # Keys that differ only in case compare equal, so their relative order is free.
    fold = [k.casefold() for k in ascending]
    assert [k.casefold() for k in descending] == fold[::-1]


@pytest.mark.parametrize(
    "limit, offset",
    [(3, 0), (0, 2), (3, 2), (1, 8), (5, 7), (0, 100), (3, 100)],
)
def test_limit_and_offset_slice_sorted_results(sample, ascending, limit, offset):
    result = keys(search(sample, "*", sort_ascending=True, limit=limit, offset=offset))
    end = offset + limit if limit else None
    assert result == ascending[offset:end]


def test_limit_without_sort(sample):
    assert len(search(sample, "*", limit=2)) == 2


def test_setting_one_sort_order_clears_the_other(sample):
    with Search(sample) as s:
        s.sort_ascending = True
        s.sort_descending = True
        assert s.sort_order == "descending"
        s.sort_ascending = True
        assert s.sort_order == "ascending"


# --- output formats -----------------------------------------------------------------


def test_json_output(sample):
    [line] = search(sample, "hello", output_json=True)
    parsed = json.loads(line)
    ((key, by_id),) = parsed.items()
    assert key == "hello"
    assert sorted(next(iter(by_id.values()))) == SAMPLE["hello"]


def test_json_output_keeps_non_ascii(sample):
    [line] = search(sample, "þorn", output_json=True)
    assert "þorn" in line


def test_list_output(sample):
    [line] = search(sample, "help", output_list=True)
    assert isinstance(line, str)
    assert line.startswith("help: ")
    assert "assist" in line


def test_output_format_property(sample):
    with Search(sample) as s:
        assert s.output_format == ""
        s.output_format = "json"
        assert s.output_format == "json"
        s.output_format = "list"
        assert s.output_format == "list"
        s.output_format = ""
        assert s.output_format == ""


# --- lookup by id ----------------------------------------------------------------------


@pytest.mark.parametrize("key", sorted(SAMPLE))
def test_lookup_by_id_round_trips(sample, key):
    [found] = search(sample, escape(key))
    ((key_id, values),) = found[key].items()
    assert search(sample, "", id=key_id) == [{key_id: values}]


def test_ids_are_unique_and_dense(sample):
    ids = sorted(next(iter(item[k])) for item in search(sample, "*") for k in item)
    assert ids == list(range(len(SAMPLE)))


def test_query_resets_id(sample):
    with Search(sample, id=0) as s:
        assert keys(list(s.search("help"))) == ["help"]
        assert s.id == -1


# --- collection metadata -----------------------------------------------------------------


def test_count_collection_items(sample):
    with Search(sample) as s:
        # one per input line, so 'hello' counts twice
        assert s.count_collection_items == sum(len(v) for v in SAMPLE.values())


def test_start_letters(sample):
    with Search(sample) as s:
        assert set(s.start_letters) == {k[0] for k in SAMPLE}


# --- argument validation ------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"collection": ""},
        {"limit": -1},
        {"offset": -1},
        {"output_json": True, "output_list": True},
    ],
)
def test_invalid_arguments_are_rejected(sample, kwargs):
    kwargs.setdefault("collection", sample)
    with pytest.raises(AssertionError):
        Search(**kwargs)


def test_unknown_collection_raises():
    with pytest.raises(Exception):
        Search("does_not_exist")


# --- regressions found by the property tests (minimal reproductions) ---------------


def test_prefix_query_does_not_invent_keys(tmp_path):
    """'0*' used to match the '0' inside 'A0' and report a key '0'."""
    name = build(["A;1", "A0;0"], tmp_path)
    assert search(name, "0*") == []
    assert keys(search(name, "A*")) == ["A", "A0"]


def test_underscore_matching_multibyte_after_complete_key(tmp_path):
    """Used to raise AttributeError: 'Lookup' object has no attribute '_all_mb_queries'."""
    name = build(["0;0", "0日;Z"], tmp_path)
    assert keys(search(name, "0_")) == ["0日"]
    assert keys(search(name, "__")) == ["0日"]


@pytest.mark.parametrize(
    "pattern, expected",
    [("__", {"x日", "日x", "日本"}), ("日_", {"日x", "日本"}), ("_", {"💊"}), ("a_b", {"a💊b"})],
)
def test_underscore_with_multibyte_keys(tmp_path, pattern, expected):
    name = build(["日本;a", "日x;b", "x日;c", "💊;d", "a💊b;e"], tmp_path)
    assert set(keys(search(name, pattern))) == expected


def test_sort_with_uppercase_only_keys(tmp_path):
    """Sorting used to raise ValueError when a letter's lowercase form was unused."""
    name = build(["B;1", "A;0", "Ab;2"], tmp_path)
    assert keys(search(name, "*", sort_ascending=True)) == ["A", "Ab", "B"]
    assert keys(search(name, "*", sort_descending=True)) == ["B", "Ab", "A"]


@pytest.mark.parametrize(
    "pattern, expected",
    [("_B*", ["xB"]), ("__B*", ["yyB"]), ("*_B*", ["xB", "yyB", "zzzB"]), ("*__B*", ["yyB", "zzzB"])],
)
def test_leading_underscores_are_anchored(tmp_path, pattern, expected):
    """'_B*' used to behave like '*_B*' (any number of letters before B)."""
    name = build(["xB;1", "yyB;2", "zzzB;3"], tmp_path)
    assert sorted(keys(search(name, pattern))) == expected


# --- multibyte characters in scans, fuzzy and case-insensitive search -----------

MB_KEYS = ["日;a", "x日y;b", "ab;c", "0日;d", "a日;e", "0x;f", "0日x;g", "Á日;h", "þþ;i", "þ;j"]


@pytest.mark.parametrize("case_insensitive", [False, True])
@pytest.mark.parametrize(
    "pattern, expected",
    [
        ("*e*", set()),  # 'e' is byte 0x65 inside 日 = [2, 0x65, 0xE5]: no match
        ("x*e*", set()),
        ("*0_", {"0x", "0日"}),  # '_' matches a multibyte character in a scan
        ("*0__", {"0日x"}),
        ("*a_", {"ab", "a日"}),
        ("*_y", {"x日y"}),
        ("_日*", {"0日", "0日x", "a日", "x日y", "Á日"}),
    ],
)
def test_scan_with_multibyte_characters(tmp_path_factory, pattern, expected, case_insensitive):
    name = _mb_collection(tmp_path_factory)
    assert set(keys(search(name, pattern, case_insensitive=case_insensitive))) == expected


def test_case_insensitive_underscore_matches_multibyte(tmp_path_factory):
    name = _mb_collection(tmp_path_factory)
    assert keys(search(name, "á_", case_insensitive=True)) == ["Á日"]


def test_fuzzy_on_multibyte_query(tmp_path_factory):
    name = _mb_collection(tmp_path_factory)
    # replacing the whole character 日 (not one of its bytes) gives 'þ'
    assert "þ" in keys(search(name, "日", fuzzy_match=True))


def test_fuzzy_results_are_unique(tmp_path_factory):
    name = _mb_collection(tmp_path_factory)
    found = keys(search(name, "þþ", fuzzy_match=True))
    assert found.count("þ") == 1


def test_backslash_only_escapes_next_character(tmp_path):
    name = build(["ab;1", "abc;2"], tmp_path)
    assert keys(search(name, "a\\b*")) == ["ab", "abc"]


_MB_NAME = None


def _mb_collection(tmp_path_factory):
    global _MB_NAME
    if _MB_NAME is None:
        _MB_NAME = build(MB_KEYS, tmp_path_factory.mktemp("mb"))
    return _MB_NAME
