""" "STR " - String Data.

Required for all versions and all game types (or STRx). Validation: Must be at least 1
byte.

Note, since StarCraft Remastered, the "STRx" section is also possible and it optionally
replaces the STR section.

Note, the encoding of text in the STR section is unspecified. Common encodings are
CP-1252, CP-949, and later, UTF-8, (but anything is possible)

This section contains all the strings in the map.

u16: Number of strings in the section (Default: 1024)

u16[Number of strings]: 1 integer for each string specifying the offset (the spot where
the string starts in the section from the start of it).

Strings: After the offsets, this is where every string in the map goes, one after
another. Each one is terminated by a null character. This section can contain more or
less than 1024 string offsets and will work in Starcraft. By default, the first byte in
Strings is a NUL character, and all unused offsets in the STR section point to this NUL
character. Note that STR sections can be stacked in a similar fashion as MTXM
"""

import dataclasses

from ...chk_section_name import ChkSectionName
from ..decoded_chk_section import DecodedChkSection
from ..decoded_string_section import DecodedStringSection


@dataclasses.dataclass(frozen=True)
class DecodedStrSection(DecodedChkSection, DecodedStringSection):
    # u16: Number of strings in the section (Default: 1024)
    _number_of_strings: int
    # u16[Number of strings]: 1 integer for each string specifying the offset
    # (the spot where the string starts in the section from the start of it).
    _string_offsets: list[int]
    # Strings: After the offsets, this is where every string in the map goes,
    # one after another. Each one is terminated by a null character.
    _strings: list[str]
    # the encoding of the strings in this section.  It is not stored in the CHK so it
    # is detected (or given) when decoding, and is used again when encoding.
    _encoding: str = "utf-8"
    # only when several encodings were requested: the index of each string that is not
    # in the default encoding, and the encoding it was decoded with.  This is how each
    # string is written back in its own encoding.
    _string_encoding_overrides: dict[int, str] = dataclasses.field(default_factory=dict)
    # the other encodings that were requested; a new string that the default encoding
    # cannot represent is written in the first of these that can
    _fallback_encodings: tuple[str, ...] = ()

    @classmethod
    def section_name(cls) -> ChkSectionName:
        return ChkSectionName.STR

    @property
    def number_of_strings(self) -> int:
        return self._number_of_strings

    @property
    def strings_offsets(self) -> list[int]:
        return self._string_offsets

    @property
    def strings(self) -> list[str]:
        return self._strings

    @property
    def encoding(self) -> str:
        return self._encoding

    @property
    def string_encoding_overrides(self) -> dict[int, str]:
        return self._string_encoding_overrides

    @property
    def fallback_encodings(self) -> tuple[str, ...]:
        return self._fallback_encodings
