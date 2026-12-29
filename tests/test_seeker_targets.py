"""Which radars at a SAM site decide the seeker heads of a flight's Shrikes."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from dcs.vehicles import AirDefence

from game.ato.loadouts import Loadout
from game.data.units import UnitClass
from game.data.weapons import Weapon
from game.theater.theatergroundobject import SamGroundObject

HEAD = "NFP_rfgu_type"
MK25, MK37, MK49, MK50 = 5, 7, 9, 10

P19 = (AirDefence.p_19_s_125_sr, UnitClass.SEARCH_RADAR)
FAN_SONG = (AirDefence.SNR_75V, UnitClass.TRACK_RADAR)
LOW_BLOW = (AirDefence.snr_s_125_tr, UnitClass.TRACK_RADAR)
HAWK_TR = (AirDefence.Hawk_tr, UnitClass.TRACK_RADAR)
SA2_LAUNCHER = (AirDefence.S_75M_Volhov, UnitClass.LAUNCHER)
SA8 = (AirDefence.Osa_9A33_ln, UnitClass.SHORAD)
SA13 = (AirDefence.Strela_10M3, UnitClass.SHORAD)


def _site(*units: Any, dead: tuple[Any, ...] = ()) -> Any:
    site: Any = SamGroundObject.__new__(SamGroundObject)
    site.groups = [
        SimpleNamespace(
            units=[
                SimpleNamespace(
                    type=dcs_type,
                    unit_type=SimpleNamespace(unit_class=unit_class),
                    alive=alive,
                )
                for alive, members in ((True, units), (False, dead))
                for dcs_type, unit_class in members
            ]
        )
    ]
    return site


def _shrike() -> Weapon:
    weapon = Weapon.with_clsid("{LAU_34_AGM_45A}")
    assert weapon is not None
    return weapon


def _heads(site: Any, pylons: tuple[int, ...] = (1, 3, 11, 13)) -> list[int]:
    loadout = Loadout("test", {n: _shrike() for n in pylons}, date=None)
    loadout.apply_target_overrides(site)
    return [loadout.pylon_settings[n][HEAD] for n in pylons]


def test_mixed_site_splits_the_heads_on_each_aircraft() -> None:
    site = _site(P19, FAN_SONG, FAN_SONG, LOW_BLOW, LOW_BLOW, SA2_LAUNCHER, SA8)
    assert _heads(site) == [MK49, MK25, MK49, MK25]
    assert _heads(site, (1, 13)) == [MK49, MK25]


def test_sa6_launchers_do_not_take_a_head_from_their_radar() -> None:
    radar = (AirDefence.Kub_1S91_str, UnitClass.SEARCH_TRACK_RADAR)
    launcher = (AirDefence.Kub_2P25_ln, UnitClass.TELAR)
    assert _heads(_site(P19, radar, launcher, launcher)) == [MK49] * 4


def test_a_launcher_with_its_own_radar_still_decides_the_head() -> None:
    sa11 = (AirDefence.SA_11_Buk_LN_9A310M1, UnitClass.TELAR)
    assert _heads(_site(P19, sa11)) == [MK49] * 4


@pytest.mark.parametrize("point_defence", [SA8, SA13])
def test_point_defence_does_not_take_the_head_from_the_main_sam(
    point_defence: Any,
) -> None:
    assert _heads(_site(P19, FAN_SONG, SA2_LAUNCHER, point_defence)) == [MK25] * 4


def test_destroyed_radars_are_ignored() -> None:
    assert _heads(_site(P19, FAN_SONG, dead=(LOW_BLOW,))) == [MK25] * 4


def test_point_defence_then_search_radar_once_guidance_is_dead() -> None:
    assert _heads(_site(P19, SA8, dead=(FAN_SONG,))) == [MK49] * 4
    assert _heads(_site(P19, dead=(FAN_SONG, SA8))) == [MK37] * 4


def test_an_unlisted_guidance_radar_gets_its_share_of_the_broad_head() -> None:
    assert _heads(_site(HAWK_TR, FAN_SONG)) == [MK25, MK50, MK25, MK50]


def test_a_site_without_a_known_radar_keeps_matching_on_every_unit() -> None:
    assert _heads(_site(SA13)) == [MK49] * 4


def test_a_destroyed_site_leaves_the_settings_alone() -> None:
    loadout = Loadout("test", {1: _shrike()}, date=None)
    loadout.apply_target_overrides(_site(dead=(FAN_SONG,)))
    assert loadout.pylon_settings == {}


def test_a_hand_set_head_is_kept_at_a_mixed_site() -> None:
    loadout = Loadout("test", {1: _shrike(), 13: _shrike()}, date=None)
    loadout.pylon_settings[1] = {HEAD: 3}
    loadout.apply_target_overrides(_site(FAN_SONG, LOW_BLOW))
    assert loadout.pylon_settings[1][HEAD] == 3
    assert loadout.pylon_settings[13][HEAD] == MK25


def test_planned_payload_is_split_like_the_generated_one() -> None:
    clsid = "{LAU_34_AGM_45A}"
    payload = [(13, {"clsid": clsid}), (2, {"clsid": ""}), (1, {"clsid": clsid})]
    result = Loadout.adjust_payload_for_target(payload, _site(FAN_SONG, LOW_BLOW))
    heads = {n: d["settings"][HEAD] for n, d in result if d["clsid"]}
    assert heads == {1: MK49, 13: MK25}


def test_other_weapons_do_not_take_a_turn() -> None:
    sparrow = Weapon.with_clsid("{HB_F4E_AIM-7M}")
    assert sparrow is not None
    loadout = Loadout("test", {1: _shrike(), 5: sparrow, 13: _shrike()}, date=None)
    loadout.apply_target_overrides(_site(FAN_SONG, LOW_BLOW))
    assert loadout.pylon_settings[1][HEAD] == MK49
    assert loadout.pylon_settings[13][HEAD] == MK25
    assert 5 not in loadout.pylon_settings
