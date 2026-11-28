"""Read and write CHK data.

The CHK is split into several named chunks (hence the file extension, an abbreviation of
CHunK).

Each section begins with an 8-byte header:

u32 Name - A 4-byte string uniquely identifying that chunk's purpose.

u32 Size - The size, in bytes, of the chunk (not including this header) Followed by as
many bytes as 'Size', in a format described below.

Some things to keep in mind about the CHK section:

Invalid sections can exist and will be ignored. While Size is unsigned, it can safely be
a negative value to read a chunk earlier in the file. This allows for "section
stacking", allowing smaller sections to be placed inside of larger ones or duplicate
triggers or units to take less space in the file. All sections will marked "Not
required." are never read by StarCraft and can safely be omitted. However they may or
may not be read by StarEdit, and may cause the map to be unreadable in an editor. Note
"Hybrid", or "Enhanced", maps were introduced in 1.04. They are supported both by
Original StarCraft and Brood War and usually contain sections for both types (e.g., UPGS
and UPGx, TECS and TECx), but both sections aren't necessarily read. Duplicate sections
will overwrite previously defined section data, except where noted. Note this only
applies to those section that pass the specified "validation" parameters, as any section
that does not successfully validate will be ignored
"""

import logging
import os
import struct
from io import BytesIO
from typing import Any, Protocol, Union, cast

from ...model.chk.decoded_chk import DecodedChk
from ...model.chk.decoded_chk_section import DecodedChkSection
from ...model.chk.unknown.decoded_unknown_section import DecodedUnknownSection
from ...model.chk_section_name import ChkSectionName
from ...transcoder.chk.chk_section_transcoder import ChkSectionTranscoder
from ...transcoder.chk.chk_section_transcoder_factory import ChkSectionTranscoderFactory
from ...transcoder.chk.strings_common import (
    ResolvedStringEncoding,
    StringEncodingRequest,
    validate_string_encoding,
)
from ...util import logger

_CHK_SECTION_NAME_NUM_BYTES: int = 4
_CHK_SECTION_TOTAL_BYTES_NUM_BYTES: int = 4
_SECTIONS_THAT_CANNOT_BE_UNKNOWN = (ChkSectionName.STR, ChkSectionName.STRX)


class _ByteStream(Protocol):
    def read(self, num_bytes: int) -> bytes:
        raise NotImplementedError


