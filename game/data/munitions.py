"""Which DCS munitions each launcher (pylon CLSID) carries, and how many.

A Retribution pylon holds a launcher, e.g. "LAU-115 with 2 x AIM-120C", which carries
two "weapons.missiles.AIM_120C". Two sources, in order of trust:

1. DATAMINE: resources/munitions/launcher_munitions.json, generated from DCS' own
   launcher tables by resources/tools/generate_launcher_munitions.py. Covers stock DCS.
2. HEURISTIC: for launchers the datamine doesn't know (mostly mods), borrow the munition
   from other launchers in the same Retribution weapon group and read the count from
   the name ("2 x AIM-120C").
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from enum import Enum
from pathlib import Path
from typing import ClassVar, Iterable, Mapping, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from game.data.weapons import Weapon

LAUNCHER_DATA = Path("resources/munitions/launcher_munitions.json")

#: Munition categories DCS reports through Unit.getAmmo(). Pods, fuel tanks and gun
#: shells never show up there.
AMMO_PREFIXES = (
    "weapons.missiles.",
    "weapons.bombs.",
    "weapons.nurs.",
    "weapons.torpedoes.",
)


class MunitionSource(Enum):
    LEARNED = "learned"
    DATAMINE = "datamine"
    HEURISTIC = "heuristic"


def is_ammo(resource: str) -> bool:
    return resource.startswith(AMMO_PREFIXES)


def ammo_only(munitions: Mapping[str, int]) -> dict[str, int]:
    return {k: v for k, v in munitions.items() if is_ammo(k) and v}


_COUNT_PATTERNS = (
    # "2x/1x AIM-120C" (Super Hornet split stations)
    re.compile(r"(\d+)\s*[x×]\s*/\s*(\d+)\s*[x×]", re.IGNORECASE),
    # "2 x AIM-120C", "LAU-115 with 2 x LAU-127", "2xAIM-9M"
    re.compile(r"(?<![A-Za-z0-9.\-])(\d+)\s*[x×*]\s*(?=[A-Za-z(\[{_])", re.IGNORECASE),
    # "AIM-120C-8 AMRAAM x 2", "CBU-97 * 3", "Ammo AIM-120C*24"
    re.compile(r"[x×*]\s*(\d+)\b"),
)


def count_from_name(name: str) -> int:
    """Best-effort munition count from a launcher's display name."""
    split = _COUNT_PATTERNS[0].search(name)
    if split:
        return int(split.group(1)) + int(split.group(2))
    for pattern in _COUNT_PATTERNS[1:]:
        match = pattern.search(name)
        if match:
            value = int(match.group(1))
            if 0 < value <= 64:
                return value
    return 1


class MunitionCatalog:
    """Looks up the munitions carried by each launcher."""

    _datamine: ClassVar[Optional[dict[str, dict[str, int]]]] = None
    _datamine_version: ClassVar[Optional[str]] = None

    def __init__(self, learned: Mapping[str, Mapping[str, int]]) -> None:
        self.learned = learned

    @classmethod
    def datamine(cls) -> dict[str, dict[str, int]]:
        if cls._datamine is None:
            try:
                with LAUNCHER_DATA.open(encoding="utf-8") as data_file:
                    data = json.load(data_file)
                cls._datamine = {
                    clsid: {str(k): int(v) for k, v in munitions.items()}
                    for clsid, munitions in data.get("launchers", {}).items()
                }
                cls._datamine_version = data.get("dcs_version")
            except (OSError, ValueError) as ex:
                logging.error(f"Could not load {LAUNCHER_DATA}: {ex}")
                cls._datamine = {}
        return cls._datamine

    def lookup(self, weapon: Weapon) -> Optional[tuple[dict[str, int], MunitionSource]]:
        """Munitions carried by one launcher, or None if unknown."""
        if weapon.clsid == "<CLEAN>":
            return {}, MunitionSource.DATAMINE
        learned = self.learned.get(weapon.clsid)
        if learned is not None:
            return dict(learned), MunitionSource.LEARNED
        known = self.datamine().get(weapon.clsid)
        if known is not None:
            return dict(known), MunitionSource.DATAMINE
        guess = self._heuristic(weapon)
        if guess is not None:
            return guess, MunitionSource.HEURISTIC
        return None

    def _known(self, clsid: str) -> Optional[dict[str, int]]:
        learned = self.learned.get(clsid)
        if learned is not None:
            return dict(learned)
        return self.datamine().get(clsid)

    def _heuristic(self, weapon: Weapon) -> Optional[dict[str, int]]:
        if weapon.weapon_group.name == "Unknown":
            return None
        resources: set[str] = set()
        for sibling in weapon.weapon_group.weapons:
            known = self._known(sibling.clsid)
            if known:
                resources.update(ammo_only(known))
        if len(resources) != 1:
            # No sibling to borrow from, or the group mixes munitions (e.g. AIM-120C
            # covers C-5, C-7 and C-8, which may be distinct items for some mods).
            return None
        try:
            name = weapon.name
        except KeyError:
            name = weapon.clsid
        return {resources.pop(): count_from_name(name)}

    def demand(
        self, weapons: Iterable[Weapon]
    ) -> tuple[Counter[str], list[Weapon], list[Weapon]]:
        """Total ammo drawn by a set of launchers.

        Returns (demand, unverified launchers, unknown launchers).
        """
        total: Counter[str] = Counter()
        unverified: list[Weapon] = []
        unknown: list[Weapon] = []
        for weapon in weapons:
            result = self.lookup(weapon)
            if result is None:
                unknown.append(weapon)
                continue
            munitions, source = result
            if source is MunitionSource.HEURISTIC:
                unverified.append(weapon)
            total.update(ammo_only(munitions))
        return total, unverified, unknown
