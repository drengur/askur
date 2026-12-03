"""Property-based tests: build random collections and compare against a plain dict."""

import itertools
import os

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from conftest import as_map, build, pattern_to_regex, reference_match, search

# A deliberately small alphabet, so keys share prefixes and suffixes and the trie
# gets real branching. It mixes ASCII, Latin-1 (single byte, case-foldable) and
# multibyte characters. Wildcard characters are left out of keys here.
KEY_CHARS = "abAB0áÁþ日"
VALUE_CHARS = "xyz XYZ,.-0123ðé"

keys_st = st.text(KEY_CHARS, min_size=1, max_size=6)
values_st = st.text(VALUE_CHARS, min_size=1, max_size=8).map(str.strip).filter(bool)
dataset_st = st.dictionaries(
    keys_st, st.lists(values_st, min_size=1, max_size=3, unique=True),
    min_size=1, max_size=25,
)

# HYPOTHESIS_PROFILE=thorough uv run pytest tests/test_properties.py  for a deeper search
settings.register_profile(
    "default",
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
settings.register_profile("thorough", parent=settings.get_profile("default"), max_examples=1000)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))
SETTINGS = settings()


def to_lines(data: dict[str, list[str]]) -> list[str]:
    return [f"{k};{v}" for k, vs in data.items() for v in vs]


@SETTINGS
@given(data=dataset_st, absent=st.lists(keys_st, max_size=5))
def test_exact_lookup_matches_dict(tmp_path, data, absent):
    name = build(to_lines(data), tmp_path)
    for key, values in data.items():
        assert as_map(search(name, key)) == {key: sorted(values)}
    for key in absent:
        if key not in data:
            assert search(name, key) == []


@SETTINGS
@given(data=dataset_st)
def test_star_returns_everything(tmp_path, data):
    name = build(to_lines(data), tmp_path)
    assert as_map(search(name, "*")) == {k: sorted(v) for k, v in data.items()}


@SETTINGS
@given(data=dataset_st, prefix=st.text(KEY_CHARS, min_size=1, max_size=3))
def test_prefix_wildcard_matches_reference(tmp_path, data, prefix):
    name = build(to_lines(data), tmp_path)
    pattern = prefix + "*"
    assert as_map(search(name, pattern)) == reference_match(data, pattern)


@SETTINGS
@given(data=dataset_st, template=st.text(KEY_CHARS + "_", min_size=1, max_size=6))
def test_underscore_wildcard_matches_reference(tmp_path, data, template):
    name = build(to_lines(data), tmp_path)
    assert as_map(search(name, template)) == reference_match(data, template)


@SETTINGS
@given(data=dataset_st)
def test_case_insensitive_matches_casefold(tmp_path, data):
    name = build(to_lines(data), tmp_path)
    for key in itertools.islice(data, 5):
        expected = {k for k in data if k.casefold() == key.casefold()}
        found = {next(iter(r)) for r in search(name, key.swapcase(), case_insensitive=True)}
        assert found == expected


@SETTINGS
@given(data=dataset_st)
def test_sorted_results_are_ordered_and_complete(tmp_path, data):
    name = build(to_lines(data), tmp_path)
    asc = [next(iter(r)) for r in search(name, "*", sort_ascending=True)]
    desc = [next(iter(r)) for r in search(name, "*", sort_descending=True)]
    assert sorted(asc) == sorted(data)
    assert [k.casefold() for k in desc] == [k.casefold() for k in asc][::-1]


@SETTINGS
@given(
    data=dataset_st,
    pattern=st.text(KEY_CHARS + "*_", min_size=1, max_size=5).filter(
        lambda p: any(c not in "*_" for c in p)
    ),
)
def test_any_wildcard_pattern_matches_reference(tmp_path, data, pattern):
    name = build(to_lines(data), tmp_path)
    assert as_map(search(name, pattern)) == reference_match(data, pattern)


def levenshtein_one(a: str, b: str) -> bool:
    """True if a and b are exactly one insertion, deletion or substitution apart."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1 :] == short for i in range(len(long_)))


@SETTINGS
@given(data=dataset_st, query=keys_st)
def test_fuzzy_match_matches_reference(tmp_path, data, query):
    name = build(to_lines(data), tmp_path)
    found = [next(iter(r)) for r in search(name, query, fuzzy_match=True)]
    assert len(found) == len(set(found)), "duplicate fuzzy results"
    assert set(found) == {k for k in data if levenshtein_one(query, k)}


@SETTINGS
@given(
    data=dataset_st,
    pattern=st.text(KEY_CHARS + "*_", min_size=1, max_size=5).filter(
        lambda p: any(c not in "*_" for c in p)
    ),
)
def test_case_insensitive_wildcards_match_reference(tmp_path, data, pattern):
    name = build(to_lines(data), tmp_path)
    rx = pattern_to_regex(pattern.casefold())
    expected = {k for k in data if rx.fullmatch(k.casefold())}
    found = [next(iter(r)) for r in search(name, pattern, case_insensitive=True)]
    assert len(found) == len(set(found)), "duplicate results"
    assert set(found) == expected


@SETTINGS
@given(data=dataset_st, pattern=st.text("*_", min_size=1, max_size=5))
def test_pure_wildcard_patterns_match_reference(tmp_path, data, pattern):
    name = build(to_lines(data), tmp_path)
    assert as_map(search(name, pattern)) == reference_match(data, pattern)