class ChkIo:
    def __init__(self) -> None:
        self.log: logging.Logger = logger.get_logger(ChkIo.__name__)

    def decode_chk_file(
        self, chk_file_path: str, string_encoding: StringEncodingRequest = None
    ) -> DecodedChk:
        """Decode a CHK file.

        :param string_encoding: the encoding of the text in the STR/STRx section, e.g.
            "cp949" for a Korean map. The CHK does not store this. If None (or "auto"),
            UTF-8 is used if all strings are valid UTF-8, otherwise Windows-1252. Bytes
            that are invalid in the encoding are preserved, so reading then writing
            never changes them.
        """
        encoding = validate_string_encoding(string_encoding)
        with open(chk_file_path, "rb") as f:
            return self._decode_chk_byte_stream(f, encoding)

    def decode_chk_binary_data(
        self, chk_binary_data: bytes, string_encoding: StringEncodingRequest = None
    ) -> DecodedChk:
        """Decode CHK binary data.

        See decode_chk_file for string_encoding.
        """
        encoding = validate_string_encoding(string_encoding)
        return self._decode_chk_byte_stream(BytesIO(chk_binary_data), encoding)

    def encode_chk_to_file(
        self,
        decoded_chk: DecodedChk,
        chk_output_file_path: str,
        force_create: bool = False,
    ) -> None:
        if not force_create and os.path.exists(chk_output_file_path):
            error_msg: str = (
                f"Refusing to overwrite an existing CHK file {chk_output_file_path} "
                f"due to safety issues.  Instead, always make a new CHK file "
                f"when editing to prevent loss of data."
            )
            self.log.error(error_msg)
            raise FileExistsError(error_msg)
        with open(chk_output_file_path, "wb") as f:
            f.write(self.encode_chk_to_bytes(decoded_chk))

    def encode_chk_to_bytes(self, decoded_chk: DecodedChk) -> bytes:
        _encode_header = ChkSectionTranscoder.encode_chk_section_header
        parts: list[Union[bytes, bytearray]] = []
        for decoded_chk_section in decoded_chk.decoded_chk_sections:
            if isinstance(decoded_chk_section, DecodedUnknownSection):
                parts.append(self._encode_unknown_chk_section(decoded_chk_section))
            else:
                transcoder: ChkSectionTranscoder[
                    Any
                ] = ChkSectionTranscoderFactory.make_chk_section_transcoder(
                    decoded_chk_section.section_name()
                )
                section_data = transcoder._encode(decoded_chk_section)
                parts.append(
                    _encode_header(
                        decoded_chk_section.section_name(), len(section_data)
                    )
                )
                parts.append(section_data)
        return b"".join(parts)

    def _decode_chk_byte_stream(
        self,
        chk_byte_stream: _ByteStream,
        string_encoding: ResolvedStringEncoding = None,
    ) -> DecodedChk:
        decoded_chk_sections: list[DecodedChkSection] = []
        maybe_chk_section_name_bytes = chk_byte_stream.read(_CHK_SECTION_NAME_NUM_BYTES)
        while maybe_chk_section_name_bytes != b"":
            maybe_chk_section_size_bytes = chk_byte_stream.read(
                _CHK_SECTION_TOTAL_BYTES_NUM_BYTES
            )
            if (
                len(maybe_chk_section_name_bytes) < _CHK_SECTION_NAME_NUM_BYTES
                or len(maybe_chk_section_size_bytes)
                < _CHK_SECTION_TOTAL_BYTES_NUM_BYTES
            ):
                num_trailing_bytes = len(maybe_chk_section_name_bytes) + len(
                    maybe_chk_section_size_bytes
                )
                self.log.error(
                    f"The CHK ends with {num_trailing_bytes} trailing bytes that are "
                    f"too few for a section header.  "
                    f"Ignoring them, so they are not written back."
                )
                break
            # u32 Name - A 4-byte string uniquely identifying that chunk's purpose.
            # It is kept as raw bytes, so a name that is not text is not altered.
            # u32 Size - The size, in bytes, of the chunk (not including this header)
            chk_section_size_in_bytes = struct.unpack(
                "I", maybe_chk_section_size_bytes
            )[0]
            decoded_chk_sections.append(
                self._decode_chk_binary_data_to_chk_section(
                    maybe_chk_section_name_bytes,
                    chk_byte_stream.read(chk_section_size_in_bytes),
                    string_encoding,
                )
            )
            # get next CHK section name if it exists
            maybe_chk_section_name_bytes = chk_byte_stream.read(
                _CHK_SECTION_NAME_NUM_BYTES
            )
        return DecodedChk(decoded_chk_sections)

    def _decode_chk_binary_data_to_chk_section(
        self,
        chk_section_name_bytes: bytes,
        chk_section_binary_data: bytes,
        string_encoding: ResolvedStringEncoding = None,
    ) -> DecodedChkSection:
        display_name = DecodedUnknownSection.display_name(chk_section_name_bytes)
        chk_section_name = ChkSectionName.get_by_bytes(chk_section_name_bytes)
        if chk_section_name is None:
            self.log.warning(
                f"Unknown CHK section name not found in ChkSectionName enum: "
                f"{display_name}.  "
                f"Will decode as unknown section."
            )
            return self._decode_unknown_chk_section(
                chk_section_name_bytes, chk_section_binary_data
            )
        try:
            transcoder: ChkSectionTranscoder[
                Any
            ] = ChkSectionTranscoderFactory.make_chk_section_transcoder(
                chk_section_name
            )
            if chk_section_name in (ChkSectionName.STR, ChkSectionName.STRX):
                # only the string sections have text of an unspecified encoding
                return cast(
                    DecodedChkSection,
                    cast(Any, transcoder).decode(
                        chk_section_binary_data, string_encoding=string_encoding
                    ),
                )
            return transcoder.decode(chk_section_binary_data)
        except NotImplementedError:
            self.log.error(
                f"CHK section name is available as enum but not registered "
                f"as a transcoder: {display_name}.  "
                f"Will decode as unknown section."
            )
            return self._decode_unknown_chk_section(
                chk_section_name_bytes, chk_section_binary_data
            )
        except Exception as e:
            if chk_section_name in _SECTIONS_THAT_CANNOT_BE_UNKNOWN:
                raise
            self.log.error(
                f"Failed to decode CHK section {display_name!r} "
                f"({len(chk_section_binary_data)} bytes): {type(e).__name__}: {e}.  "
                f"StarCraft ignores invalid sections.  Keeping it as an unknown "
                f"section so its bytes are written back unchanged."
            )
            return self._decode_unknown_chk_section(
                chk_section_name_bytes, chk_section_binary_data
            )

    @classmethod
    def _decode_unknown_chk_section(
        cls, unknown_chk_section_name_bytes: bytes, chk_section_binary_data: bytes
    ) -> DecodedUnknownSection:
        return DecodedUnknownSection(
            unknown_chk_section_name_bytes, chk_section_binary_data
        )

    @classmethod
    def _encode_unknown_chk_section(
        cls, unknown_chk_section: DecodedUnknownSection
    ) -> bytes:
        data = ChkSectionTranscoder.encode_chk_section_header(
            unknown_chk_section.actual_section_name_bytes,
            len(unknown_chk_section.chk_binary_data),
        )
        data += unknown_chk_section.chk_binary_data
        return data
