from typing import Iterator
from askur.config import Config
from askur.alphabet import Alphabet

Config()  # Initialize the global CONFIG variable
alpha = Alphabet()


class Lookup:
    """Lookup words in the LOUDS trie."""

    def __init__(
        self,
        search_instance,
        query_builder_instance,
    ) -> None:
        self._search = search_instance
        self.mmap = search_instance.mmap
        self._fuzzy_match = query_builder_instance.query.get("fuzzy_match", False)
        self._limit = query_builder_instance.query.get("limit", 0)
        self._case_insensitive = query_builder_instance.query.get(
            "case_insensitive", False
        )
        self._query_type = query_builder_instance.query.get("type", "")
        self._collection_name = search_instance._collection_name
        self._nr_results = 0
        self._query = query_builder_instance.query["query"]
        self._min_word_length = query_builder_instance.query.get("min_length", 0)
        self._max_word_length = query_builder_instance.query.get("max_length", 0)
        if self._fuzzy_match:
            search_instance._fuzzy_find_query = query_builder_instance.query[
                "original_query"
            ]
        self._id = query_builder_instance.query.get("id", 0)

    def _fuzzy_search(self, query: list) -> None:
        """Method to find similar words
        Levenshtein distance of 1 is used to find similar words
        Case folding is applied to find similar words in case insensitive search

        WORD can be transformed into another word by:
        - add a letter
        - remove a letter
        - replace a letter
        """

        # Edit whole characters, not bytes: a multibyte character is its length
        # prefix (2-4) followed by that many bytes.
        chars: list[list[int]] = []
        i = 0
        while i < len(query):
            size = 1 + query[i] if 2 <= query[i] <= 4 else 1
            chars.append(query[i : i + size])
            i += size

        def lookup(new_chars: list[list[int]]):
            return self._lookup(self._flatten_list(new_chars), s_index=1)

        for i in range(len(chars) + 1):
            # add letter between every letter in the word
            # beginning and end as well
            yield from lookup(chars[:i] + [[alpha.UNDERSCORE]] + chars[i:])

        # replace the letter at position n with any letter
        for n in range(len(chars)):
            yield from lookup(chars[:n] + [[alpha.UNDERSCORE]] + chars[n + 1 :])

        # remove the letter at position n
        for n in range(len(chars)) if len(chars) > 1 else []:
            yield from lookup(chars[:n] + chars[n + 1 :])

    def _wildcard_search(self) -> Iterator[dict[str, list[str]]]:
        return self._wildcard_find(
            self._min_word_length, self._max_word_length, s_index=1, chars=0, accumulated=[]
        )

    def _wildcard_find(
        self,
        min_chars: int,
        max_chars: int,
        s_index: int,
        chars: int = 0,
        accumulated: list[int] = None,
        pending: int = 0,
    ) -> Iterator[dict[str, list[str]]]:
        """Search for words using only wildcards ('*' and '_').

        Lengths are counted in characters, not bytes: `chars` is the number of
        complete characters before this trie level and `pending` the number of
        bytes still missing from a multibyte character in progress.
        max_chars == 0 means no upper limit.
        """
        next_query = accumulated[:] if accumulated else []
        s_start, s_end = self.mmap.calculate_select(s_index)

        for idx, i_letter in enumerate(self.mmap.get_trie_range(s_start, s_end)):
            if pending == 0 and 2 <= i_letter <= 4:
                # length prefix: the character is complete after i_letter more bytes
                new_chars, new_pending = chars, i_letter
            elif pending > 0:
                new_chars = chars + 1 if pending == 1 else chars
                new_pending = pending - 1
            else:
                new_chars, new_pending = chars + 1, 0

            if max_chars and new_chars > max_chars:
                continue

            if i_letter in (alpha.UNDERSCORE, alpha.WILDCARD):
                i_letter *= -1

            if (
                new_pending == 0
                and new_chars >= min_chars
                and self.mmap.is_end_of_word(s_start + idx)
            ):
                res = self._search.add_result(
                    {
                        self._query_to_string(
                            next_query + [i_letter]
                        ): self.mmap.get_result(s_start + idx)
                    }
                )
                if res:
                    yield res
            if self._search.search_completed():
                return

            if max_chars and new_chars == max_chars and new_pending == 0:
                continue  # no room for more characters
            nr_hc = self.mmap.calculate_hc(s_start + idx)
            if nr_hc > 0:
                yield from self._wildcard_find(
                    min_chars,
                    max_chars,
                    s_index=nr_hc + 1,
                    chars=new_chars,
                    accumulated=next_query + [i_letter],
                    pending=new_pending,
                )

    def _flatten_list(self, query: list[list[int]]) -> list[int]:
        """helper method to flatten a list of integers."""
        return [
            item
            for sublist in query
            for item in (sublist if isinstance(sublist, list) else [sublist])
        ]

    def _underscore_search(
        self, s_index, query, start
    ) -> Iterator[dict[str, list[str]]]:
        """
        Search for a word in the trie from a given index.
        This method handles the underscore wildcard "_" which matches any single character.
        Args:
            s_index (int): The index of the current node in the trie.
            query (list[list[int]]): The query being searched for, represented as a list of lists of character codes.
            start (int): The starting position in the query to search from.

        Yields:
            dict[str, list[str]]: A dictionary containing the search results for the current query.
        """
        s_start, s_end = self.mmap.calculate_select(s_index)
        chr_range = self.mmap.get_trie_range(s_start, s_end)
        next_query = query[:]
        word_length = len(query) - 1

        for n, i_letter in enumerate(chr_range):
            if i_letter in (alpha.UNDERSCORE, alpha.WILDCARD):
                i_letter *= -1  # Escape the character

            if 2 <= i_letter <= 4:
                # entering multibyte character handling
                # loop through the next n bytes to handle multibyte characters
                nr_hc = self.mmap.calculate_hc(s_start + n)
                next_mb_query = next_query[:]

                rest_mbs = self._get_rest_of_multibyte(nr_hc, i_letter, [i_letter])
                for mbs in rest_mbs:
                    mb_query = next_mb_query[:]
                    mb_query[start] = mbs
                    # flatten the multibyte query:
                    mb_query = self._flatten_list(mb_query)
                    yield from self._lookup(mb_query, s_index, start)

                continue

            if start < word_length and self.mmap.calculate_hc(s_start + n) == 0:
                # if this is not the last character in the query
                # and the character has no head count, skip it
                continue
            next_query[start] = i_letter

            yield from self._lookup(next_query, s_index, start)

    def _get_rest_of_multibyte(
        self, nr_hc: int, i_letter: int, res: list[int], loop_index=0
    ) -> list[list[int]]:
        # Implement the logic to generate multibyte queries based on nr_hc and i_letter
        # args:
        # i_letter is the number of bytes in the multibyte character
        # res is the current state of the multibyte query being generated
        # loop_index keeps track of the current depth in the multibyte character generation

        results = []
        mb_start, mb_end = self.mmap.calculate_select(nr_hc + 1)
        mb_chr_range = self.mmap.get_trie_range(mb_start, mb_end)
        for mb_chr_index, mb_chr in enumerate(mb_chr_range):
            sub_res = res[:]
            if mb_chr in (alpha.UNDERSCORE, alpha.WILDCARD):
                mb_chr *= -1
            sub_res.append(mb_chr)
            nr_hc = self.mmap.calculate_hc(mb_start + mb_chr_index)

            if i_letter - loop_index < 2:
                # last byte of the multibyte character
                results.extend([sub_res[:]])
                continue

            result = self._get_rest_of_multibyte(
                nr_hc=nr_hc,
                i_letter=i_letter,
                res=sub_res[:],
                loop_index=loop_index + 1,
            )
            results.extend(result)
        return results

    def _multibyte_paths(
        self, prefix_index: int, nr_bytes: int
    ) -> Iterator[tuple[list[int], int]]:
        """Yield (bytes, trie index of the last byte) for every complete multibyte
        character in the trie whose length-prefix byte is at prefix_index."""

        def walk(index: int, remaining: int, acc: list[int]):
            if remaining == 0:
                yield acc, index
                return
            nr_hc = self.mmap.calculate_hc(index)
            if nr_hc == 0:
                return
            s_start, s_end = self.mmap.calculate_select(nr_hc + 1)
            for i, byte in enumerate(self.mmap.get_trie_range(s_start, s_end)):
                yield from walk(s_start + i, remaining - 1, acc + [byte])

        yield from walk(prefix_index, nr_bytes, [])

    def _case_insensitive_search(
        self,
        query,
        s_index: int = 1,
        start: int = 0,
        accumulated_word: list[int] | None = None,
        exact_until: int = 0,
    ) -> Iterator[dict[str, list[str]] | dict[str, int]]:
        """Case insensitive lookup. exact_until is the query position up to which
        bytes belong to a multibyte character and must match exactly."""
        accumulated_word = accumulated_word or []
        s_start, s_end = self.mmap.calculate_select(s_index)
        chr_range = self.mmap.get_trie_range(s_start, s_end)
        i_letter = query[start]
        is_underscore = i_letter == alpha.UNDERSCORE and start >= exact_until
        letter = abs(i_letter)  # escaped wildcards are stored negated in the query

        if is_underscore:
            candidates = None  # any character
        elif start < exact_until:
            candidates = {letter}  # byte inside a multibyte character: no case folding
        else:
            candidates = {letter, alpha.case_folding(letter)}
            if 2 <= letter <= 4:
                # length prefix of a multibyte character: its bytes follow
                exact_until = start + 1 + letter

        for idx, chr_value in enumerate(chr_range):
            if candidates is not None and chr_value not in candidates:
                continue
            if is_underscore and 2 <= chr_value <= 4:
                # '_' matches a whole multibyte character, not just its prefix byte
                for mb_bytes, last_index in self._multibyte_paths(
                    s_start + idx, chr_value
                ):
                    yield from self._case_insensitive_continue(
                        query,
                        start,
                        last_index,
                        accumulated_word + [chr_value] + mb_bytes,
                        exact_until,
                    )
                continue
            yield from self._case_insensitive_continue(
                query, start, s_start + idx, accumulated_word + [chr_value], exact_until
            )

    def _case_insensitive_continue(
        self, query, start: int, trie_index: int, accumulated_word: list[int], exact_until: int
    ) -> Iterator[dict[str, list[str]] | dict[str, int]]:
        """Report a match at the end of the query, otherwise descend to the children."""
        if start == len(query) - 1:
            if self.mmap.is_end_of_word(trie_index):
                result = self.mmap.get_result(trie_index)
                res = self._search.add_result(
                    {self._query_to_string(accumulated_word): result}
                )
                if res:
                    yield res
            return
        nr_hc = self.mmap.calculate_hc(trie_index)
        if nr_hc == 0:
            return
        yield from self._case_insensitive_search(
            query, nr_hc + 1, start + 1, accumulated_word, exact_until
        )

    def _lookup(
        self, query: list[int], s_index: int, start: int = 0
    ) -> Iterator[dict[str, list[str]] | dict[str, int]]:
        if self._search.search_completed():
            return
        chr_index: int = -1
        word_length: int = len(query[start:]) - 1
        for n, i_letter in enumerate(query[start:]):
            if i_letter == alpha.UNDERSCORE:
                yield from self._underscore_search(s_index, query, start + n)
                return

            letter = i_letter if i_letter >= 0 else -i_letter
            s_start, s_end = self.mmap.calculate_select(s_index)
            chr_index = self.mmap.get_trie_index_of(s_start, s_end, letter)
            if chr_index == -1:
                # No such letter in the trie range, so we can return
                return
            nr_hc = self.mmap.calculate_hc(s_start + chr_index)
            if nr_hc == 0 and n < word_length:
                # no solution remaining for this path, return early
                return
            s_index = nr_hc + 1

        if self.mmap.is_end_of_word(s_start + chr_index):
            result = self.mmap.get_result(s_start + chr_index)
            word = self._query_to_string(query)
            res = self._search.add_result({word: result})
            if res:
                yield res

    def _query_to_string(self, query) -> str:
        """Convert a query list of integers (ASCII values) back to text."""
        if query is None:
            return ""
        if len(query) > 1 and query[-1] == alpha.WILDCARD:
            # Remove the wildcard from the end of the query, because it is not part of the word
            query = query[:-1][:]

        # Convert negative (escaped) ASCII values back to their original characters
        query = [val if val >= 0 else -val for val in query]
        return alpha.convert_bytes_to_str(query)

    def _get_by_id(self, id: int) -> dict[str, list[str]] | dict[str, int]:
        """Implement the method to get a word by its ID."""
        return self.mmap.get_by_id(id)

    def lookup(self) -> Iterator[dict[str, list[str]] | dict[str, int]]:
        """Lookup a word in the trie."""

        if self._query_type == "wildcard":
            yield from self._wildcard_search()
            return
        if self._query_type == "id":
            yield self._get_by_id(self._id)
            return
        if self._fuzzy_match:
            yield from self._fuzzy_search(self._query)
            return
        if self._case_insensitive:
            yield from self._case_insensitive_search(
                self._query, s_index=1, start=0, accumulated_word=[]
            )
            return
        yield from self._lookup(self._query, 1)
