"""Decode and encode the STRx section which contains all strings in the CHK file."""

import struct
from io import BytesIO

from ....model.chk.strx.decoded_strx_section import DecodedStrxSection
from ....transcoder.chk.chk_section_transcoder import ChkSectionTranscoder
from ....transcoder.chk.chk_section_transcoder_factory import _RegistrableTranscoder
from ....transcoder.chk.strings_common import (
    _FALLBACK_MAP_STRING_ENCODING,
    ResolvedStringEncoding,
    decode_strings,
    encode_strings,
    log_undecodable_strings,
)
from ....util import logger


class ChkStrxTranscoder(
    ChkSectionTranscoder[DecodedStrxSection],
    _RegistrableTranscoder,
    chk_section_name=DecodedStrxSection.section_name(),
):
    def __init__(self) -> None:
        self._log = logger.get_logger(ChkStrxTranscoder.__name__)

    def decode(
        self,
        chk_section_binary_data: bytes,
        string_encoding: ResolvedStringEncoding = None,
    ) -> DecodedStrxSection:
        """Decode the STRx section.

        :param string_encoding: the encoding of the strings. If None (or "auto"), it is
            UTF-8 if every string is valid UTF-8, otherwise Windows-1252. If it is a
            tuple, each string is decoded with the first of those encodings that accepts
            it.
        """
        bytes_stream: BytesIO = BytesIO(chk_section_binary_data)
        num_strings: int = struct.unpack("I", bytes_stream.read(4))[0]
        # Read all offsets at once
        string_offsets = list(
            struct.unpack(f"{num_strings}I", bytes_stream.read(num_strings * 4))
        )
        raw_strings: list[bytes] = []
        # Read bytes until null byte, then decode the full byte sequence
        current_string = bytearray()
        while bytes_stream.tell() != len(chk_section_binary_data):
            char = bytes_stream.read(1)
            if char == b"\0":  # Null terminator
                raw_strings.append(bytes(current_string))
                current_string = bytearray()
            else:
                current_string.extend(char)

        decoded = decode_strings(raw_strings, string_encoding)
        encoding = decoded.encoding
        log_undecodable_strings(self._log, "STRx", decoded)
        if encoding == _FALLBACK_MAP_STRING_ENCODING and string_encoding in (
            None,
            "auto",
        ):
            self._log.warning(
                f"The STRx section strings are not valid UTF-8, so they are assumed to "
                f"be {encoding}.  If this is wrong (e.g. a Korean map), read the map "
                f"with an explicit string encoding."
            )
        return DecodedStrxSection(
            _number_of_strings=num_strings,
            _string_offsets=string_offsets,
            _strings=decoded.strings,
            _encoding=encoding,
            _string_encoding_overrides=decoded.overrides,
            _fallback_encodings=decoded.fallback_encodings,
        )

    def _encode(self, decoded_chk_section: DecodedStrxSection) -> bytes:
        # Pre-calculate total size needed
        header_size = 4  # num_strings (2 bytes)
        offsets_size = decoded_chk_section.number_of_strings * 4  # 2 bytes per offset
        encoded_strings = encode_strings(decoded_chk_section)
        strings_size = sum(len(s) + 1 for s in encoded_strings)  # +1 for null
        total_size = header_size + offsets_size + strings_size

        data = bytearray(total_size)
        offset = 0

        # Write number of strings
        struct.pack_into("I", data, offset, decoded_chk_section.number_of_strings)
        offset += 4

        # Write all offsets
        struct.pack_into(
            f"{decoded_chk_section.number_of_strings}I",
            data,
            offset,
            *decoded_chk_section.strings_offsets,
        )
        offset += offsets_size

        # Write all strings with null terminators
        for encoded in encoded_strings:
            data[offset : offset + len(encoded)] = encoded
            offset += len(encoded)
            data[offset] = 0  # null terminator
            offset += 1

        return bytes(data)
