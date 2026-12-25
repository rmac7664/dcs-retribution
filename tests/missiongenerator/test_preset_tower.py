from types import SimpleNamespace
from typing import Any

from game.missiongenerator.aircraft.flightdata import ChannelAssignment, preset_tower
from game.missiongenerator.kneeboard_recon.pages import AirfieldDeparturePage
from game.radio.radios import MHz
from game.runways import RunwayData
from game.utils import Heading


def _runway(name: str = "Frankfurt") -> RunwayData:
    return RunwayData(name, Heading(250), "25L", atc=MHz(251, 850))


def _flight(*labels: tuple[str, int, str]) -> Any:
    return SimpleNamespace(
        channel_labels=[
            (ChannelAssignment(2, i + 1), label, MHz(mhz), section)
            for i, (label, mhz, section) in enumerate(labels)
        ]
    )


def test_uses_the_dcs_atc_tower_preset_for_that_airfield() -> None:
    flight = _flight(
        ("ATIS", 357, "Departure & Arrival: Frankfurt"),
        ("Tower", 399, "Departure & Arrival: Frankfurt"),
        ("Tower", 252, "Divert: Hahn"),
    )
    assert preset_tower(flight, _runway()) == MHz(399)
    assert preset_tower(flight, _runway("Hahn")) == MHz(252)


def test_shared_controller_channel_counts_as_tower() -> None:
    flight = _flight(("Ground/Tower", 322, "Departure: Fulda"))
    assert preset_tower(flight, _runway("Fulda")) == MHz(322)


def test_falls_back_to_the_dcs_frequency_without_presets() -> None:
    assert preset_tower(_flight(), _runway()) == MHz(251, 850)
    assert preset_tower(None, _runway()) == MHz(251, 850)
    assert preset_tower(None, None) is None


def test_military_airband_is_labelled_uhf() -> None:
    fmt = AirfieldDeparturePage._format_freq
    assert fmt(None, MHz(251, 850)) == "UHF 251.850"  # type: ignore[arg-type]
    assert fmt(None, MHz(119, 900)) == "VHF 119.900"  # type: ignore[arg-type]
