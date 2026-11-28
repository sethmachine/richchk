"""Provide a common interface for using both STR and STRx."""
from typing import Protocol


class DecodedStringSection(Protocol):
    @property
    def number_of_strings(self) -> int:
        raise NotImplementedError

    @property
    def strings_offsets(self) -> list[int]:
        raise NotImplementedError

    @property
    def strings(self) -> list[str]:
        raise NotImplementedError

    @property
    def encoding(self) -> str:
        raise NotImplementedError

    @property
    def string_encoding_overrides(self) -> dict[int, str]:
        raise NotImplementedError

    @property
    def fallback_encodings(self) -> tuple[str, ...]:
        raise NotImplementedError
