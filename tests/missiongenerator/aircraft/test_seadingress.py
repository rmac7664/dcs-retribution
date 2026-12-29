"""The orders an AI SEAD flight gets at its ingress."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from dcs import Mission, Point
from dcs.planes import F_4E_45MC
from dcs.task import WeaponType
from dcs.terrain import Caucasus
from dcs.vehicles import AirDefence

from game.missiongenerator.aircraft.waypoints.seadingress import SeadIngressBuilder
from game.theater import TheaterGroundObject
from game.utils import nautical_miles


def test_sead_keeps_engaging_the_radar_groups_for_a_while() -> None:
    terrain = Caucasus()
    mission = Mission(terrain)
    red = mission.country("Russia")
    position = Point(100, 200, terrain)
    sam = mission.vehicle_group(red, "SAM", AirDefence.SNR_75V, position)
    guns = mission.vehicle_group(red, "Guns", AirDefence.ZU_23_Emplacement, position)
    dead = mission.vehicle_group(red, "Dead", AirDefence.SNR_75V, position)
    flight = mission.flight_group_inflight(
        mission.country("USA"), "SEAD", F_4E_45MC, Point(0, 0, terrain), 6000
    )
    ingress = flight.add_waypoint(Point(0, 0, terrain), 6000)
    target = MagicMock(spec=TheaterGroundObject)
    target.position = position
    target.max_threat_range.return_value = nautical_miles(20)
    target.groups = [
        SimpleNamespace(
            group_name=group.name,
            units=[SimpleNamespace(type=unit_type, alive=alive)],
        )
        for group, unit_type, alive in (
            (sam, AirDefence.SNR_75V, True),
            (guns, AirDefence.ZU_23_Emplacement, True),
            (dead, AirDefence.SNR_75V, False),
        )
    ]
    builder: Any = object.__new__(SeadIngressBuilder)
    builder.package = SimpleNamespace(target=target)
    builder.flight = SimpleNamespace(release_at_ingress=False)
    builder.group = flight
    builder.mission = mission
    builder.waypoint = SimpleNamespace(targets=[])
    builder.register_special_ingress_points = MagicMock()

    builder.add_tasks(ingress)

    tasks = [task.dict() for task in ingress.tasks]
    keep = [task["params"] for task in tasks if task["id"] == "ControlledTask"]
    assert [task["task"]["id"] for task in keep] == ["EngageGroup"]
    assert keep[0]["task"]["params"]["groupId"] == sam.id
    assert keep[0]["task"]["params"]["weaponType"] == WeaponType.ARM.value
    assert keep[0]["stopCondition"]["userFlag"] == f"split-{id(builder.package)}"
    assert keep[0]["stopCondition"]["duration"] == 300
    assert tasks[2]["id"] == "AttackGroup"
