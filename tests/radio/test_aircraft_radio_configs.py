"""Aircraft radio configs: each preset lands on a radio that can tune it."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

from game.radio.channels import CommonRadioChannelAllocator
from game.radio.dcsatc import Station
from game.radio.radios import MHz, Radio, RadioFrequency, get_radio, random_frequency
from game.theater.player import Player

AIRCRAFT = Path(__file__).parents[2] / "resources" / "units" / "aircraft"


def _radios(name: str) -> dict[str, Any]:
    with (AIRCRAFT / f"{name}.yaml").open(encoding="utf-8") as f:
        return yaml.safe_load(f)["radios"]


def _tunes(radio: Radio, freq: RadioFrequency) -> bool:
    return any(r.minimum.hertz <= freq.hertz < r.maximum.hertz for r in radio.ranges)


class _Flight:
    """Just enough of FlightData for the common allocator."""

    def __init__(self, intra: Radio, inter: Radio, intra_freq: RadioFrequency) -> None:
        self.intra_flight_channel = intra_freq
        self.custom_name = "Flight"
        self.friendly = Player.BLUE
        self.waypoints: list[Any] = []
        self.departure = SimpleNamespace(atc=MHz(250), airfield_name="Dep")
        self.arrival = self.departure
        self.divert = SimpleNamespace(atc=MHz(260), airfield_name="Div")
        self.package = SimpleNamespace(frequency=MHz(257))
        self.aircraft_type = SimpleNamespace(
            intra_flight_radio=intra, inter_flight_radio=inter
        )
        self.squadron = SimpleNamespace(radio_presets={})
        self.client_units: list[Any] = []
        self.channels: dict[RadioFrequency, list[Any]] = {}

    def num_radio_channels(self, radio_id: int) -> int:
        return 20

    def channels_for(self, freq: RadioFrequency) -> list[Any]:
        return self.channels.get(freq, [])

    def assign_channel(self, radio_id: int, channel: int, freq: RadioFrequency) -> None:
        self.channels.setdefault(freq, []).append(
            SimpleNamespace(radio_id=radio_id, channel=channel)
        )

    def label_channel(
        self, radio_id: int, channel: int, freq: RadioFrequency, *_: Any
    ) -> None:
        self.assign_channel(radio_id, channel, freq)


def _mission(dcs_atc: Any = None) -> Any:
    return SimpleNamespace(
        dcs_atc=dcs_atc, awacs=[], jtacs=[], tankers=[], flights=[], carriers=[]
    )


class _Atc:
    """DCS-ATC with a VHF-only ATIS and a VHF Center."""

    def airport_named(self, name: str) -> str:
        return name

    def airfield_stations(self, airport: str, atc: RadioFrequency) -> list[Station]:
        return [
            Station(f"{airport} ATIS", MHz(127, 500)),
            Station(f"{airport} Tower", MHz(250), (MHz(124),)),
        ]

    def centers_along(self, route: Any, side: str) -> list[Any]:
        return [SimpleNamespace(name="Center", freq=MHz(133))]


def _presets(
    aircraft: str, dcs_atc: Any = None
) -> tuple[dict[RadioFrequency, list[Any]], dict[int, Radio]]:
    config = _radios(aircraft)
    channels = config["channels"]
    intra = get_radio(config["intra_flight"])
    inter = get_radio(config["inter_flight"])
    by_index = {
        channels["intra_flight_radio_index"]: intra,
        channels["inter_flight_radio_index"]: inter,
    }
    flight = _Flight(intra, inter, random_frequency(intra))
    CommonRadioChannelAllocator(
        channels["inter_flight_radio_index"], channels["intra_flight_radio_index"]
    ).assign_channels_for_flight(
        flight, _mission(dcs_atc)  # type: ignore[arg-type]
    )
    return flight.channels, by_index


def test_f4e_flight_frequency_fits_the_aux_receiver() -> None:
    aux = get_radio(_radios("F-4E-45MC")["intra_flight"])
    for _ in range(200):
        freq = random_frequency(aux)
        assert MHz(265).hertz <= freq.hertz <= MHz(284, 900).hertz


def test_f4e_aux_only_gets_frequencies_it_can_tune() -> None:
    channels, radios = _presets("F-4E-45MC")
    aux = radios[2]
    on_aux = [f for f, cs in channels.items() for c in cs if c.radio_id == 2]
    assert on_aux, "the flight frequency should be preset on AUX"
    assert all(_tunes(aux, f) for f in on_aux)
    # ATC, package and divert stay on COMM.
    for freq in (MHz(250), MHz(257), MHz(260)):
        assert [c.radio_id for c in channels[freq]] == [1]


def test_f15e_radio_names_match_dcs_radio_order() -> None:
    # DCS: radio 1 is the UHF-only AN/ARC-164, radio 2 the V/UHF AN/ARC-210.
    config = _radios("F-15ESE")
    channels = config["channels"]
    names = {
        channels["intra_flight_radio_index"]: config["intra_flight"],
        channels["inter_flight_radio_index"]: config["inter_flight"],
    }
    assert names == {1: "AN/ARC-164", 2: "AN/ARC-210"}


def test_f15e_vhf_dcs_atc_stations_go_on_radio_2() -> None:
    channels, radios = _presets("F-15ESE", _Atc())
    for freq in (MHz(127, 500), MHz(133)):
        assert [c.radio_id for c in channels[freq]] == [2]
    for freq, assigned in channels.items():
        for c in assigned:
            assert _tunes(radios[c.radio_id], freq), (freq, c)
