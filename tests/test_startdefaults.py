"""A changed start-type setting reaches flights that are already planned."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from game.ato.startdefaults import apply_start_setting, defaults_now
from game.ato.starttype import StartType
from game.theater.player import Player


def _flight(side: Any, start: StartType, clients: int = 0, required: Any = None) -> Any:
    return SimpleNamespace(
        start_type=start,
        client_count=clients,
        coalition=side,
        departure=SimpleNamespace(required_aircraft_start_type=required),
    )


def test_planned_ai_flights_follow_the_new_default_unless_set_by_hand() -> None:
    blue: Any = SimpleNamespace(player=Player.BLUE)
    ai = _flight(blue, StartType.COLD)
    by_hand = _flight(blue, StartType.WARM)
    player = _flight(blue, StartType.COLD, clients=1)
    carrier = _flight(blue, StartType.COLD, required=StartType.COLD)
    blue.ato = SimpleNamespace(
        packages=[SimpleNamespace(flights=[ai, by_hand, player, carrier])]
    )
    settings = SimpleNamespace(
        default_start_type=StartType.COLD,
        default_start_type_client=StartType.COLD,
        perf_red_ai_start_type="default",
    )
    game: Any = SimpleNamespace(settings=settings, coalitions=[blue])

    before = defaults_now(game)
    settings.default_start_type = StartType.RUNWAY
    apply_start_setting(game, before)

    assert ai.start_type is StartType.RUNWAY
    assert by_hand.start_type is StartType.WARM
    assert player.start_type is StartType.COLD
    assert carrier.start_type is StartType.COLD
