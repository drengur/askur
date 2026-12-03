import os
import mmap
from pathlib import Path
from dataclasses import dataclass
from askur.alphabet import Alphabet
from askur.config import Config
from askur.map_infos import MapAddressInfo as ma

Config()  # Initialize the global CONFIG variable
A = Alphabet()


@dataclass(frozen=True)
class Section:
    """Represents a section of the memory-mapped file."""

    start: int
    end: int


class Mapping:
    """Class for memory-mapped file access and manipulation."""

    def __init__(self, collection: str) -> None:
        self._file: str = ""
        self._mmap: mmap.mmap = None
        self._view: memoryview = None

        self._trie: Section = None

        self._s_bits: Section = None
        self._s_superblocks: Section = None

        self._hc_bits: Section = None
        self._hc_super_blocks: Section = None

        self._eow_bits: Section = None
        self._eow_sb: Section = None

        self._index_bits: Section = None
        self._index_values_length: Section = None

        self.bits_in_superblock: int = 0
        self.collection: str = collection

        self._short_text: Section = None
        self.alphabet: Section = None

        self._s_chr: Section = None
        self._hc_to_chr: Section = None

        self._check_if_key_exists: bool = False  # are we only checking if key exists?
        self._reversed_lookup: bool = False  # are we looking up suffixes?
        self._has_reversed_index: bool = False  # does the index have reversed entries?

        self.nr_bytes_in_index_block: int = 0
        self._max_index_value: int = 0  # number of (items -1)  in the short text index, used to calculate the number of items in the collection
        self._nr_words: int = 0
        self._bw_byte_size: int = 0  # backwards traversal byte size

        self._load_files()

    def __enter__(self):
        """Enter the runtime context related to this object."""
        return self

    def __exit__(self, exc_type=None, exc_value=None, traceback=None):
        """Ensure that the mmap and file are closed when the object is destroyed
        to avoid memory leaks and file locks"""
        self.close()

    def map_section(self, map_address: int) -> Section:
        """Convert a section slice dictionary to a Section based on the given slice."""
        section_slices = ma.value_slices(map_address)

        start = int.from_bytes(self._mmap[section_slices["start"]], byteorder="big")
        end = int.from_bytes(self._mmap[section_slices["end"]], byteorder="big")

        if end == 0 and start > 0:
            end = self._mmap.size()  # happens when the section is at the end of the file, usually the short text section, which is the last section in the file

        return Section(
            start=start,
            end=end,
        )

    def _load_files(self):
        # Check for environment variable first, then fall back to config file
        data_folder = os.environ.get("ASKUR_DATA_FOLDER")
        assert data_folder is not None, (
            "ASKUR_DATA_FOLDER environment variable is not set. Please update config.py."
        )

        frozen_folder = Path(data_folder) / self.collection
        assert frozen_folder.exists(), (
            f"'{self.collection}' collection does not exist! \nPlease list available collections (askur-list_collections)\nor check the ASKUR_DATA_FOLDER directory: {data_folder}"
        )

        data_filename = Path(frozen_folder) / "data.bin"

        self._file = open(data_filename, "rb")
        self._mmap = mmap.mmap(self._file.fileno(), 0, access=mmap.ACCESS_READ)
        self._view = memoryview(self._mmap)

        # bits in superblock is number of "1"s a single super block contains
        self.bits_in_superblock = int.from_bytes(
            self._mmap[ma.address(ma.BITS_PR_SB)], byteorder="big"
        )

        self._nr_words = int.from_bytes(
            self._mmap[ma.address(ma.NR_WORDS)], byteorder="big"
        )

        self.nr_bytes_in_index_block = int.from_bytes(
            self._mmap[ma.address(ma.BYTES_PR_INDEX_BLOCK)], byteorder="big"
        )
        self._bw_byte_size = int.from_bytes(
            self._mmap[ma.address(ma.BW_BYTE_SIZE)], byteorder="big"
        )

        self.alphabet = self.map_section(ma.ALPHABET)

        self._trie = self.map_section(ma.TRIE)

        self._s_bits = self.map_section(ma.SELECT)
        self._s_superblocks = self.map_section(ma.SELECT_SB)
        self._s_chr = self.map_section(ma.SELECT_FROM_CHR)
        self._hc_to_chr = self.map_section(ma.HC_TO_CHR)

        self._hc_bits = self.map_section(ma.HC)
        self._hc_super_blocks = self.map_section(ma.HC_SB)

        self._eow_bits = self.map_section(ma.EOW)
        self._eow_sb = self.map_section(ma.EOW_SB)

        self._index_bits = self.map_section(ma.INDEX_VALUE)
        self._index_values_length = self.map_section(ma.INDEX_VALUE_LENGTH)

        self._short_text = self.map_section(ma.SHORT_TEXT)

        # how many items are in the trie (max_index is equivalent to row count):
        self._max_index_value = (
            self._index_values_length.end - self._index_values_length.start
        ) // 2 - 1

    def section_slice(
        self, section: Section, start: int, end: int | None = None
    ) -> bytes:
        abs_start = section.start + start
        abs_end = section.end if end is None else section.start + end
        return self._view[abs_start:abs_end]

    def section_bytes(self, section: Section, index: int) -> int:
        return self._view[section.start + index]

    def section_find(
        self, section: Section, needle: bytes, start: int, end: int
    ) -> int:
        pos = self._mmap.find(
            needle,
            section.start + start,
            section.start + (end or section.end - section.start),
        )
        return -1 if pos < 0 else pos - section.start

    @property
    def check_if_key_exists(self) -> bool:
        """Returns True if the search is in 'exists' mode,
        where we only check if the key (the word) exists without returning the value.
        """
        return self._check_if_key_exists

    @check_if_key_exists.setter
    def check_if_key_exists(self, value: bool):
        self._check_if_key_exists = value

    def count_items(self) -> int:
        """Returns the number of items in the index"""
        return self._nr_words

    def max_id(self) -> int:
        """Returns the maximum ID in the index."""
        return self._max_index_value

    def get_start_letters(self) -> list[str]:
        """Get all first letters in any word in the collection. ."""
        return [chr(c) for c in self.get_trie_range(*self.calculate_select(1))]

    def get_alphabet(self) -> list[str]:
        """Get the alphabet used in the collection."""
        return [
            chr(c)
            for c in self.section_slice(
                self.alphabet, 0, self.alphabet.end - self.alphabet.start
            )
        ]

    def calculate_select(self, sum_ones_wanted: int) -> list[int, int]:
        # There are 32 bits/4 bytes in each superblock
        """Returns the index of the first "1" bit in the select array that is equal to sum_ones_wanted
        and the index of the next "1" bit in the select array that is equal to sum_ones_wanted + 1
        """
        res_start_index: int = None
        r_start: int = 7  # the bit position in the byte to start searching from, 7 is the leftmost bit
        superblock_start: int = sum_ones_wanted // self.bits_in_superblock
        start_index: int = 0
        start_byte: int = 0
        extra_bits: int = 0
        start_sum: int = 0
        start_select: int = sum_ones_wanted
        end_select: int = sum_ones_wanted + 1

        nr_letters: int = self._trie.end - self._trie.start
        sb_len: int = self._s_superblocks.end - self._s_superblocks.start
        if superblock_start * 4 > sb_len:
            # past the last superblock: no such group, return an empty range
            return [nr_letters, nr_letters]

        if superblock_start > 0:
            start_index = (
                int.from_bytes(
                    self.section_slice(
                        self._s_superblocks,
                        (superblock_start - 1) * 4,
                        (superblock_start - 1) * 4 + 4,
                    ),
                    byteorder="big",
                    signed=False,
                )
            ) + 1
            start_byte = start_index // 8
            extra_bits = start_index % 8
            r_start = 7 - extra_bits
            start_sum = self.bits_in_superblock * superblock_start
        total_sum: int = start_sum
        loop_index: int = start_index

        if start_sum == sum_ones_wanted:
            res_start_index = start_index - 1

        value: int = 0
        s_bits_len: int = self._s_bits.end - self._s_bits.start
        # The select array marks the start of each group of siblings, but there is
        # no "1" bit after the last group. Its end is the end of the trie
        # (nr_letters), which is used as a virtual closing "1" bit when the select
        # bits run out.

        while start_byte < s_bits_len:
            # read 16 bytes at a time, to reduce the number of calls to section_slice
            end_byte = min(start_byte + 16, s_bits_len)
            chunk = self.section_slice(self._s_bits, start_byte, end_byte)
            start_byte = end_byte

            for value in chunk:
                bit_count = value.bit_count()
                if not value or r_start == 7 and total_sum + bit_count < start_select:
                    total_sum += bit_count
                    loop_index += 8
                    continue

                for i in range(r_start, -1, -1):
                    if value & (1 << i):
                        total_sum += 1
                        if not res_start_index and total_sum == start_select:
                            res_start_index = loop_index
                        if total_sum == end_select:
                            return [res_start_index, loop_index]
                    loop_index += 1
                r_start = 7

        # Ran out of select bits: the wanted group is the last one (or does not
        # exist, which gives an empty range at the end of the trie).
        if res_start_index is None or res_start_index > nr_letters:
            res_start_index = nr_letters
        return [res_start_index, nr_letters]

    def calculate_select_from_index(self, target_index: int) -> int:
        """Calculate the hc index from the given start bit sum."""
        byte_len = self._bw_byte_size
        s_index = max((target_index // (byte_len * 8) - 1) * byte_len, 0)
        hc = int.from_bytes(
            self.section_slice(self._s_chr, s_index, s_index + byte_len),
            byteorder="big",
        )

        sel_start, sel_end = self.calculate_select(hc)
        if sel_start <= target_index < sel_end:
            letter = self.get_trie_range(sel_start, sel_end)[target_index - sel_start]
            return {
                "s_start": sel_start,
                "s_end": sel_end,
                "chr_index": target_index - sel_start,
                "key": letter,
                "hc": hc,
            }
        while True:
            if target_index < sel_start:
                hc -= 1
            elif target_index >= sel_end:
                if target_index - sel_end == 0:
                    hc += 1
                else:
                    hc += (
                        (target_index - sel_end) // 2
                        if target_index - sel_end > 8
                        else 4
                    )

            sel_start, sel_end = self.calculate_select(max(hc, 1))
            if sel_start <= target_index < sel_end:
                letter = self.get_trie_range(sel_start, sel_end)[
                    target_index - sel_start
                ]
                return {
                    "s_start": sel_start,
                    "s_end": sel_end,
                    "chr_index": target_index - sel_start,
                    "key": letter,
                    "hc": hc,
                }

    def calculate_chr_from_hc(self, hc_index: int) -> int:
        """Return the character index of the hc_index-th "1" bit in hc_bits
        (select on the hc array), i.e. the index where calculate_hc() == hc_index.
        Returns -1 if there is no such bit.
        """
        if hc_index <= 0:
            return -1

        # Superblock entry k-1 holds the number of "1" bits in [0, k * bits_in_superblock).
        # Binary search for the last superblock boundary with fewer ones than wanted.
        nr_superblocks = (self._hc_super_blocks.end - self._hc_super_blocks.start) // 4

        def ones_before(k: int) -> int:
            if k == 0:
                return 0
            return int.from_bytes(
                self.section_slice(self._hc_super_blocks, (k - 1) * 4, k * 4),
                byteorder="big",
                signed=False,
            )

        lo, hi = 0, nr_superblocks
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if ones_before(mid) < hc_index:
                lo = mid
            else:
                hi = mid - 1

        bitsum = ones_before(lo)
        index = lo * self.bits_in_superblock
        for value in self.section_slice(self._hc_bits, index // 8):
            if not value or bitsum + value.bit_count() < hc_index:
                bitsum += value.bit_count()
                index += 8
                continue
            for i in range(7, -1, -1):
                if value & (1 << i):
                    bitsum += 1
                    if bitsum == hc_index:
                        return index
                index += 1
        return -1

    def calculate_hc(self, end_request_index: int) -> int:
        """what is the total number of "1" bits in hc_bits from 0 to end_request_index?
        Returns the total sum (number) of "1" bits in hc_bits from 0 to end_request_index
        """
        bits_in_byte: int = 8
        superblock_start: int = end_request_index // self.bits_in_superblock
        start_block: int = 0
        index: int = 0
        bitsum: int = 0
        superblock_bytes: bytes = b""
        if superblock_start > 0:
            start_block = superblock_start * self.bits_in_superblock // bits_in_byte
            superblock_bytes = self.section_slice(
                self._hc_super_blocks,
                (superblock_start - 1) * 4,
                (superblock_start - 1) * 4 + 4,
            )
            bitsum = int.from_bytes(
                superblock_bytes,
                byteorder="big",
                signed=False,
            )
            index = superblock_start * self.bits_in_superblock
        end_block: int = start_block + self.bits_in_superblock // bits_in_byte + 1
        # we have already calculated the sum from 0 to start_block -1
        # now we need the sum from start_block to end_request_index
        for value in self.section_slice(self._hc_bits, start_block, end_block):
            if not value:
                index += 8
                continue

            for i in range(7, -1, -1):
                if value & (1 << i):
                    bitsum += 1
                    if index == end_request_index:
                        return bitsum
                index += 1
                if index > end_request_index:
                    return 0
        return 0  # no heads/childen found, return 0

    def calculate__hc_index_from_bitsum(self, hc_bitsum: int) -> int:
        """Calculate the character index from the given hc_bitsum."""

        start_block: int = hc_bitsum // self.bits_in_superblock
        rest_bits: int = hc_bitsum - start_block * self.bits_in_superblock
        index = start_block * self.bits_in_superblock
        for value in self.section_slice(
            self._hc_bits,
            start_block * self.bits_in_superblock // 8,
            (start_block + 4) * self.bits_in_superblock // 8,
        ):
            if not value:
                index += 8
                continue

            for i in range(7, -1, -1):
                index += 1
                if value & (1 << i):
                    if rest_bits == 0:
                        return index
                    rest_bits -= 1

        return -1  # start_block * self.bits_in_superblock + rest_bits

    def has_child(self, index: int) -> bool:
        """Returns True if node has child = '1'"""
        value: int = (
            self.section_bytes(self._hc_bits, 0)
            if index < 9
            else self.section_bytes(self._hc_bits, index // 8)
        )
        return value & (1 << (7 - index % 8)) > 0

    def scan_trie(self, start: int, pattern: bytes):
        """Returns the index of trie where the pattern appears"""
        return self.section_find(self._trie, bytes([pattern]), start, None)

    def get_trie_range(self, start: int, end: int) -> list[int]:
        """Returns the range of letters (bytes) in the mmaped trie"""
        return list(self.section_slice(self._trie, start, end))

    def get_trie_index_of(self, start: int, end: int, letter: int) -> int:
        """Returns the index of the of letter in the given range of the mmap"""
        chr_index: int = self.section_find(self._trie, bytes([letter]), start, end)
        return -1 if chr_index < 0 else chr_index - start

    def get_index(self, index_value: int) -> list[int, int]:
        """Skilar gildi í index sem segir til hvar í short text
        er að finna niðurstöðuna sem á að skila til baka
        Skilar einnig lengd textans sem á að skila
        """
        start_idx: int = index_value * self.nr_bytes_in_index_block
        end_idx: int = start_idx + self.nr_bytes_in_index_block

        # short_text index:
        sh_index: int = int.from_bytes(
            self.section_slice(self._index_bits, start_idx, end_idx),
            byteorder="big",
            signed=False,
        )
        # short_text length:
        sh_len: int = int.from_bytes(
            self.section_slice(
                self._index_values_length,
                index_value * self.nr_bytes_in_index_block,
                index_value * self.nr_bytes_in_index_block
                + self.nr_bytes_in_index_block,
            ),
            byteorder="big",
            signed=False,
        )
        return [sh_index, sh_len]

    def is_end_of_word(self, index: int) -> bool:
        """
        Returns True if is end of word, else False
        """
        start_byte: int = index // 8
        extra_bits: int = index % 8
        return (
            self.section_bytes(self._eow_bits, start_byte) & (1 << (7 - extra_bits)) > 0
        )

    def get_value_bits_sum(self, trie_index_value: int) -> int:
        """
        eow_superblock has 4 byte in each block
        Each block in eow_sb stores the number of "1" bits at the beginning of the next block in eow_bits
        """
        # superblock start index
        sb_start_index: int = trie_index_value // 32 * 4 - 4
        sb_end_index: int = sb_start_index + 4

        # superblock bytes
        sb_start_bytes: bytes = (
            0
            if trie_index_value < 32
            else self.section_slice(self._eow_sb, sb_start_index, sb_end_index)
        )

        # nr of "1" bits before the start of the current superblock:
        nr_ones_before: int = (
            0
            if trie_index_value < 32
            else int.from_bytes(sb_start_bytes, byteorder="big", signed=False)
        )
        # number of bits to read in the current eow_bits block:
        nr_rest_bits: int = trie_index_value - sb_end_index * 8

        eow_bytes = self.section_slice(self._eow_bits, sb_end_index, sb_end_index + 4)
        nr_ones: int = self.eow_index(nr_rest_bits, eow_bytes)
        return nr_ones + nr_ones_before - 1

    def eow_index(self, end_index: int, value_bytes: bytes) -> int:
        """Returns the index of the last "1" bit in the given bytes"""
        bitsum: int = 0
        index: int = 0
        i: int = 0

        for value in value_bytes:
            if not value or index + 8 < end_index:
                bitsum += value.bit_count()
                index += 8
                continue
            for i in range(7, -1, -1):
                bitsum += (value >> i) & 1
                if index == end_index:
                    return bitsum
                index += 1
        return bitsum

    def get_result(self, trie_index_value: int) -> list[str]:
        """Returns result of the query"""
        eow_index_value: int = self.get_value_bits_sum(trie_index_value)
        return self.get_by_id(eow_index_value)

    def get_by_id(self, value_index_id: int) -> list[str]:
        """id is the value_sum from the method get_result()"""

        if not 0 <= value_index_id <= self._max_index_value:
            return []
        if self._check_if_key_exists:
            return [value_index_id]

        index_value, text_len = self.get_index(value_index_id)
        return {value_index_id: self.get_short_text(index_value, text_len)}

    def get_short_text(self, index: int, text_len: int) -> list[str]:
        """Returns the short text (the short text is the result = value in key-value mapping)
        Each key can have multiple short texts (values) associated with it.
        """
        res: bytes = bytes(
            self.section_slice(self._short_text, index, index + text_len)
        )
        text_array: list[bytes] = (
            res.split(A.UNIT_SEPARATOR) if A.UNIT_SEPARATOR in res else [res]
        )
        return sorted([txt.decode("utf-8") for txt in text_array])

    def close(self):
        """Closes the mmap and file"""
        if self._view:
            self._view.release()
        if self._mmap:
            self._mmap.close()
        if self._file:
            self._file.close()
