"""Low-level attack profiles in the AI attack tasks.

Shared by the strike and BAI ingress builders. See game.ato.attackprofile for the
profiles and how they keep the AI off the ground.
"""

from __future__ import annotations

from typing import Any, Optional, TYPE_CHECKING

from dcs import Point
from dcs.point import MovingPoint
from dcs.task import Expend, Task, WeaponType

from game.ato import attackprofile
from game.ato.attackprofile import AttackProfile, AttackSettings, attack_settings
from game.utils import Speed, feet
from .pydcswaypointbuilder import PydcsWaypointBuilder

if TYPE_CHECKING:
    from game.ato.flight import Flight


class TossAttack(Task):
    """DCS's Toss Attack task, which pydcs does not know. Added in DCS 2.9.27.

    The AI only tosses when its group's rules of engagement are not weapons free:
    with that set it drops in level flight instead. Every jet drops in the same pass:
    ordered to toss at several targets in turn, the AI circles back over them at
    3,000 to 11,000 ft.
    """

    Id = "TossAttack"

    def __init__(
        self,
        position: Point,
        expend: Expend = Expend.All,
        speed: Speed = attackprofile.TOSS_SPEED,
    ) -> None:
        super().__init__(self.Id)
        self.params = {
            "attackType": "Toss",
            "x": position.x,
            "y": position.y,
            "weaponType": WeaponType.Bombs.value,
            "expend": expend.value,
            "groupAttack": True,
            "attackQty": 1,
            "desiredAngle": attackprofile.TOSS_ANGLE_DEG,
            "timing": 0,
            "speed": speed.meters_per_second,
            "speedEdited": True,
            "altitudeEnabled": False,
            "altitude": 0,
            "directionEnabled": False,
            "direction": 0,
        }


class LowLevelAttack(PydcsWaypointBuilder):
    """Attack orders for a flight's low-level profile: where, how high and which."""

    def build(self) -> MovingPoint:
        ingress = super().build()
        self.move_attack_order(ingress)
        return ingress

    def move_attack_order(self, ingress: MovingPoint) -> None:
        """Gives an AI flight its order close to the target, not at a far ingress.

        Ordered from too far out, the AI may skip the attack and fly on home.
        """
        if (
            not self.low_level
            or self.flight.client_count
            or attackprofile.route_only(self.flight)
        ):
            return
        distance = attackprofile.ATTACK_ORDER_DISTANCE
        reach = self.package.max_standoff_range()
        if reach is not None and reach > distance:
            # Weapons that are launched from farther out need their order there.
            return
        targets = self.waypoint.targets
        target = targets[0].position if targets else self.package.target.position
        if target.distance_to_point(ingress.position) <= distance.meters:
            return
        attack = self.group.add_waypoint(
            target.point_from_heading(
                target.heading_between_point(ingress.position), distance.meters
            ),
            ingress.alt,
            speed=ingress.speed * 3.6,
            name="ATTACK",
        )
        attack.alt_type = ingress.alt_type
        attack.tasks, ingress.tasks = ingress.tasks, []

    @property
    def low_level(self) -> bool:
        """Whether the flight's route was built for a low-level profile."""
        flight: Optional[Flight] = getattr(self, "flight", None)
        layout = getattr(getattr(flight, "flight_plan", None), "layout", None)
        return getattr(layout, "attack_profile", None) is not None

    def low_level_attack(self, target: Point) -> Optional[AttackSettings]:
        """Release altitude and attack type for a low-level profile, or None."""
        flight = getattr(self, "flight", None)
        layout = getattr(getattr(flight, "flight_plan", None), "layout", None)
        profile_name = getattr(layout, "attack_profile", None)
        height_ft = getattr(layout, "low_level_height_ft", None)
        if profile_name is None or height_ft is None:
            return None
        if attackprofile.route_only(self.flight):
            return None
        try:
            profile = AttackProfile(profile_name)
        except ValueError:
            return None
        return attack_settings(profile, feet(height_ft), target, self._munitions())

    def _munitions(self) -> list[str]:
        if not hasattr(self, "_munitions_cache"):
            self._munitions_cache = attackprofile.munitions_of(self.flight)
        return self._munitions_cache

    @property
    def tosses(self) -> bool:
        """Whether this is an AI flight that tosses its bombs."""
        return (
            self.low_level
            and self.flight.client_count == 0
            and attackprofile.flown_profile(self.flight) is AttackProfile.LOFT
        )

    @property
    def toss_speed(self) -> Speed:
        """The run-in speed for a toss, within what the aircraft can do down low."""
        limit = self.flight.unit_type.max_speed
        return min(
            attackprofile.TOSS_SPEED, limit, key=lambda speed: speed.meters_per_second
        )

    @staticmethod
    def apply_low_level(task: Any, settings: Optional[AttackSettings]) -> None:
        """Sets a low-level release altitude and attack type on an attack task."""
        if settings is None:
            return
        if settings.altitude_m is not None:
            task.params["altitudeEnabled"] = True
            task.params["altitude"] = round(settings.altitude_m)
        else:
            # The waypoint altitude is a height above the ground here, not an
            # altitude above sea level: never hand it to the AI as one.
            task.params["altitudeEnabled"] = False
            task.params["altitude"] = 0
        # A carpet bombing run stays a level carpet: only the altitude changes.
        # Runway bombing has no attack type at all: it is always a level pass.
        if (
            settings.attack_type is not None
            and "attackType" not in task.params
            and "runwayId" not in task.params
        ):
            task.params["attackType"] = settings.attack_type
