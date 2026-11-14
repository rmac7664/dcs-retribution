"""The BLUFOR AI seats the human's pilots in the flights it plans."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Optional


from game.agent import planner, schemas
from game.ato.starttype import StartType


class _Pilot:
    def __init__(self, name: str, player: bool) -> None:
        self.name = name
        self.player = player


class _Squadron:
    def __init__(self, pilots: list[_Pilot], flyable: bool = True) -> None:
        self.available_pilots = list(pilots)
        self.aircraft = SimpleNamespace(flyable=flyable)

    def claim(self, pilot: _Pilot) -> None:
        self.available_pilots.remove(pilot)

    def give_back(self, pilot: _Pilot) -> None:
        self.available_pilots.append(pilot)


class _Roster:
    def __init__(self, squadron: _Squadron, size: int, players: bool = True) -> None:
        self.squadron = squadron
        self.allow_players = players
        self.pilots: list[Optional[_Pilot]] = []
        for _ in range(size):
            ai = [p for p in squadron.available_pilots if not p.player]
            pilot = ai[0] if ai else None
            if pilot is not None:
                squadron.claim(pilot)
            self.pilots.append(pilot)

    @property
    def max_size(self) -> int:
        return len(self.pilots)

    @property
    def player_count(self) -> int:
        return sum(1 for p in self.pilots if p is not None and p.player)

    def pilot_at(self, index: int) -> Optional[_Pilot]:
        return self.pilots[index]

    def set_pilot(self, index: int, pilot: Optional[_Pilot]) -> None:
        if pilot is not None:
            self.squadron.claim(pilot)
        current = self.pilots[index]
        if current is not None:
            self.squadron.give_back(current)
        self.pilots[index] = pilot


def _flight(pilots: list[_Pilot], size: int = 2, players: bool = True) -> Any:
    squadron = _Squadron(pilots)
    settings = SimpleNamespace(
        default_start_type=StartType.COLD,
        default_start_type_client=StartType.RUNWAY,
    )
    return SimpleNamespace(
        squadron=squadron,
        roster=_Roster(squadron, size, players),
        start_type=StartType.COLD,
        departure=SimpleNamespace(required_aircraft_start_type=None),
        coalition=SimpleNamespace(game=SimpleNamespace(settings=settings)),
    )


def _crew(flight: Any) -> list[Optional[str]]:
    return [p.name if p else None for p in flight.roster.pilots]


def test_the_lead_seat_goes_to_the_human_and_takes_the_player_start_type() -> None:
    flight = _flight(
        [_Pilot("Reid", True), _Pilot("AI 1", False), _Pilot("AI 2", False)]
    )
    planner.seat_players(flight, 1)
    assert _crew(flight) == ["Reid", "AI 2"]
    assert flight.start_type is StartType.RUNWAY


def test_zero_seats_takes_the_human_out_and_restores_the_ai_start_type() -> None:
    flight = _flight(
        [_Pilot("Reid", True), _Pilot("AI 1", False), _Pilot("AI 2", False)]
    )
    planner.seat_players(flight, 1)
    planner.seat_players(flight, 0)
    assert flight.roster.player_count == 0
    assert None not in _crew(flight)
    assert flight.start_type is StartType.COLD


def test_without_a_player_pilot_the_seated_pilot_is_marked_as_one() -> None:
    """What the Player checkbox does: most campaigns have no dedicated player pilots."""
    flight = _flight([_Pilot("AI 1", False), _Pilot("AI 2", False)])
    planner.seat_players(flight, 2)
    assert _crew(flight) == ["AI 1", "AI 2"]
    assert flight.roster.player_count == 2
    planner.seat_players(flight, 1)
    assert flight.roster.player_count == 1
    assert flight.roster.pilot_at(0).player


def test_the_named_player_pilot_is_used_before_marking_anyone() -> None:
    flight = _flight(
        [_Pilot("Reid", True), _Pilot("AI 1", False), _Pilot("AI 2", False)]
    )
    planner.seat_players(flight, 2)
    assert _crew(flight) == ["Reid", "AI 2"]
    assert flight.roster.player_count == 2


def test_airframes_the_human_cannot_fly_get_no_player_seats() -> None:
    flight = _flight([_Pilot("AI 1", False), _Pilot("AI 2", False)])
    flight.squadron.aircraft.flyable = False
    planner.seat_players(flight, 1)
    assert flight.roster.player_count == 0


def test_flights_that_cannot_take_players_stay_ai() -> None:
    flight = _flight(
        [_Pilot("Reid", True), _Pilot("AI 1", False), _Pilot("AI 2", False)],
        players=False,
    )
    planner.seat_players(flight, 1)
    assert flight.roster.player_count == 0


def test_a_flight_spec_takes_player_seats() -> None:
    spec = schemas.FlightSpec(task="STRIKE", player_seats=2)
    assert spec.player_seats == 2
    assert schemas.FlightSpec(task="STRIKE").player_seats is None
