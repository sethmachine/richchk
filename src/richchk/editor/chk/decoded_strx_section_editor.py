"""Modify an existing DecodedStrxSection to support newly added strings.

This will preserve the existing string IDs and offsets to ensure they are not broken for
all other CHK sections.
"""

import logging
from collections import OrderedDict

from ...model.chk.strx.decoded_strx_section import DecodedStrxSection
from ...transcoder.chk.strings_common import (
    choose_encoding_for_new_string,
    encode_string,
)
from ...transcoder.chk.transcoders.chk_strx_transcoder import ChkStrxTranscoder
from ...util import logger


class DecodedStrxSectionEditor:
    def __init__(self) -> None:
        self.log: logging.Logger = logger.get_logger(DecodedStrxSectionEditor.__name__)

    def add_strings_to_strx_section(
        self, strings_to_add: list[str], decoded_strx_section: DecodedStrxSection
    ) -> DecodedStrxSection:
        unique_strings_to_add = self._make_strings_to_add_unique(
            strings_to_add, decoded_strx_section
        )
        if not unique_strings_to_add:
            self.log.warning(
                "No new strings to add.  Not performing any modifications."
            )
            return decoded_strx_section
        return self._add_strings_to_strx(unique_strings_to_add, decoded_strx_section)

    def _make_strings_to_add_unique(
        self, strings_to_add: list[str], decoded_strx_section: DecodedStrxSection
    ) -> OrderedDict[str, int]:
        """Only add strings not already in the STRx, and which are unique."""
        unique_strings_to_add = OrderedDict()
        already_existing_strings = set(decoded_strx_section.strings)
        for string_to_add in strings_to_add:
            if string_to_add in already_existing_strings:
                self.log.warning(
                    f'The string "{string_to_add}" already exists in the STR section (not adding).'
                )
            else:
                unique_strings_to_add[string_to_add] = 0
        return unique_strings_to_add

    def _add_strings_to_strx(
        self,
        unique_strings_to_add: OrderedDict[str, int],
        decoded_strx_section: DecodedStrxSection,
    ) -> DecodedStrxSection:
        """Add a batch of new strings to the STRx section, producing a new STRx
        section."""

        new_number_of_strings = decoded_strx_section.number_of_strings + len(
            unique_strings_to_add
        )
        # increment the previous offsets by 4 bytes for each new string being added,
        # since we'll be adding exactly 1 more offset
        # each additional offset is u32 / takes 4 bytes of space
        total_offset_increase = len(unique_strings_to_add) * 4
        new_string_offsets = [
            offset + total_offset_increase
            for offset in decoded_strx_section.strings_offsets
        ]
        # where the new string will start in the data
        # the start of the last string plus its length plus one for the null terminator
        # this assumes the offsets are sorted in increasing size, but this doesn't have to be true!
        highest_offset = None
        highest_length = None
        new_overrides = dict(decoded_strx_section.string_encoding_overrides)
        next_index = len(decoded_strx_section.strings)
        for string_to_add in unique_strings_to_add:
            encoding = choose_encoding_for_new_string(
                string_to_add, decoded_strx_section
            )
            if encoding != decoded_strx_section.encoding:
                new_overrides[next_index] = encoding
            next_index += 1
            if highest_offset is None or highest_length is None:
                (
                    highest_offset,
                    highest_length,
                ) = self._find_initial_highest_offset_and_length(decoded_strx_section)
                new_offset = (
                    (highest_offset + total_offset_increase) + highest_length + 1
                )
            else:
                # if they are defined, we use the previous string offset we just added
                # +1 is there to skip the null terminator
                new_offset = highest_offset + highest_length + 1
            new_string_offsets.append(new_offset)
            # set up the next string being added, if any
            highest_offset = new_offset
            highest_length = len(encode_string(string_to_add, encoding))
        return DecodedStrxSection(
            _number_of_strings=new_number_of_strings,
            _string_offsets=new_string_offsets,
            _strings=decoded_strx_section.strings + list(unique_strings_to_add.keys()),
            _encoding=decoded_strx_section.encoding,
            _string_encoding_overrides=new_overrides,
            _fallback_encodings=decoded_strx_section.fallback_encodings,
        )

    def _find_initial_highest_offset_and_length(
        self, decoded_strx_section: DecodedStrxSection
    ) -> tuple[int, int]:
        """Finds the initial highest offset and the byte length of its string to
        determine where to allocate a new string."""
        highest_offset = max(decoded_strx_section.strings_offsets)
        str_binary_data = ChkStrxTranscoder().encode(
            decoded_strx_section, include_header=False
        )
        return highest_offset, str_binary_data.index(0, highest_offset) - highest_offset
