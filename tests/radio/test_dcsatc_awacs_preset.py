"""With DCS-ATC presets on, the in-game AWACS gets a preset after SkyEye."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from game.radio.channels import CommonRadioChannelAllocator
from game.radio.dcsatc import SKYEYE_AWACS
from game.radio.radios import MHz
from game.theater.player import Player


class _Flight:
    def __init__(self) -> None:
        self.intra_flight_channel = MHz(305)
        self.custom_name = "Viper 1"
        self.friendly = Player.BLUE
        self.waypoints: list[Any] = []
        self.departure = None
        self.arrival = None
        self.divert = None
        self.package = SimpleNamespace(frequency=None)
        self.aircraft_type = SimpleNamespace(
            inter_flight_radio=None, intra_flight_radio=None
        )
        self.presets: dict[int, list[tuple[int, Any, str]]] = {}

    def num_radio_channels(self, radio_id: int) -> int:
        return 20

    def label_channel(
        self, radio_id: int, channel: int, freq: Any, label: str, section: str
    ) -> None:
        self.presets.setdefault(radio_id, []).append((channel, freq, label))


def _awacs(callsign: str, mhz: int, side: Player) -> Any:
    return SimpleNamespace(callsign=callsign, freq=MHz(mhz), blue=side)


def test_in_game_awacs_follows_skyeye_and_the_enemy_one_is_left_out() -> None:
    flight: Any = _Flight()
    atc = SimpleNamespace(centers_along=lambda route, side: [])
    mission_data: Any = SimpleNamespace(
        dcs_atc=atc,
        awacs=[
            _awacs("Overlord", 251, Player.BLUE),
            _awacs("Red AWACS", 260, Player.RED),
        ],
        jtacs=[],
        tankers=[],
        flights=[],
        carriers=[],
        red_crowns={},
    )

    CommonRadioChannelAllocator(
        inter_flight_radio_index=1, intra_flight_radio_index=2
    ).assign_dcs_atc_channels(flight, mission_data)

    labels = [(label, freq) for _, freq, label in flight.presets[1]]
    assert labels[:2] == [
        ("AWACS (SkyEye)", SKYEYE_AWACS),
        ("AWACS Overlord", MHz(251)),
    ]
    assert all(label != "AWACS Red AWACS" for label, _ in labels)
