import logging
import struct

import pytest

from richchk.editor.chk.decoded_str_section_editor import DecodedStrSectionEditor
from richchk.editor.chk.decoded_strx_section_editor import DecodedStrxSectionEditor
from richchk.editor.chk.decoded_strx_section_generator import (
    DecodedStrxSectionGenerator,
)
from richchk.io.chk.chk_io import ChkIo
from richchk.io.richchk.rich_str_lookup_builder import RichStrLookupBuilder
from richchk.model.chk.str.decoded_str_section import DecodedStrSection
from richchk.transcoder.chk.strings_common import validate_string_encoding
from richchk.transcoder.chk.transcoders.chk_str_transcoder import ChkStrTranscoder
from richchk.transcoder.chk.transcoders.chk_strx_transcoder import ChkStrxTranscoder

from ..str_binary_builder import build_str_binary, build_strx_binary

_UTF8_KOREAN = "신성로마제국"
_CP949_KOREAN = "오픈채팅"
_RAW_STRINGS = [
    b"",
    b"ascii",
    _UTF8_KOREAN.encode("utf-8"),
    _CP949_KOREAN.encode("cp949"),
    b"last",
]
_EXPECTED = ["", "ascii", _UTF8_KOREAN, _CP949_KOREAN, "last"]
_ENCODINGS = ("utf-8", "cp949")

_CASES = [
    pytest.param(ChkStrTranscoder, build_str_binary, DecodedStrSectionEditor, id="STR"),
    pytest.param(
        ChkStrxTranscoder, build_strx_binary, DecodedStrxSectionEditor, id="STRx"
    ),
]


def _add(editor, strings, section):
    if isinstance(editor, DecodedStrSectionEditor):
        return editor.add_strings_to_str_section(strings, section)
    return editor.add_strings_to_strx_section(strings, section)


@pytest.mark.parametrize("transcoder_cls,build,editor_cls", _CASES)
def test_each_string_is_read_with_the_first_encoding_that_accepts_it(
    transcoder_cls, build, editor_cls
):
    section = transcoder_cls().decode(build(_RAW_STRINGS), string_encoding=_ENCODINGS)
    assert section.strings == _EXPECTED
    assert section.encoding == "utf-8"
    assert section.string_encoding_overrides == {3: "cp949"}
    assert section.fallback_encodings == ("cp949",)


@pytest.mark.parametrize("transcoder_cls,build,editor_cls", _CASES)
def test_every_string_is_written_back_with_the_encoding_it_was_read_with(
    transcoder_cls, build, editor_cls
):
    data = build(_RAW_STRINGS)
    section = transcoder_cls().decode(data, string_encoding=_ENCODINGS)
    assert transcoder_cls().encode(section, include_header=False) == data


@pytest.mark.parametrize("transcoder_cls,build,editor_cls", _CASES)
def test_a_string_valid_in_none_of_the_encodings_is_kept_and_an_error_is_logged(
    transcoder_cls, build, editor_cls, caplog
):
    raw_strings = [b"", b"bad \xff byte", _CP949_KOREAN.encode("cp949")]
    data = build(raw_strings)
    with caplog.at_level(logging.ERROR):
        section = transcoder_cls().decode(data, string_encoding=_ENCODINGS)
    messages = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(messages) == 1
    assert "1 strings" in messages[0]
    assert "preserved" in messages[0]
    assert section.strings[1] == "bad \udcff byte"
    assert transcoder_cls().encode(section, include_header=False) == data


@pytest.mark.parametrize("transcoder_cls,build,editor_cls", _CASES)
def test_ids_resolve_to_text_in_the_encoding_of_each_string(
    transcoder_cls, build, editor_cls
):
    section = transcoder_cls().decode(build(_RAW_STRINGS), string_encoding=_ENCODINGS)
    lookup = RichStrLookupBuilder().build_lookup(section)
    found = [
        lookup.get_string_by_id(i + 1).value for i in range(section.number_of_strings)
    ]
    assert found == _EXPECTED


