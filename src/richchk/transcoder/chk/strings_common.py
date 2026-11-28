"""Maintain constants and helpers used for working with Strings throughout Starcraft CHK
format.

The CHK format does not record the encoding of the STR/STRx text.  Common encodings are
CP-1252, CP-949, and (Remastered) UTF-8, but anything is possible.  Strings are decoded
and encoded with the "surrogateescape" error handler: any byte that is not valid in the
chosen encoding is kept as a lone surrogate (U+DC80 to U+DCFF) and turned back into the
exact same byte when encoding.  This makes reading and writing lossless whatever the
actual encoding of the map is.
"""
import codecs
import logging
from typing import TYPE_CHECKING, Iterable, NamedTuple, Optional, Sequence, Union

if TYPE_CHECKING:
    from ...model.chk.decoded_string_section import DecodedStringSection

# What a caller may ask for: one encoding, "auto"/None, or an ordered list of encodings
# to try for each string.
StringEncodingRequest = Union[str, Sequence[str], None]
# A request after validation: None to detect, one encoding, or two or more to try.
ResolvedStringEncoding = Union[str, tuple[str, ...], None]

_NULL_TERMINATE_CHAR_FOR_STRING: str = "\x00"
# encoding used for text that is always ASCII, e.g. AI script names and section names
_STRING_ENCODING: str = "utf-8"
# the encoding used for map strings when they are valid UTF-8 (including pure ASCII)
_DEFAULT_MAP_STRING_ENCODING: str = "utf-8"
# the encoding assumed for map strings that are not valid UTF-8.  This is the Western
# ANSI code page of Starcraft 1.16.  Other languages must be given explicitly.
_FALLBACK_MAP_STRING_ENCODING: str = "cp1252"
_STRING_ERROR_HANDLER: str = "surrogateescape"
AUTO_STRING_ENCODING: str = "auto"


def decode_string(raw_string: bytes, encoding: str) -> str:
    """Decode bytes from a string section, never raising on invalid bytes."""
    return raw_string.decode(encoding, _STRING_ERROR_HANDLER)


def encode_string(string: str, encoding: str) -> bytes:
    """Encode a string from a string section, restoring any escaped bytes."""
    return string.encode(encoding, _STRING_ERROR_HANDLER)


def detect_string_encoding(raw_strings: Iterable[bytes]) -> str:
    """Pick the encoding for all the strings of one map.

    The encoding is not stored in the CHK, and only UTF-8 can be reliably detected: it
    has a strict structure, whereas single byte encodings accept any bytes and the CJK
    encodings overlap.  So if every string is valid UTF-8 (this includes ASCII) the map
    is UTF-8, otherwise the Western fallback is assumed.
    """
    try:
        # NUL is valid UTF-8 and never part of a multi byte sequence, so decoding the
        # joined strings is the same as decoding each one.
        b"\0".join(raw_strings).decode("utf-8")
    except UnicodeDecodeError:
        return _FALLBACK_MAP_STRING_ENCODING
    return _DEFAULT_MAP_STRING_ENCODING


def resolve_string_encoding(
    string_encoding: Optional[str], raw_strings: Iterable[bytes]
) -> str:
    """Use the requested encoding, or detect it if None or "auto"."""
    if string_encoding is None or string_encoding == AUTO_STRING_ENCODING:
        return detect_string_encoding(raw_strings)
    return string_encoding


def validate_string_encoding(
    string_encoding: StringEncodingRequest,
) -> ResolvedStringEncoding:
    """Check an encoding requested by a caller, returning its canonical name.

    None and "auto" mean detect the encoding and are returned as None.  A list of
    encodings means each string is decoded with the first one that accepts it, so the
    order matters: put UTF-8 first and single byte encodings (which accept nearly
    anything) last.  Every encoding must be known to Python and must encode ASCII (and
    the NUL terminator) as plain bytes, since strings are split apart on NUL bytes.
    """
    if string_encoding is None or string_encoding == AUTO_STRING_ENCODING:
        return None
    if isinstance(string_encoding, str):
        return _validate_single_string_encoding(string_encoding)
    names: list[str] = []
    for encoding in string_encoding:
        if encoding == AUTO_STRING_ENCODING:
            raise ValueError(
                '"auto" cannot be used in a list of string encodings, '
                "list the encodings to try instead."
            )
        name = _validate_single_string_encoding(encoding)
        if name not in names:
            names.append(name)
    if not names:
        raise ValueError("The list of string encodings is empty.")
    return names[0] if len(names) == 1 else tuple(names)


