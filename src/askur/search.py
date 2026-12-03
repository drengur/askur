import sys
import json

from typing import Iterator
from askur.filemapping import Mapping

from askur.query_builder import QueryBuilder as qb


class Search:
    """Search for words in the LOUDS trie."""

    def __init__(
        self,
        collection: str,
        limit: int = 0,
        case_insensitive: bool = False,
        fuzzy_match: bool = False,
        exists: bool = False,
        sort_ascending: bool = False,
        sort_descending: bool = False,
        id: int = -1,
        output_json: bool = False,
        output_list: bool = False,
        offset: int = 0,
    ) -> None:
        assert isinstance(collection, str) and collection, (
            "Collection name must be a non-empty string."
        )
        assert isinstance(limit, int) and limit >= 0, (
            "Limit must be a non-negative integer."
        )
        assert isinstance(case_insensitive, bool), "case_insensitive must be a boolean."
        assert isinstance(fuzzy_match, bool), "fuzzy_match must be a boolean."
        assert collection, "Collection name must be provided."
        assert (output_json and output_list) is False, (
            "Cannot set both output_json and output_list to True."
        )
        assert isinstance(offset, int) and offset >= 0, (
            "Offset must be a non-negative integer."
        )

        self.mmap = Mapping(collection)
        self._fuzzy_match = fuzzy_match
        self._limit = limit or 0  # 0 means no limit
        self._case_insensitive = case_insensitive
        self._collection_name = collection
        self._nr_results = 0
        self._fuzzy_match_query = None
        self._fuzzy_seen: set[str] = set()
        self._exists = self._set_check_if_key_exists(exists)  # check if key exists mode

        self._sort_ascending = sort_ascending
        self._sort_descending = sort_descending
        self._id = id
        self._output_json = output_json
        self._output_list = output_list
        self._offset = offset or 0

        self._max_results = self._limit + self._offset

    def __enter__(self):
        """Enter the runtime context related to this object."""
        return self

    def __exit__(self, exc_type=None, exc_value=None, traceback=None):
        """Exit the runtime context related to this object."""
        self.close()

    def _set_check_if_key_exists(self, value: bool):
        self.mmap.check_if_key_exists = value
        return self.mmap.check_if_key_exists

    def add_result(self, value) -> dict[str, list[str] | int] | None:
        self._nr_results += 1

        key: str
        if self._fuzzy_match:
            key = list(value.keys())[0]
            if key == self._fuzzy_match_query or key in self._fuzzy_seen:
                # Skip the original query word, and words reached by more than one
                # edit (e.g. 'þ' from 'þþ' by deleting either letter)
                self._nr_results -= 1
                return None
            self._fuzzy_seen.add(key)
        if self._exists:
            val: list[str] | int = (
                0
                if not value.values() or not list(value.values())[0]
                else list(value.values())[0][0]
            )
        else:
            val: list[str] = list(value.values())[0]
        key = list(value.keys())[0]
        return {key: val}

    def format_output(self, value) -> str:
        """Format the output based on the current output settings."""
        if not value:
            return ""
        key = list(value.keys())[0]
        val = value[key]

        if self._output_list:
            return self.results_as_list(key, val)
        if self._output_json:
            return self.result_as_json(key, val)
        return {key: val}

    def results_as_list(self, key: str, value: dict[str, list[str] | int]):
        """Convert the search result to a list format."""
        value_str = ""
        if isinstance(value, list):
            value_str = ", ".join(value)
        if isinstance(value, dict):
            value_str = ", ".join(f"{k}: {v}" for k, v in value.items())

        return f"{key}: {value_str}"

    def result_as_json(self, key: str, value: dict[str, list[str] | int]) -> str:
        """Convert the search result to a JSON string."""
        return json.dumps({key: value}, ensure_ascii=False)

    def search_completed(self) -> bool:
        """Check if the search is completed."""
        if self._sort_ascending or self._sort_descending:
            return False

        return self._max_results > 0 and self._nr_results >= self._max_results

    @property
    def count_collection_items(self) -> int:
        """Return the number of items in the collection."""
        return self.mmap.count_items()

    @property
    def start_letters(self) -> list[int]:
        """Return the first letters of all keys in the collection."""
        return self.mmap.get_start_letters()

    @property
    def alphabet(self) -> dict[int, int]:
        """Return the alphabet used in the collection."""
        return self.mmap.get_alphabet()

    @property
    def limit(self) -> int:
        """Return the current limit for search results."""
        return self._limit

    @limit.setter
    def limit(self, value: int) -> None:
        self._limit = value

    @property
    def sort_ascending(self) -> bool:
        """Return whether the search results are sorted in ascending order."""
        return self._sort_ascending

    @property
    def sort_descending(self) -> bool:
        """Return whether the search results are sorted in descending order."""
        return self._sort_descending

    @sort_ascending.setter
    def sort_ascending(self, value: bool) -> None:
        self._sort_descending = False
        self._sort_ascending = value

    @sort_descending.setter
    def sort_descending(self, value: bool) -> None:
        self._sort_ascending = False
        self._sort_descending = value

    @property
    def sort_order(self) -> str:
        """Return the current sort order for the search results."""
        if self._sort_ascending:
            return "ascending"
        if self._sort_descending:
            return "descending"
        return "none"

    @property
    def id(self) -> int:
        """Return the current ID for the search."""
        return self._id

    @id.setter
    def id(self, value: int) -> None:
        self._id = value

    @property
    def max_id(self) -> int:
        """Return the maximum ID in the collection."""
        return self.mmap.max_id()

    @property
    def case_insensitive(self) -> bool:
        """Return whether the search is case insensitive."""
        return self._case_insensitive

    @case_insensitive.setter
    def case_insensitive(self, value: bool) -> None:
        self._case_insensitive = value

    @property
    def fuzzy_match(self) -> bool:
        """Return whether the search uses Levenshtein distance."""
        return self._fuzzy_match

    @fuzzy_match.setter
    def fuzzy_match(self, value: bool) -> None:
        self._fuzzy_match = value

    @property
    def exists(self) -> bool:
        """Return whether the search checks for key existence."""
        return self._exists

    @exists.setter
    def exists(self, value: bool) -> None:
        self._exists = self._set_check_if_key_exists(value)

    @property
    def output_format(self) -> str:
        """Return the current output format for the search results."""
        if self._output_json:
            return "json"
        elif self._output_list:
            return "list"
        return ""

    @output_format.setter
    def output_format(self, value: str) -> None:
        assert value in ("json", "list", ""), "Invalid output format"
        self._output_json = False
        self._output_list = False
        if value == "json":
            self._output_json = True
        elif value == "list":
            self._output_list = True
        else:
            self._output_list = False
            self._output_json = False

    def search(
        self, query_string: str
    ) -> Iterator[dict[str, list[str]] | dict[str, int]]:
        """Search for a word in the trie."""

        # init search state
        self._nr_results = 0
        self._fuzzy_seen: set[str] = set()
        if query_string != "":
            self.id = -1

        qb_instance = qb(
            query_string,
            case_insensitive=self._case_insensitive,
            fuzzy_match=self._fuzzy_match,
            key_exists=self._exists,
            id=self._id,
        )

        if qb_instance.fuzzy_match:
            # to avoid the original query being in the fuzzy match results
            self._fuzzy_match_query = query_string

        if qb_instance.query_type == "scan":
            yield from self.sorted_results(lambda: self._scan(qb_instance))
            return

        from askur.lookup import Lookup

        lookup = Lookup(self, qb_instance)
        yield from self.sorted_results(lookup.lookup)

    def _scan(self, qb_instance) -> Iterator[dict]:
        """Run a scan query.

        The scanner matches bytes, so an unescaped '_' only matches one-byte
        characters. If the collection has multibyte characters, the query is also
        scanned with each '_' replaced by a multibyte character of every length in
        use ('_' -> [n, any byte] * n). Every reported word is checked against the
        query at character level, which also removes byte-level false positives.
        """
        import itertools
        from askur.query_builder import QueryBuilder
        from askur.scan import Scanner

        word_filter = qb_instance.matcher()
        seen: set[int] = set()
        yield from Scanner(qb_instance, self, word_filter, seen).start_scan()

        mb_sizes = sorted({ord(c) for c in self.alphabet} & {2, 3, 4})
        query = qb_instance.sanitized_query
        underscores = [i for i, c in enumerate(query) if c == QueryBuilder.UNDERSCORE]
        if not mb_sizes or not underscores:
            return

        for sizes in itertools.product([1] + mb_sizes, repeat=len(underscores)):
            if all(size == 1 for size in sizes):
                continue  # the plain query, already scanned
            variant: list[int] = []
            replacement = dict(zip(underscores, sizes))
            for i, c in enumerate(query):
                size = replacement.get(i, 1)
                if size == 1:
                    variant.append(c)
                else:
                    variant.extend([size] + [QueryBuilder.UNDERSCORE] * size)
            variant_qb = QueryBuilder(
                qb_instance.original_query,
                case_insensitive=self._case_insensitive,
                byte_query=variant,
            )
            if variant_qb.query_type != "scan":
                continue
            yield from Scanner(variant_qb, self, word_filter, seen).start_scan()
            if self.search_completed():
                return

    def sorted_results(self, method) -> Iterator[dict[str, list[str]] | dict[str, int]]:
        """Return the search results sorted by key."""
        results = list(method())
        if not results:
            return iter([])

        # returns a single item if the id is specified
        if self._id > -1:
            return iter([self.format_output(res) for res in results])

        # Rank of each letter in the collection's alphabet. Upper and lower case
        # sort together, but a collection only stores the letters it uses, so the
        # lowercase form may be missing; fall back to the letter itself then.
        rank = {c: i for i, c in enumerate(self.alphabet)}

        def char_rank(c: str) -> int:
            if ord(c) >= 255:
                return -1
            lower = c.casefold()
            return rank.get(lower, rank.get(c, -1)) if len(lower) == 1 else rank.get(c, -1)

        def key_func(item):
            return [char_rank(c) for c in next(iter(item))]

        if self._sort_descending:
            results = sorted(
                results,
                key=key_func,
                reverse=True,
            )
        if self._sort_ascending:
            results = sorted(
                results,
                key=key_func,
            )

        if self._offset > 0 and self._offset < len(results) and self._limit == 0:
            results = results[self._offset :]
        elif self._offset > 0 and self._offset >= len(results):
            results = []
        elif self._offset > 0 and self._offset < len(results) and self._limit > 0:
            results = results[self._offset : self._offset + self._limit]
        elif self._offset == 0 and self._limit > 0:
            results = results[: self._limit]
        return iter([self.format_output(res) for res in results])

    def close(self):
        """Close the memory-mapped file."""
        if self.mmap:
            self.mmap.close()


