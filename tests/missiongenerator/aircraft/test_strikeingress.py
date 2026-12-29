from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from zipfile import ZipFile

import pytest
from dcs import Mission, Point, lua
from dcs.planes import B_52H, F_16C_50, FA_18C_hornet
from dcs.task import Expend, GroundAttack, WeaponType
from dcs.unittype import FlyingType

from game.ato import attackprofile
from game.ato.attackprofile import AttackProfile
from game.ato.flighttype import FlightType
from game.missiongenerator.aircraft.waypoints.strikeingress import (
    StrikeIngressBuilder,
)
from game.utils import Speed, knots, nautical_miles


def test_add_strike_tasks_handles_no_targets() -> None:
    """Regression: a Strike against an objective whose units are all destroyed
    leaves the strike waypoint with no targets. add_strike_tasks must not divide
    by zero (len(units) / len(targets)) and must add no bombing task.
    """
    # Bypass __init__ (needs a full mission/flight); only add_strike_tasks() and
    # the attributes it reads are exercised.
    builder: Any = object.__new__(StrikeIngressBuilder)
    builder.waypoint = MagicMock()
    builder.waypoint.targets = []
    builder.group = MagicMock()
    builder.group.units = [MagicMock()]  # would make the ratio 1 / 0 if reached

    waypoint = MagicMock()
    waypoint.tasks = []

    builder.add_strike_tasks(waypoint)  # must not raise ZeroDivisionError

    assert waypoint.tasks == []


@pytest.mark.parametrize(
    "aircraft, expected_task",
    [(B_52H, "CarpetBombing"), (FA_18C_hornet, "Bombing")],
)
def test_miz_strike_routes_unguided_bombs_by_aircraft(
    tmp_path: Path, aircraft: type[FlyingType], expected_task: str
) -> None:
    mission = Mission()
    start = Point(-320000, 630000, mission.terrain)
    group = mission.flight_group_inflight(
        mission.country("USA"), "Strike", aircraft, start, 3000, maintask=GroundAttack
    )
    ingress = group.add_waypoint(start, altitude=3000, speed=400)
    targets = [
        SimpleNamespace(position=Point(x, start.y, mission.terrain))
        for x in (-318000, -317800, -317400)
    ]
    builder: Any = object.__new__(StrikeIngressBuilder)
    builder.group = group
    builder.package = SimpleNamespace(target=None)
    builder.flight = SimpleNamespace(unit_type=SimpleNamespace(dcs_unit_type=aircraft))
    builder.waypoint = SimpleNamespace(targets=targets)
    builder.register_special_strike_points = MagicMock()
    builder.register_special_ingress_points = MagicMock()
    builder.add_tasks(ingress)

    output = tmp_path / "strike.miz"
    mission.save(str(output))
    with ZipFile(output) as archive:
        data = lua.loads(archive.read("mission").decode("utf-8"))["mission"]
    groups = [
        group
        for country in data["coalition"]["blue"]["country"].values()
        for group in country.get("plane", {}).get("group", {}).values()
    ]
    tasks = groups[0]["route"]["points"][2]["task"]["params"]["tasks"].values()
    guided = [
        task
        for task in tasks
        if task["params"].get("weaponType") == WeaponType.GuidedBombs.value
    ]
    assert [(task["id"], task["params"]["x"]) for task in guided] == [
        ("Bombing", target.position.x) for target in targets
    ]
    unguided = [
        task
        for task in tasks
        if task["params"].get("weaponType") == WeaponType.Bombs.value
    ]
    if expected_task == "CarpetBombing":
        [carpet] = unguided
        assert carpet["id"] == expected_task
        assert carpet["params"]["expend"] == Expend.All.value
        assert carpet["params"]["carpetLength"] == pytest.approx(2000 / 3)
    else:
        assert [(task["id"], task["params"]["x"]) for task in unguided] == [
            (expected_task, target.position.x) for target in targets
        ]


