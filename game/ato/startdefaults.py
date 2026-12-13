"""Apply a changed default start type to flights that are already planned.

Flights take their start type when they are planned, at the start of the turn, so
without this a change in the settings only shows up next turn.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from game.ato.starttype import StartType

if TYPE_CHECKING:
    from game import Game
    from game.ato.flight import Flight
    from game.theater.player import Player

START_SETTINGS = (
    "default_start_type",
    "default_start_type_client",
    "perf_red_ai_start_type",
)


def default_for(game: Game, flight: Flight) -> StartType:
    """The start type the settings give this flight."""
    settings = game.settings
    if flight.client_count:
        return settings.default_start_type_client
    red = settings.perf_red_ai_start_type
    if not flight.coalition.player.is_blue and red != "default":
        return StartType(red)
    return settings.default_start_type


def apply_start_setting(game: Game, before: dict[Player, dict[int, StartType]]) -> None:
    """Give planned flights the new default, unless they were set by hand.

    ``before`` is each flight's default (by id) before the change; a flight whose
    start type no longer matches it was changed by the player and is left alone.
    """
    for coalition in game.coalitions:
        for package in coalition.ato.packages:
            for flight in package.flights:
                old = before.get(coalition.player, {}).get(id(flight))
                if old is None or flight.start_type is not old:
                    continue
                if flight.departure.required_aircraft_start_type is not None:
                    continue
                flight.start_type = default_for(game, flight)


def defaults_now(game: Game) -> dict[Player, dict[int, StartType]]:
    return {
        coalition.player: {
            id(flight): default_for(game, flight)
            for package in coalition.ato.packages
            for flight in package.flights
        }
        for coalition in game.coalitions
    }