@pytest.mark.parametrize("transcoder_cls,build,editor_cls", _CASES)
def test_a_new_string_uses_the_first_encoding_that_can_represent_it(
    transcoder_cls, build, editor_cls
):
    raw_strings = [b"", b"ascii", _CP949_KOREAN.encode("cp949")]
    section = transcoder_cls().decode(
        build(raw_strings), string_encoding=("cp949", "utf-8")
    )
    assert section.encoding == "cp949"
    new_section = _add(editor_cls(), ["새글", "\U0001f600", "tail"], section)
    assert new_section.string_encoding_overrides == {4: "utf-8"}
    new_data = transcoder_cls().encode(new_section, include_header=False)
    assert "새글".encode("cp949") + b"\0" in new_data
    assert "\U0001f600".encode("utf-8") + b"\0" in new_data
    redecoded = transcoder_cls().decode(new_data, string_encoding=("cp949", "utf-8"))
    assert redecoded == new_section
    lookup = RichStrLookupBuilder().build_lookup(new_section)
    found = [
        lookup.get_string_by_id(i + 1).value
        for i in range(new_section.number_of_strings)
    ]
    assert found == ["", "ascii", _CP949_KOREAN, "새글", "\U0001f600", "tail"]


@pytest.mark.parametrize("transcoder_cls,build,editor_cls", _CASES)
def test_adding_a_string_no_requested_encoding_can_represent_fails_clearly(
    transcoder_cls, build, editor_cls
):
    section = transcoder_cls().decode(
        build(_RAW_STRINGS), string_encoding=("ascii", "cp949")
    )
    with pytest.raises(ValueError, match="cannot be written in the encoding"):
        _add(editor_cls(), ["\U0001f600"], section)


def test_generating_strx_from_str_keeps_each_strings_encoding():
    str_section = ChkStrTranscoder().decode(
        build_str_binary(_RAW_STRINGS), string_encoding=_ENCODINGS
    )
    strx_section = DecodedStrxSectionGenerator.generate_strx_from_str(str_section)
    assert strx_section.string_encoding_overrides == {3: "cp949"}
    assert strx_section.fallback_encodings == ("cp949",)
    data = ChkStrxTranscoder().encode(strx_section, include_header=False)
    assert ChkStrxTranscoder().decode(data, string_encoding=_ENCODINGS).strings == (
        _EXPECTED
    )


def test_a_single_encoding_leaves_no_per_string_encodings():
    section = ChkStrTranscoder().decode(
        build_str_binary(_RAW_STRINGS), string_encoding="cp949"
    )
    assert section.string_encoding_overrides == {}
    assert section.fallback_encodings == ()


def test_a_list_of_encodings_can_be_given_when_decoding_a_whole_chk():
    data = build_str_binary(_RAW_STRINGS)
    chk_bytes = b"STR " + struct.pack("<I", len(data)) + data
    decoded = ChkIo().decode_chk_binary_data(
        chk_bytes, string_encoding=list(_ENCODINGS)
    )
    (section,) = decoded.decoded_chk_sections
    assert isinstance(section, DecodedStrSection)
    assert section.strings == _EXPECTED
    assert ChkIo().encode_chk_to_bytes(decoded) == chk_bytes


@pytest.mark.parametrize(
    "requested,expected",
    [
        (None, None),
        ("auto", None),
        ("CP949", "cp949"),
        (["utf-8"], "utf-8"),
        (["utf-8", "UTF8", "cp949"], ("utf-8", "cp949")),
        (("utf-8", "cp949", "cp1252"), ("utf-8", "cp949", "cp1252")),
    ],
)
def test_string_encodings_are_validated_and_normalized(requested, expected):
    assert validate_string_encoding(requested) == expected


@pytest.mark.parametrize(
    "requested",
    [[], ["utf-8", "auto"], ["utf-8", "not-a-codec"], ["utf-8", "utf-16"]],
)
def test_invalid_string_encoding_lists_are_rejected(requested):
    with pytest.raises(ValueError):
        validate_string_encoding(requested)
