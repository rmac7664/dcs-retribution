"""F-14 navigation points and F-4E waypoint tags for player flights."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from dcs.mapping import Point
from dcs.terrain import Caucasus

from game.ato import navpoints
from game.ato.flightwaypointtype import FlightWaypointType as T
from game.ato.navpoints import (
    NavPoint,
    NavPointChoice,
    phantom_tag,
    tagged_name,
    tomcat_points,
)


def _waypoint(name: str, kind: T, tag: str | None = None) -> Any:
    return SimpleNamespace(name=name, waypoint_type=kind, nav_tag=tag)


@pytest.mark.parametrize(
    "name, kind, expected",
    [
        ("INGRESS", T.INGRESS_STRIKE, "IP"),
        ("TARGET", T.TARGET_POINT, "TGT"),
        ("LANDING", T.LANDING_POINT, "HB"),
        ("DIVERT", T.DIVERT, "ALT"),
        ("NAV", T.NAV, None),
        ("JOIN", T.JOIN, None),
    ],
)
def test_phantom_waypoints_get_their_type_by_default(
    name: str, kind: T, expected: str | None
) -> None:
    assert phantom_tag(_waypoint(name, kind)) == expected


def test_the_players_choice_wins_and_join_split_stay_untagged() -> None:
    assert phantom_tag(_waypoint("NAV", T.NAV, "VIP")) == "VIP"
    assert phantom_tag(_waypoint("INGRESS", T.INGRESS_STRIKE, "")) is None
    assert phantom_tag(_waypoint("SPLIT", T.SPLIT, "VIP")) is None


def test_the_tag_is_added_to_the_name() -> None:
    assert tagged_name("INGRESS", "IP") == "INGRESS IP"
    assert tagged_name("TGT", "TGT") == "TGT"
    assert tagged_name("NAV", None) == "NAV"


def test_tomcat_choices_replace_or_remove_the_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    terrain = Caucasus()
    here, there = Point(0, 0, terrain), Point(1000, 1000, terrain)
    monkeypatch.setattr(
        navpoints,
        "automatic_tomcat_points",
        lambda flight: {
            "IP": NavPoint("IP", "INGRESS", here),
            "HA": NavPoint("HA", "Enemy field", here),
        },
    )
    flight: Any = SimpleNamespace(
        tomcat_points={
            "HA": NavPointChoice("none", None),
            "FP": NavPointChoice("Kutaisi", there),
        }
    )

    assert [(p.code, p.label) for p in tomcat_points(flight)] == [
        ("FP", "Kutaisi"),
        ("IP", "INGRESS"),
    ]


def test_only_a_player_phantom_gets_tagged_names() -> None:
    from dcs.planes import F_16C_50, F_4E_45MC

    from game.missiongenerator.aircraft.waypoints.pydcswaypointbuilder import (
        PydcsWaypointBuilder,
    )

    def name(aircraft: Any, players: int) -> str:
        builder: Any = PydcsWaypointBuilder.__new__(PydcsWaypointBuilder)
        builder.waypoint = SimpleNamespace(
            name="INGRESS",
            custom_name=None,
            waypoint_type=T.INGRESS_STRIKE,
            nav_tag=None,
        )
        builder.flight = SimpleNamespace(
            client_count=players, unit_type=SimpleNamespace(dcs_unit_type=aircraft)
        )
        return builder.dcs_name_for_waypoint()

    assert name(F_4E_45MC, 1) == "INGRESS IP"
    assert name(F_4E_45MC, 0) == "INGRESS"
    assert name(F_16C_50, 1) == "INGRESS"
