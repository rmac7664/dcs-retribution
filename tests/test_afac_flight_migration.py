"""Saves planned before AFAC missions were removed drop their AFAC flights on load."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from game.ato.flighttype import FlightType
from game.migrator import Migrator


class _Package:
    def __init__(self, *types: FlightType) -> None:
        self.flights = [SimpleNamespace(flight_type=t) for t in types]
        self.removed: list[Any] = []

    def remove_flight(self, flight: Any) -> None:
        self.flights.remove(flight)
        self.removed.append(flight)


class _Ato:
    def __init__(self, *packages: _Package) -> None:
        self.packages = list(packages)

    def remove_package(self, package: _Package) -> None:
        self.packages.remove(package)


def test_afac_flights_are_dropped_and_empty_packages_go_with_them() -> None:
    mixed = _Package(FlightType.CAS, FlightType.AFAC_FRONTLINE)
    lone = _Package(FlightType.AFAC_AREA)
    untouched = _Package(FlightType.BARCAP)
    blue = SimpleNamespace(ato=_Ato(mixed, lone))
    red = SimpleNamespace(ato=_Ato(untouched))
    migrator: Any = SimpleNamespace(game=SimpleNamespace(blue=blue, red=red))

    Migrator._remove_afac_flights(migrator)

    assert blue.ato.packages == [mixed]
    assert [f.flight_type for f in mixed.flights] == [FlightType.CAS]
    assert red.ato.packages == [untouched]
    assert not untouched.removed