def _validate_single_string_encoding(string_encoding: str) -> str:
    try:
        name = codecs.lookup(string_encoding).name
    except LookupError as err:
        raise ValueError(f"Unknown string encoding: {string_encoding!r}") from err
    try:
        ascii_compatible = "a\0".encode(name) == b"a\0"
    except (UnicodeEncodeError, LookupError):
        ascii_compatible = False
    if not ascii_compatible:
        raise ValueError(
            f"String encoding {string_encoding!r} is not ASCII compatible, so it cannot "
            f"be used for CHK strings, which are NUL terminated."
        )
    return name


class DecodedStrings(NamedTuple):
    """The strings of a section and how each one was decoded.

    :param strings: the decoded text, in the order of the section.
    :param encoding: the encoding of every string that is not in overrides. It is also
        the encoding used for new strings.
    :param overrides: string index to encoding, only for strings whose encoding is not
        the default. Empty unless several encodings were requested.
    :param fallback_encodings: the other encodings that were requested. New strings that
        the default encoding cannot represent use the first of these that can.
    :param undecodable: how many strings were valid in none of the requested encodings.
        They are decoded with the default one and their invalid bytes are preserved.
    """

    strings: list[str]
    encoding: str
    overrides: dict[int, str]
    fallback_encodings: tuple[str, ...]
    undecodable: int


def decode_strings(
    raw_strings: Sequence[bytes], string_encoding: ResolvedStringEncoding
) -> DecodedStrings:
    """Decode every string of a section, remembering how each one was decoded."""
    if not isinstance(string_encoding, tuple):
        encoding = resolve_string_encoding(string_encoding, raw_strings)
        return DecodedStrings(
            [decode_string(s, encoding) for s in raw_strings], encoding, {}, (), 0
        )
    default = string_encoding[0]
    strings: list[str] = []
    overrides: dict[int, str] = {}
    undecodable = 0
    for index, raw in enumerate(raw_strings):
        if raw.isascii():
            strings.append(raw.decode(default))
            continue
        for encoding in string_encoding:
            try:
                text = raw.decode(encoding)
            except UnicodeDecodeError:
                continue
            if encoding != default:
                overrides[index] = encoding
            strings.append(text)
            break
        else:
            strings.append(decode_string(raw, default))
            undecodable += 1
    return DecodedStrings(strings, default, overrides, string_encoding[1:], undecodable)


def log_undecodable_strings(
    log: logging.Logger, section_name: str, decoded: DecodedStrings
) -> None:
    if decoded.undecodable:
        log.error(
            f"{decoded.undecodable} strings of the {section_name} section are not "
            f"valid in any of the requested encodings "
            f"{[decoded.encoding, *decoded.fallback_encodings]}.  They are read as "
            f"{decoded.encoding} with their invalid bytes preserved, so they are "
            f"written back unchanged, but their text is probably wrong."
        )


def encode_strings(section: "DecodedStringSection") -> list[bytes]:
    """Encode every string of a section, each in the encoding it was decoded with."""
    default = section.encoding
    overrides = section.string_encoding_overrides
    if not overrides:
        return [encode_string(s, default) for s in section.strings]
    return [
        encode_string(s, overrides.get(index, default))
        for index, s in enumerate(section.strings)
    ]


def choose_encoding_for_new_string(text: str, section: "DecodedStringSection") -> str:
    """Pick the encoding for a string being added to a section.

    It is the section's encoding, or else the first other requested encoding that can
    represent the text.
    """
    candidates = (section.encoding, *section.fallback_encodings)
    for encoding in candidates:
        try:
            encode_string(text, encoding)
        except UnicodeEncodeError:
            continue
        return encoding
    raise ValueError(
        f"Cannot add the string {text!r}: it cannot be written in the encoding of the "
        f"map's strings ({', '.join(candidates)}).  Read the map with a "
        f'string_encoding that can represent it, such as "utf-8" or a list like '
        f'["utf-8", "cp949"].'
    )
