"""Special navigation points for the F-14 and F-4E, for player flights only.

The F-14's navigation computer has three numbered waypoints; the rest of its points
(fix point, initial point, surface target, defended point, hostile area) come from
the mission's navigation target points, each named with the point's code. The F-4E
reads special waypoint types from capitalised phrases in the waypoint names ("IP",
"TGT", "VIP" ...), which tell Jester what to do at each point.

Each point has an automatic default, which the player can override in the flight's
"Nav points" tab.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from dcs.mapping import Point
from dcs.planes import (
    F_14A_135_GR,
    F_14A_135_GR_Early,
    F_14A_95_GR,
    F_14B,
    F_14BU,
    F_4E_45MC,
)

from game.ato.flightwaypointtype import FlightWaypointType

if TYPE_CHECKING:
    from game.ato.flight import Flight
    from game.ato.flightwaypoint import FlightWaypoint
    from game.theater import ControlPoint

TOMCATS = (F_14A_135_GR, F_14A_135_GR_Early, F_14A_95_GR, F_14B, F_14BU)
PHANTOMS = (F_4E_45MC,)

#: The F-14's named navigation points, in the order the planner shows them.
TOMCAT_POINTS = {
    "FP": "Fix point",
    "IP": "Initial point",
    "ST": "Surface target",
    "DP": "Defended point",
    "HA": "Hostile area",
}

#: Phrases the F-4E recognises in a waypoint name.
PHANTOM_TAGS = {
    "VIP": "Nav fix (INS update)",
    "IP": "Initial point",
    "TGT": "Target",
    "F-IN": "Fence in",
    "F-OUT": "Fence out",
    "HB": "Home base",
    "ALT": "Alternate",
    "CAP": "Combat air patrol",
    "HOLD": "Holding",
}

#: Waypoints matched by name elsewhere in mission generation; their names can't
#: change, so they can't carry a tag. Kept in step with pydcswaypointbuilder.
UNTAGGABLE_NAMES = frozenset(
    {"JOIN", "SPLIT", "RACETRACK START", "RACETRACK END", "DROPOFFZONE"}
)

TARGET_TYPES = {
    FlightWaypointType.TARGET_POINT,
    FlightWaypointType.TARGET_GROUP_LOC,
    FlightWaypointType.TARGET_SHIP,
}


def is_ingress(waypoint: FlightWaypoint) -> bool:
    return waypoint.waypoint_type.name.startswith("INGRESS_")


def is_tomcat(flight: Flight) -> bool:
    return flight.unit_type.dcs_unit_type in TOMCATS


def is_phantom(flight: Flight) -> bool:
    return flight.unit_type.dcs_unit_type in PHANTOMS


# ------------------------------------------------------------------ F-4E


def can_tag(waypoint: FlightWaypoint) -> bool:
    return waypoint.name not in UNTAGGABLE_NAMES


def automatic_phantom_tag(waypoint: FlightWaypoint) -> Optional[str]:
    """The tag a waypoint gets unless the player chose otherwise."""
    if not can_tag(waypoint):
        return None
    if is_ingress(waypoint):
        return "IP"
    if waypoint.waypoint_type in TARGET_TYPES:
        return "TGT"
    if waypoint.waypoint_type is FlightWaypointType.LANDING_POINT:
        return "HB"
    if waypoint.waypoint_type is FlightWaypointType.DIVERT:
        return "ALT"
    return None


def phantom_tag(waypoint: FlightWaypoint) -> Optional[str]:
    """The tag that goes in the mission: the player's choice, else the default.

    ``nav_tag`` is None to follow the default and "" for no tag at all.
    """
    if not can_tag(waypoint):
        return None
    if waypoint.nav_tag is not None:
        return waypoint.nav_tag or None
    return automatic_phantom_tag(waypoint)


def tagged_name(name: str, tag: Optional[str]) -> str:
    """ "INGRESS" with "IP" becomes "INGRESS IP"; a name already ending in the tag
    is left alone."""
    if not tag or name.upper().split()[-1:] == [tag]:
        return name
    return f"{name} {tag}"


# ------------------------------------------------------------------ F-14


@dataclass
class NavPointChoice:
    """A player's choice for one F-14 point. ``position`` None means no point."""

    label: str
    position: Optional[Point]


