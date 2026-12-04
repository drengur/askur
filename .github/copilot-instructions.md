# Askur Project Instructions

## Overview

Askur is a pure Python library and CLI for fast key-value lookup. Each collection is a LOUDS
(Level-Order Unary Degree Sequence) trie stored in one memory-mapped file, searched without
loading it into memory. It supports exact, case-insensitive, wildcard (`*`, `_`) and fuzzy
(Levenshtein distance 1) search. Python 3.10+, the only runtime dependency is `psutil`, and
there are no compiled extensions.

## Layout

```
src/askur/
  __init__.py       # public helpers + CLI entry points: build_collection, collections, get_id,
                    #   remove/rename_collection, list_collections, list_configuration
  config.py         # load_config() / data_folder(): lazy, cached config loading
  build.py          # Trie builder (input lines -> data.bin) and the askur-build CLI
  search.py         # Search: public search API, sorting/limit/offset, the askur-search CLI
  query_builder.py  # QueryBuilder: parses a query string, classifies it, builds matcher()
  lookup.py         # Lookup: basic, case-insensitive, fuzzy, wildcard and id lookups
  scan.py           # Scanner: mixed literal/wildcard queries, e.g. "h*l_o"
  filemapping.py    # Mapping: mmap of data.bin, rank/select over the bit sections
  map_infos.py      # MapAddressInfo: header cell numbers of each data.bin section
  alphabet.py       # Alphabet: sort order and byte encoding of keys
  watchdog.py       # memory watchdog; runs only while a collection is being built
tests/              # pytest + Hypothesis suite
```

## Data Format

A collection is a single file, `<ASKUR_DATA_FOLDER>/<collection>/data.bin`:

- **Header**: 4-byte big-endian cells indexed by `MapAddressInfo`. The cell for a section holds
  its start offset, and the next cell holds its end.
- **Sections**: `TRIE` (one byte per trie edge, in level order), `SELECT`/`SELECT_SB`
  (child-range bits plus superblocks), `HC`/`HC_SB` ("has children" bits plus superblocks),
  `EOW`/`EOW_SB` (end-of-word bits plus superblocks), `INDEX_VALUE`/`INDEX_VALUE_LENGTH`
  (offset and length of each value in short text), `SHORT_TEXT` (UTF-8 values; a key's multiple
  values are joined by `\x1f`), and `ALPHABET`.
- **Navigation**: `Mapping.calculate_select(n)` returns `[start, end)` of node `n`'s children in
  `TRIE` (`calculate_select(1)` is the root's children). `calculate_hc` and
  `calculate_chr_from_hc` are rank/select over the HC bits, and `is_end_of_word` /
  `get_value_bits_sum` lead from a word end to its value. Superblocks hold cumulative 1-bit
  counts, so rank/select doesn't scan from the start.

### Key Encoding

Keys are stored as bytes, from `Alphabet.convert_str_to_bytes`:

- Characters in `ASKUR_ALPHABET` map to a single byte.
- Other characters are a length byte (2, 3 or 4) followed by that many bytes, e.g.
  `"日"` -> `[2, 0x65, 0xE5]` and `"💊"` -> `[3, 1, 244, 138]`.
- Code that walks the trie must treat a multibyte character as one unit. Fuzzy edits, `_` and
  case folding all work on whole characters, never on individual bytes.

## Search Flow

`Search.search(query)` creates a `QueryBuilder`, which sets `query_type`:

- `basic`: no wildcards. `Lookup` does an exact, case-insensitive (`case_insensitive=True`) or
  fuzzy (`fuzzy_match=True`) lookup.
- `wildcard`: only `*` and `_` (e.g. `*`, `___`). `Lookup._wildcard_search` matches by length.
- `scan`: literals mixed with wildcards. `Search._scan` runs `Scanner`. If the collection has
  multibyte characters, it rescans with each `_` widened to every multibyte length in use.
- `id`: `Search(..., id=n)` with an empty query returns the entry with that id.

Scan results are filtered by `QueryBuilder.matcher()`, a character-level regex, so byte-level
false positives never reach the caller. `\*`, `\_` and `\\` escape wildcards (escaped letters
are stored negated in the byte query). Results are generators of `{key: [values]}`, or
`{key: id}` in exists mode, sorted using the alphabet order.

## Configuration

- Settings come from `~/.config/askur/config.env` (Windows: `%LOCALAPPDATA%\askur\config.env`),
  overridden by environment variables: `ASKUR_DATA_FOLDER`, `ASKUR_ALPHABET`,
  `ASKUR_MEMORY_THRESHOLD`.
- **Importing askur must have no side effects.** Don't call `Config()`, create files or start
  threads at module level. Code that needs a setting calls `load_config()` or `data_folder()`.
  `tests/test_imports.py` enforces this.
- New settings go in `Config.defaults()`. They are appended automatically to existing config
  files.

## Commands

```bash
uv sync                          # dev environment (installs askur editable + dev group)
uv run pytest                    # full suite, ~10 s
HYPOTHESIS_PROFILE=thorough uv run pytest tests/test_properties.py
uv build                         # wheel + sdist into dist/

askur-build -C <name> -f input.txt [-F ";"]     # or pipe input on stdin
askur-search -c <name> -q "h*l_o" [-i] [-z] [-e] [-l N] [--offset N] [--asc|--desc] [--json|--list]
askur-get_id -c <name> --id N
askur-list_collections | askur-list_config | askur-rename -o OLD -n NEW | askur-remove <name>
```

Input to `askur-build` is one `key;value` per line (or keys only). Escape the separator in keys
with `\`.

## Testing Conventions

- `tests/conftest.py` sandboxes `HOME` and `ASKUR_DATA_FOLDER` before importing askur. Tests never
  touch real collections.
- Build collections with `conftest.build(lines, tmp_path)`. Run queries with
  `conftest.search(...)`, which enforces a per-query timeout so a looping query fails instead of
  hanging. Use `escape()` for literal keys that contain `*`, `_` or `\`.
- Check search results against the independent references in `conftest` (`reference_match`,
  `pattern_to_regex`) rather than hardcoding expected output. Add a Hypothesis property in
  `tests/test_properties.py` for new query behaviour.
- Every bug fix gets a regression test. Include multibyte keys (see `MB_KEYS` in
  `tests/test_search.py`) when touching trie traversal.
- CI (`.github/workflows/tests.yml`) runs on Ubuntu with Python 3.10–3.14 and on macOS with 3.14.
  The timeouts use `SIGALRM`, so the suite doesn't run on Windows.

See `DISTRIBUTION.md` for building and releasing.
