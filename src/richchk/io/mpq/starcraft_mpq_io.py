""""""
import os
import shutil

from ...editor.chk.decoded_strx_section_generator import DecodedStrxSectionGenerator
from ...editor.richchk.rich_chk_editor import RichChkEditor
from ...io.chk.chk_io import ChkIo
from ...io.richchk.richchk_io import RichChkIo
from ...model.chk.str.decoded_str_section import DecodedStrSection
from ...model.chk_section_name import ChkSectionName
from ...model.mpq.stormlib.stormlib_archive_mode import StormLibArchiveMode
from ...model.richchk.rich_chk import RichChk
from ...model.richchk.ver.rich_ver_section import RichVerSection
from ...model.richchk.ver.ver_version import VerVersion
from ...model.richchk.wav.rich_wav_metadata_lookup import RichWavMetadataLookup
from ...mpq.stormlib.stormlib_wrapper import StormLibWrapper
from ...transcoder.chk.strings_common import (
    StringEncodingRequest,
    validate_string_encoding,
)
from ...util.fileutils import CrossPlatformSafeTemporaryNamedFile
from ..richchk.query.chk_query_util import ChkQueryUtil
from .starcraft_audio_files_metadata_io import StarCraftAudioFilesMetadataIo


class StarCraftMpqIo:
    _CHK_MPQ_PATH = "staredit\\scenario.chk"

    def __init__(
        self,
        stormlib_wrapper: StormLibWrapper,
        string_encoding: StringEncodingRequest = None,
    ):
        """
        :param string_encoding: default encoding of the map text when reading maps, e.g.
            "cp949" for a Korean map, or a list like ["utf-8", "cp949"] to read each
            string with the first encoding that accepts it (for maps that mix
            encodings).  If None (or "auto"), it is detected per map: UTF-8 if every
            string is valid UTF-8, otherwise Windows-1252.
        """
        self._stormlib_wrapper = stormlib_wrapper
        self._string_encoding = validate_string_encoding(string_encoding)

    def extract_chk_from_mpq(
        self,
        path_to_starcraft_mpq_file: str,
        outfile: str,
        overwrite_existing: bool = True,
    ) -> None:
        if not os.path.exists(path_to_starcraft_mpq_file):
            raise FileNotFoundError(path_to_starcraft_mpq_file)
        open_result = self._stormlib_wrapper.open_archive(
            path_to_starcraft_mpq_file, StormLibArchiveMode.STORMLIB_READ_ONLY
        )
        self._stormlib_wrapper.extract_file(
            open_result,
            self._CHK_MPQ_PATH,
            outfile,
            overwrite_existing=overwrite_existing,
        )
        self._stormlib_wrapper.close_archive(open_result)

    def read_chk_from_mpq(
        self,
        path_to_starcraft_mpq_file: str,
        string_encoding: StringEncodingRequest = None,
    ) -> RichChk:
        """Read the CHK of a map file into a RichChk.

        :param string_encoding: the encoding of the map text, e.g. "cp949", or a list of
            encodings to try per string such as ["utf-8", "cp949"]. Overrides the
            encoding given to this class. If neither is given (or "auto"), it is
            detected per map: UTF-8 if every string is valid UTF-8, otherwise
            Windows-1252. Bytes that are invalid in the encoding are preserved.
        """
        encoding = (
            validate_string_encoding(string_encoding)
            if string_encoding is not None
            else self._string_encoding
        )
        if not os.path.exists(path_to_starcraft_mpq_file):
            raise FileNotFoundError(path_to_starcraft_mpq_file)
        with CrossPlatformSafeTemporaryNamedFile() as temp_chk_file:
            open_result = self._stormlib_wrapper.open_archive(
                path_to_starcraft_mpq_file, StormLibArchiveMode.STORMLIB_READ_ONLY
            )
            self._stormlib_wrapper.extract_file(
                open_result,
                self._CHK_MPQ_PATH,
                temp_chk_file,
                overwrite_existing=True,
            )
            chk = RichChkIo().decode_chk(
                ChkIo().decode_chk_file(temp_chk_file, string_encoding=encoding)
            )
            self._stormlib_wrapper.close_archive(open_result)
            return chk

    def save_chk_to_mpq(
        self,
        chk: RichChk,
        path_to_base_mpq_file: str,
        path_to_new_mpq_file: str,
        overwrite_existing: bool = False,
    ) -> None:
        if not os.path.exists(path_to_base_mpq_file):
            raise FileNotFoundError(path_to_base_mpq_file)
        if os.path.exists(path_to_new_mpq_file) and not overwrite_existing:
            raise FileExistsError(
                f"Refusing to create new MPQ because it already exists: {path_to_new_mpq_file}"
            )
        with (
            CrossPlatformSafeTemporaryNamedFile() as temp_chk_file,
            CrossPlatformSafeTemporaryNamedFile() as temp_mpq_file,
        ):

            ChkIo().encode_chk_to_file(
                RichChkIo().encode_chk(
                    rich_chk=chk,
                    wav_metadata_lookup=self._build_wav_metadata_lookup(
                        path_to_base_mpq_file
                    ),
                ),
                temp_chk_file,
                force_create=True,
            )
            shutil.copyfile(path_to_base_mpq_file, temp_mpq_file)
            open_result = self._stormlib_wrapper.open_archive(
                temp_mpq_file, StormLibArchiveMode.STORMLIB_WRITE_ONLY
            )
            self._stormlib_wrapper.add_file(
                open_result,
                infile=temp_chk_file,
                path_to_file_in_archive=self._CHK_MPQ_PATH,
                overwrite_existing=True,
            )
            self._stormlib_wrapper.close_archive(
                self._stormlib_wrapper.compact_archive(open_result)
            )
            shutil.copyfile(temp_mpq_file, path_to_new_mpq_file)

    def create_mpq_with_strx(
        self,
        path_to_base_mpq_file: str,
        path_to_new_mpq_file: str,
        overwrite_existing: bool = False,
    ) -> None:
        """Creates a new map file with a new STRx section as a copy of the STR.

        Use this if the map needs string data that is longer than U16 max (~65k
        characters). The original STR is not included in the new map file generated.
        """
        if not os.path.exists(path_to_base_mpq_file):
            raise FileNotFoundError(path_to_base_mpq_file)
        if os.path.exists(path_to_new_mpq_file) and not overwrite_existing:
            raise FileExistsError(
                f"Refusing to create new MPQ because it already exists: {path_to_new_mpq_file}"
            )
        with (
            CrossPlatformSafeTemporaryNamedFile() as temp_chk_file,
            CrossPlatformSafeTemporaryNamedFile() as temp_mpq_file,
        ):
            chk = self.read_chk_from_mpq(path_to_base_mpq_file)
            new_strx_section = DecodedStrxSectionGenerator.generate_strx_from_str(
                ChkQueryUtil.find_only_decoded_section_in_chk(DecodedStrSection, chk)
            )
            new_chk = self._change_to_remastered_ver_version(
                RichChkEditor.remove_chk_sections_by_name(
                    ChkSectionName.STR,
                    RichChkEditor.add_chk_section(new_strx_section, chk),
                )
            )
            ChkIo().encode_chk_to_file(
                RichChkIo().encode_chk(
                    rich_chk=new_chk,
                    wav_metadata_lookup=self._build_wav_metadata_lookup(
                        path_to_base_mpq_file
                    ),
                ),
                temp_chk_file,
                force_create=True,
            )
            shutil.copyfile(path_to_base_mpq_file, temp_mpq_file)
            open_result = self._stormlib_wrapper.open_archive(
                temp_mpq_file, StormLibArchiveMode.STORMLIB_WRITE_ONLY
            )
            self._stormlib_wrapper.add_file(
                open_result,
                infile=temp_chk_file,
                path_to_file_in_archive=self._CHK_MPQ_PATH,
                overwrite_existing=True,
            )
            self._stormlib_wrapper.close_archive(
                self._stormlib_wrapper.compact_archive(open_result)
            )
            shutil.copyfile(temp_mpq_file, path_to_new_mpq_file)

    def _change_to_remastered_ver_version(self, chk: RichChk) -> RichChk:
        """Replace the VER section with the remastered version to use STRx.

        STRx only works if the VER version has value 206, which is Starcraft Remastered
        (1.21) (broodwar)
        """
        remastered_ver = RichVerSection(
            _version=VerVersion.STARCRAFT_REMASTERED_BROODWAR
        )
        return RichChkEditor.add_chk_section(
            remastered_ver,
            RichChkEditor.remove_chk_sections_by_name(ChkSectionName.VER, chk),
        )

    def _build_wav_metadata_lookup(
        self, path_to_base_mpq_file: str
    ) -> RichWavMetadataLookup:
        wav_metadata = StarCraftAudioFilesMetadataIo(
            stormlib_wrapper=self._stormlib_wrapper
        ).extract_all_audio_files_metadata(path_to_base_mpq_file)
        return RichWavMetadataLookup(
            _metadata_by_wav_path={x.path_to_wav_in_mpq: x for x in wav_metadata}
        )