def main():
    """Main entry point for the askur-search CLI command."""
    import argparse
    import signal

    # Handle SIGPIPE for proper pipe behavior (Unix/Linux)
    # Allows silent exit when piping to commands like 'head'
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)

    arg_parser = argparse.ArgumentParser(
        description="Search for a key in a collection of key-value pairs stored in a LOUDS trie."
    )
    arg_parser.add_argument(
        "-c", type=str, required=True, help="The collection to search in."
    )
    arg_parser.add_argument(
        "-q",
        type=str,
        help="The word (query) to search for. Use * for wildcard, _ for any char.",
    )
    arg_parser.add_argument("-l", type=int, help="Limit number of results.", default=0)
    arg_parser.add_argument(
        "-z",
        action="store_true",
        help="Use fuzzy-search (levenshtein distance 1) to find similar words.",
    )
    arg_parser.add_argument(
        "-i",
        "--insensitive",
        action="store_true",
        help="Use case insensitive search.",
    )
    arg_parser.add_argument(
        "-e",
        "--exists",
        action="store_true",
        help="Check if the word exists in the collection.",
    )
    arg_parser.add_argument(
        "--id",
        type=int,
        default=-1,
        help="Return the search results by ID.",
    )
    arg_parser.add_argument("--asc", action="store_true", help="Sort ascending")
    arg_parser.add_argument("--desc", action="store_true", help="Sort descending")
    arg_parser.add_argument(
        "--json", action="store_true", help="Output results in JSON format."
    )
    arg_parser.add_argument(
        "--list", action="store_true", help="Output results as a list."
    )
    arg_parser.add_argument(
        "--offset", "-o", type=int, default=0, help="Offset for search results."
    )

    args = arg_parser.parse_args()

    collection = args.c
    query = args.q
    limit = args.l if args.l > 0 else 0
    fuzzy_match = args.z
    case_insensitive = args.insensitive
    exists = args.exists
    id = args.id if args.id > -1 else -1
    sort_ascending = args.asc
    sort_descending = args.desc
    offset = args.offset

    with Search(
        collection=collection,
        limit=limit,
        case_insensitive=case_insensitive,
        fuzzy_match=fuzzy_match,
        exists=exists,
        sort_ascending=sort_ascending,
        sort_descending=sort_descending,
        id=id,
        output_json=args.json,
        output_list=args.list,
        offset=offset,
    ) as s:
        try:
            for item in s.search(query):
                print(item)
        except BrokenPipeError:
            # Silently exit when pipe is closed (e.g., by 'head')
            s.close()
            sys.exit(0)


if __name__ == "__main__":
    main()
