import struct

import pytest

from richchk.model.chk.trig.decoded_player_execution import DecodedPlayerExecution
from richchk.model.chk.trig.decoded_trigger import DecodedTrigger
from richchk.model.richchk.mrgn.rich_mrgn_lookup import RichMrgnLookup
from richchk.model.richchk.richchk_decode_context import RichChkDecodeContext
from richchk.model.richchk.richchk_encode_context import RichChkEncodeContext
from richchk.model.richchk.str.rich_str_lookup import RichStrLookup
from richchk.model.richchk.swnm.rich_swnm_lookup import RichSwnmLookup
from richchk.model.richchk.trig.actions.preserve_trigger_action import PreserveTrigger
from richchk.model.richchk.trig.actions.set_deaths_action import SetDeathsAction
from richchk.model.richchk.trig.conditions.comparators.numeric_comparator import (
    NumericComparator,
)
from richchk.model.richchk.trig.conditions.deaths_condition import DeathsCondition
from richchk.model.richchk.trig.enums.amount_modifier import AmountModifier
from richchk.model.richchk.trig.player_id import PlayerId
from richchk.model.richchk.trig.rich_trig_section import RichTrigSection
from richchk.model.richchk.trig.rich_trigger import RichTrigger
from richchk.model.richchk.unis.unit_id import UnitId
from richchk.model.richchk.uprp.rich_cuwp_lookup import RichCuwpLookup
from richchk.transcoder.chk.transcoders.chk_trig_transcoder import ChkTrigTranscoder
from richchk.transcoder.richchk.transcoders.richchk_trig_transcoder import (
    RichChkTrigTranscoder,
)

_FLAGS_OFFSET = 16 * 20 + 64 * 32


def _decode_context() -> RichChkDecodeContext:
    return RichChkDecodeContext(
        _rich_str_lookup=RichStrLookup(_string_by_id_lookup={}, _id_by_string_lookup={})
    )


def _encode_context(optimize: bool) -> RichChkEncodeContext:
    return RichChkEncodeContext(
        _rich_str_lookup=RichStrLookup(
            _string_by_id_lookup={}, _id_by_string_lookup={}
        ),
        _rich_mrgn_lookup=RichMrgnLookup(
            _location_by_id_lookup={}, _id_by_location_lookup={}
        ),
        _rich_swnm_lookup=RichSwnmLookup(
            _switch_by_id_lookup={}, _id_by_switch_lookup={}
        ),
        _rich_cuwp_lookup=RichCuwpLookup(_cuwp_by_id_lookup={}, _id_by_cuwp_lookup={}),
        _optimize=optimize,
    )


def _trigger(amount: int, execution_flags: int) -> RichTrigger:
    return RichTrigger(
        _conditions=[
            DeathsCondition(
                _group=PlayerId.PLAYER_8,
                _unit=UnitId.ZERG_SCOURGE,
                _comparator=NumericComparator.AT_LEAST,
                _amount=amount,
            )
        ],
        _actions=[
            SetDeathsAction(
                _group=PlayerId.PLAYER_1,
                _unit=UnitId.ZERG_SCOURGE,
                _amount=amount,
                _amount_modifier=AmountModifier.SET_TO,
            ),
            PreserveTrigger(),
        ],
        _players={PlayerId.PLAYER_1},
        _execution_flags=execution_flags,
    )


def _encode_bytes(triggers: list[RichTrigger], optimize: bool) -> bytes:
    section = RichTrigSection(_triggers=triggers)
    decoded = RichChkTrigTranscoder().encode(section, _encode_context(optimize))
    return bytes(ChkTrigTranscoder().encode(decoded, include_header=False))


def _flags_written(data: bytes, trigger_index: int) -> int:
    start = trigger_index * 2400 + _FLAGS_OFFSET
    return struct.unpack_from("<I", data, start)[0]


@pytest.mark.parametrize("flags", [0, 1, 4, 5, 0xFFFFFFFF])
def test_decode_keeps_the_execution_flags(flags):
    decoded = DecodedTrigger(
        _conditions=[],
        _actions=[],
        _player_execution=DecodedPlayerExecution(
            _execution_flags=flags,
            _player_flags=[1] + [0] * 26,
            _current_action_index=0,
        ),
    )
    result = RichChkTrigTranscoder()._decode_trigger(decoded, _decode_context())
    assert result.execution_flags == flags


def test_a_trigger_defaults_to_no_execution_flags():
    assert _trigger(1, 0).execution_flags == 0
    trigger = RichTrigger(_conditions=[], _actions=[], _players={PlayerId.PLAYER_1})
    assert trigger.execution_flags == 0


@pytest.mark.parametrize("optimize", [True, False])
def test_encode_writes_the_execution_flags_back(optimize):
    data = _encode_bytes([_trigger(i, 4) for i in range(1, 6)], optimize)
    assert [_flags_written(data, i) for i in range(5)] == [4] * 5


@pytest.mark.parametrize("optimize", [True, False])
def test_triggers_that_differ_only_in_execution_flags_keep_their_own_flags(optimize):
    flags = [0, 4, 0, 5, 4]
    data = _encode_bytes([_trigger(i + 1, f) for i, f in enumerate(flags)], optimize)
    assert [_flags_written(data, i) for i in range(5)] == flags


def test_optimized_and_unoptimized_encodes_match_with_flags():
    triggers = [_trigger(i, 4 if i % 2 else 0) for i in range(1, 8)]
    assert _encode_bytes(triggers, True) == _encode_bytes(triggers, False)


def test_a_uniform_batch_after_a_different_flag_batch_is_not_reused():
    _encode_bytes([_trigger(i, 4) for i in range(1, 6)], True)
    data = _encode_bytes([_trigger(i, 0) for i in range(1, 6)], True)
    assert [_flags_written(data, i) for i in range(5)] == [0] * 5
