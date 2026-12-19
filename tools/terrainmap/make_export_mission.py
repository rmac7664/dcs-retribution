"""Build a DCS mission that runs terrain_export.lua over a square area.

Usage:
    python tools/terrainmap/make_export_mission.py THEATRE CENTER_X CENTER_Z HALF_SIZE_M OUT.miz

THEATRE is a pydcs terrain name (for example GermanyCW). CENTER_X/CENTER_Z are DCS
map coordinates in metres. Fly the mission with no aircraft selected (spectator)
and leave DCS running until the on-screen message says the export is finished.
"""

from __future__ import annotations

import sys
from pathlib import Path

import dcs
from dcs.action import DoScript, DoScriptFile
from dcs.translation import String
from dcs.triggers import TriggerStart

HERE = Path(__file__).resolve().parent


def terrain_by_name(name: str) -> dcs.terrain.Terrain:
    for terrain_class in dcs.terrain.Terrain.__subclasses__():
        if terrain_class.__name__.lower() == name.lower():
            return terrain_class()
    raise SystemExit(f"Unknown theatre {name}")


def main() -> None:
    if len(sys.argv) != 6:
        raise SystemExit(__doc__)
    theatre, cx, cz, half, out = sys.argv[1:]
    mission = dcs.Mission(terrain_by_name(theatre))
    config = (
        f"TERRAIN_EXPORT = {{ centerX = {float(cx):.0f}, centerZ = {float(cz):.0f}, "
        f"halfSize = {float(half):.0f} }}\n"
    )
    trigger = TriggerStart(comment="Terrain export")
    # Inline text like Retribution's own triggers; a dictionary-backed string
    # (mission.string) is not resolved by DCS for DO SCRIPT.
    trigger.add_action(DoScript(String(config)))
    trigger.add_action(
        DoScriptFile(
            mission.map_resource.add_resource_file(str(HERE / "terrain_export.lua"))
        )
    )
    mission.triggerrules.triggers.append(trigger)
    mission.set_description_text(
        "Exports terrain for the Escalation planning map. Fly as spectator and wait "
        "for the 'finished' message."
    )
    mission.save(out)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