def _toss_builder(targets: int, max_speed: Speed = knots(1200)) -> tuple[Any, Any]:
    mission = Mission()
    start = Point(-320000, 630000, mission.terrain)
    builder: Any = object.__new__(StrikeIngressBuilder)
    builder.group = mission.flight_group_inflight(
        mission.country("USA"),
        "Strike",
        F_16C_50,
        start,
        3000,
        maintask=GroundAttack,
        group_size=2,
    )
    target = object()
    builder.package = SimpleNamespace(target=target, max_standoff_range=lambda: None)
    builder.flight = SimpleNamespace(
        flight_type=FlightType.STRIKE,
        attack_profile=AttackProfile.LOFT,
        is_helo=False,
        client_count=0,
        package=builder.package,
        unit_type=SimpleNamespace(dcs_unit_type=F_16C_50, max_speed=max_speed),
        flight_plan=SimpleNamespace(
            layout=SimpleNamespace(attack_profile="Loft", low_level_height_ft=300)
        ),
    )
    builder.waypoint = SimpleNamespace(
        targets=[
            SimpleNamespace(position=Point(-318000 + i, start.y, mission.terrain))
            for i in range(targets)
        ]
    )
    builder.register_special_ingress_points = MagicMock()
    return builder, builder.group.add_waypoint(start, altitude=90, speed=400)


def test_an_ai_loft_tosses_everything_at_a_lone_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        attackprofile, "munitions_of", lambda flight: ["weapons.bombs.CBU_87"]
    )
    builder, ingress = _toss_builder(targets=1)
    builder.add_tasks(ingress)

    attacks = [task for task in ingress.tasks if "weaponType" in task.params]
    [toss] = attacks
    assert toss.Id == "TossAttack"
    assert toss.params["attackType"] == "Toss"
    assert toss.params["x"] == -318000
    assert toss.params["expend"] == "All"
    assert toss.params["groupAttack"] is True
    assert toss.params["weaponType"] == WeaponType.Bombs.value
    assert toss.params["speed"] == pytest.approx(knots(540).meters_per_second)
    assert ingress.speed == pytest.approx(knots(540).meters_per_second)


def test_an_ai_loft_drops_everything_in_one_pass_at_the_middle_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        attackprofile, "munitions_of", lambda flight: ["weapons.bombs.CBU_87"]
    )
    builder, ingress = _toss_builder(targets=5, max_speed=knots(450))
    builder.add_tasks(ingress)

    attacks = [task for task in ingress.tasks if "weaponType" in task.params]
    [toss] = attacks
    assert toss.Id == "TossAttack"
    assert toss.params["x"] == -317998
    assert toss.params["expend"] == "All"
    # A slower aircraft is not asked for more than it has.
    assert ingress.speed == pytest.approx(knots(450).meters_per_second)


def test_a_loft_with_guided_bombs_keeps_the_level_attack(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        attackprofile, "munitions_of", lambda flight: ["weapons.bombs.GBU_12"]
    )
    builder, ingress = _toss_builder(targets=1)
    builder.add_tasks(ingress)
    attacks = [task for task in ingress.tasks if "weaponType" in task.params]
    assert {task.Id for task in attacks} == {"Bombing"}


@pytest.mark.parametrize(
    "ingress_nm, players, reach, moved",
    [
        (45, 0, None, True),
        (45, 0, nautical_miles(15), True),
        (45, 0, nautical_miles(45), False),  # Launched from the ingress.
        (45, 1, None, False),
        (15, 0, None, False),
    ],
)
def test_ai_low_level_attacks_are_ordered_close_to_the_target(
    monkeypatch: pytest.MonkeyPatch,
    ingress_nm: int,
    players: int,
    reach: Any,
    moved: bool,
) -> None:
    monkeypatch.setattr(
        attackprofile, "munitions_of", lambda flight: ["weapons.bombs.CBU_87"]
    )
    builder, _ = _toss_builder(targets=1)
    builder.flight.client_count = players
    builder.package.max_standoff_range = lambda: reach
    target = builder.waypoint.targets[0].position
    ingress = builder.group.add_waypoint(
        target.point_from_heading(90, nautical_miles(ingress_nm).meters),
        altitude=90,
        speed=400,
    )
    ingress.alt_type = "RADIO"
    builder.add_tasks(ingress)
    ordered = list(ingress.tasks)
    speed = ingress.speed

    builder.move_attack_order(ingress)

    last = builder.group.points[-1]
    assert (last is not ingress) is moved
    assert last.tasks == ordered
    if moved:
        assert ingress.tasks == []
        assert target.distance_to_point(last.position) == pytest.approx(20 * 1852)
        assert target.heading_between_point(last.position) == pytest.approx(90)
        assert (last.alt, last.alt_type) == (90, "RADIO")
        assert last.speed == pytest.approx(speed)
        assert not last.ETA_locked
