"""Generate a mission from a save without opening the UI.

For checking a change against a real campaign. Uses the same preferences as the
app (the DCS Saved Games folder it was set up with), so DCS-ATC presets and
plugins behave as they would in the app.

    venv\\Scripts\\python tools\\dev\\generate_mission.py SAVE OUTPUT.miz [--next-turn]

--next-turn ends the save's current turn first (as "Take Off"/"Skip turn" would,
without a debrief) and generates the following turn's mission. The save itself is
never written to.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("save", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--next-turn", action="store_true")
    args = parser.parse_args()
    save, output = args.save.resolve(), args.output.resolve()
    os.chdir(ROOT)  # the app finds its resources relative to the install folder

    from PySide6.QtWidgets import QApplication

    from game import persistency
    from game.missiongenerator import MissionGenerator
    from game.sim.missionsimulation import MissionSimulation
    from pydcs_extensions import load_mods
    from qt_ui import liberation_install
    from qt_ui.main import inject_custom_payloads

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    _app = QApplication([])  # some loaders expect a Qt application to exist
    if liberation_install.init():
        print("Run the app once first so it knows where DCS Saved Games is.")
        return 1
    load_mods()
    inject_custom_payloads(persistency.base_path())

    game = persistency.load_game(str(save))
    if game is None:
        print(f"Could not load {save}")
        return 1
    if args.next_turn:
        game.pass_turn()

    # Puts every flight at its start state, as the app does before generating.
    # (Fast forward to first contact is not applied.)
    sim = MissionSimulation(game)
    sim.begin_simulation()
    MissionGenerator(game, sim.time).generate_miz(output)
    print(f"Turn {game.turn}: wrote {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