@dataclass(frozen=True)
class NavPoint:
    code: str
    label: str
    position: Point


def automatic_tomcat_points(flight: Flight) -> dict[str, NavPoint]:
    """The points an F-14 flight gets unless the player chose otherwise.

    IP is the ingress waypoint, ST the first target, HA the hostile airfield
    closest to the objective, and DP the friendly base the flight protects (its
    objective when that is one of ours, otherwise where it took off). No fix point:
    that is the player's to pick.
    """
    points: dict[str, NavPoint] = {}
    waypoints = flight.flight_plan.waypoints
    ingress = next((w for w in waypoints if is_ingress(w)), None)
    if ingress is not None:
        points["IP"] = NavPoint("IP", ingress.display_name, ingress.position)
        target = next((w for w in waypoints if w.waypoint_type in TARGET_TYPES), None)
        if target is not None:
            points["ST"] = NavPoint("ST", target.display_name, target.position)
        else:
            objective = flight.package.target
            points["ST"] = NavPoint("ST", objective.name, objective.position)

    player = flight.coalition.player
    objective = flight.package.target
    hostile = hostile_airfield_nearest(flight, objective.position)
    if hostile is not None:
        points["HA"] = NavPoint("HA", hostile.name, hostile.position)

    from game.theater import ControlPoint as Base

    if isinstance(objective, Base) and objective.is_friendly(player):
        points["DP"] = NavPoint("DP", objective.name, objective.position)
    else:
        points["DP"] = NavPoint("DP", flight.departure.name, flight.departure.position)
    return points


def hostile_airfield_nearest(flight: Flight, position: Point) -> Optional[ControlPoint]:
    from game.theater import Airfield

    player = flight.coalition.player
    hostile = [
        cp
        for cp in flight.coalition.game.theater.controlpoints
        if isinstance(cp, Airfield) and not cp.is_friendly(player)
    ]
    if not hostile:
        return None
    return min(hostile, key=lambda cp: cp.position.distance_to_point(position))


def tomcat_points(flight: Flight) -> list[NavPoint]:
    """The F-14 points that go in the mission: the player's choices over defaults."""
    automatic = automatic_tomcat_points(flight)
    chosen = getattr(flight, "tomcat_points", {}) or {}
    result: list[NavPoint] = []
    for code in TOMCAT_POINTS:
        if code in chosen:
            choice = chosen[code]
            if choice.position is not None:
                result.append(NavPoint(code, choice.label, choice.position))
        elif code in automatic:
            result.append(automatic[code])
    return result


def tomcat_point_options(flight: Flight) -> list[tuple[str, NavPointChoice]]:
    """Places the player can put an F-14 point, as (group, choice) pairs.

    The flight's own waypoints, then friendly bases, enemy bases and enemy air
    defence sites, each group sorted by name.
    """
    from game.theater.theatergroundobject import IadsGroundObject

    player = flight.coalition.player
    theater = flight.coalition.game.theater
    options: list[tuple[str, NavPointChoice]] = []
    for number, waypoint in enumerate(flight.flight_plan.waypoints):
        options.append(
            (
                "Waypoints",
                NavPointChoice(f"{number} {waypoint.display_name}", waypoint.position),
            )
        )
    bases = sorted(theater.controlpoints, key=lambda cp: cp.name)
    for cp in bases:
        if cp.is_friendly(player):
            options.append(("Friendly bases", NavPointChoice(cp.name, cp.position)))
    for cp in bases:
        if not cp.is_friendly(player):
            options.append(("Enemy bases", NavPointChoice(cp.name, cp.position)))
    sites = sorted(
        (
            tgo
            for tgo in theater.ground_objects
            if isinstance(tgo, IadsGroundObject)
            and not tgo.is_friendly(player)
            and not tgo.is_dead
        ),
        key=lambda tgo: tgo.name,
    )
    for tgo in sites:
        options.append(("Enemy air defences", NavPointChoice(tgo.name, tgo.position)))
    return options
