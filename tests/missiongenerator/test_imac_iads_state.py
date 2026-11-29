"""The campaign's grey IADS state reaches both in-mission navigation systems."""

from types import SimpleNamespace as NS
from typing import Any

from dcs import Point
from dcs.vehicles import AirDefence

from game.data.units import UnitClass
from game.theater.iadsnetwork.iadsrole import IadsRole
from game.theater.iadsnetwork.iadsstate import AUTONOMOUS_STATE_DARK
from tests.test_iads_state import _group, _map, _node, _unit


def add_battery(s: Any, case: str) -> Any:
    generator = s.generator if hasattr(s, "generator") else s.g
    mission = generator.mission
    launcher, tracker = _unit(), _unit(detection=90000)
    tracker.unit_type.unit_class = UnitClass.TRACK_RADAR
    battery = _group("BATTERY", IadsRole.SAM, launcher, tracker)
    battery.ground_object.category = "aa"
    for unit in battery.units:
        unit.ground_object = battery.ground_object
    power = _group("POWER", IadsRole.POWER_SOURCE, _unit(alive=case != "no power"))
    node = _node(battery, power)
    if case == "dark autonomous":
        launcher.unit_type.skynet_properties.autonomous_behaviour = (
            AUTONOMOUS_STATE_DARK
        )
        node.add_connection_for_group(
            _group("COMMS", IadsRole.CONNECTION_NODE, _unit(alive=False))
        )
    country = mission.country("Russia")
    point = Point(20000, 0, mission.terrain)
    group = mission.vehicle_group(country, "BATTERY", AirDefence.Patriot_ln, point)
    radar = mission.vehicle("TRACKER", AirDefence.Patriot_str)
    radar.position = point
    group.add_unit(radar)
    for native, theater in zip(group.units, battery.units):
        generator.unit_map.theater_objects[native.name] = NS(
            theater_unit=theater, dcs_unit=native
        )
    pd = mission.vehicle_group(country, "PD", AirDefence.Tor_9A331, point)
    independent = _unit()
    independent.unit_type.unit_class = UnitClass.TELAR
    independent.ground_object = battery.ground_object
    generator.unit_map.theater_objects[pd.units[0].name] = NS(
        theater_unit=independent, dcs_unit=pd.units[0]
    )
    network = NS(nodes=[node], state_map=_map(node))
    if hasattr(generator.game.theater, "iads_network"):
        network.skynet_nodes = generator.game.theater.iads_network.skynet_nodes
    generator.game.theater.iads_network = network
    return NS(network=network, battery=battery, launcher=group.units[0], pd=pd.units[0])
