from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from game.missiongenerator.aircraft.flightdata import FlightData
    from game.missiongenerator.missiondata import MissionData
    from game.radio.radios import RadioFrequency
    from game.runways import RunwayData


class RadioChannelAllocator:
    """Base class for radio channel allocators."""

    def assign_channels_for_flight(
        self, flight: FlightData, mission_data: MissionData
    ) -> None:
        """Assigns mission frequencies to preset channels for the flight."""
        raise NotImplementedError

    @classmethod
    def from_cfg(cls, cfg: dict[str, Any]) -> RadioChannelAllocator:
        return cls()

    @classmethod
    def name(cls) -> str:
        raise NotImplementedError


@dataclass(frozen=True)
class CommonRadioChannelAllocator(RadioChannelAllocator):
    """Radio channel allocator suitable for most aircraft.

    Most of the aircraft with preset channels available have one or more radios
    with 20 or more channels available (typically per-radio, but this is not the
    case for the JF-17).
    """

    #: Index of the radio used for intra-flight communications. Matches the
    #: index of the panel_radio field of the pydcs.dcs.planes object.
    inter_flight_radio_index: Optional[int]

    #: Index of the radio used for intra-flight communications. Matches the
    #: index of the panel_radio field of the pydcs.dcs.planes object.
    intra_flight_radio_index: Optional[int]

    #: Also preset the flight's frequency on channel 1 of the inter-flight radio,
    #: for aircraft whose intra-flight radio can't transmit (the F-4E's AUX).
    flight_on_inter_radio: bool = False

    def _first_inter_channel(self) -> int:
        if self.flight_on_inter_radio:
            return 2
        return (
            2 if self.intra_flight_radio_index == self.inter_flight_radio_index else 1
        )

    def assign_channels_for_flight(
        self, flight: FlightData, mission_data: MissionData
    ) -> None:
        if flight.client_units and flight.squadron.radio_presets:
            return self.assign_from_squadron_presets(flight)
        if mission_data.dcs_atc is not None:
            return self.assign_dcs_atc_channels(flight, mission_data)

        if self.intra_flight_radio_index is not None:
            flight.assign_channel(
                self.intra_flight_radio_index, 1, flight.intra_flight_channel
            )

        if self.inter_flight_radio_index is None:
            return

        # The ordered set of inter-flight preset frequencies (departure ATC,
        # AWACS, JTAC, package, arrival ATC, tankers, divert ATC).
        frequencies = self._inter_flight_frequencies(flight, mission_data)

        # For cases where the inter-flight and intra-flight radios share presets
        # (the JF-17 only has one set of channels, even though it can use two
        # channels simultaneously), start assigning inter-flight channels at 2.
        radio_id = self.inter_flight_radio_index
        first_channel = self._first_inter_channel()
        if self.flight_on_inter_radio:
            flight.assign_channel(radio_id, 1, flight.intra_flight_channel)
        self._assign_sequential(flight, radio_id, first_channel, frequencies)

        # Mirror the same presets onto the second radio (COMM2) when the
        # aircraft has a distinct one, so a pilot can monitor two nets at once
        # (e.g. the package on COMM1 and AWACS on COMM2). Channel 1 there holds
        # the intra-flight frequency (which DCS also clobbers), so start at 2.
        comm2_id = self.intra_flight_radio_index
        if (
            comm2_id is not None
            and comm2_id != radio_id
            and flight.num_radio_channels(comm2_id) > 1
        ):
            # Only what COMM2 can tune (a CH-47's FM set can't take UHF ATC).
            comm2 = getattr(flight.aircraft_type, "intra_flight_radio", None)
            if comm2 is not None:
                frequencies = [
                    f
                    for f in frequencies
                    if any(
                        r.minimum.hertz <= f.hertz < r.maximum.hertz
                        for r in comm2.ranges
                    )
                ]
            self._assign_sequential(flight, comm2_id, 2, frequencies)

    @staticmethod
    def _inter_flight_frequencies(
        flight: FlightData, mission_data: MissionData
    ) -> list[RadioFrequency]:
        frequencies: list[RadioFrequency] = []
        if flight.departure.atc is not None:
            frequencies.append(flight.departure.atc)
        # TODO: If there ever are multiple AWACS, limit to mission relevant.
        frequencies.extend(awacs.freq for awacs in mission_data.awacs)
        frequencies.extend(jtac.freq for jtac in mission_data.jtacs)
        if (freq := flight.package.frequency) is not None:
            frequencies.append(freq)
        if flight.arrival != flight.departure and flight.arrival.atc is not None:
            frequencies.append(flight.arrival.atc)
        # TODO: Skip incompatible tankers.
        frequencies.extend(tanker.freq for tanker in mission_data.tankers)
        if flight.divert is not None and flight.divert.atc is not None:
            frequencies.append(flight.divert.atc)
        # Several support flights or airfields may share one frequency. Reserve
        # one preset per frequency, retaining the first occurrence's priority.
        return list(dict.fromkeys(frequencies))

    @staticmethod
    def _assign_sequential(
        flight: FlightData,
        radio_id: int,
        first_channel: int,
        frequencies: list[RadioFrequency],
    ) -> None:
        channels = iter(range(first_channel, flight.num_radio_channels(radio_id) + 1))
        for frequency in frequencies:
            # Channel 1 may already hold this frequency for intra-flight use.
            # A preset on the other radio must not suppress this radio's mirror.
            if any(c.radio_id == radio_id for c in flight.channels_for(frequency)):
                continue
            try:
                flight.assign_channel(radio_id, next(channels), frequency)
            except StopIteration:
                # Any remaining channels are nice-to-haves, but not necessary
                # for the few aircraft with a small number of channels.
                break

    def assign_dcs_atc_channels(
        self, flight: FlightData, mission_data: MissionData
    ) -> None:
        """Presets matching DCS-ATC and SkyEye (personal branch).

        Inter-flight radio, most important first, each frequency once:
        departure airfield (ATIS, Ground/Tower/Departure/Approach; for a carrier
        Strike/Marshal/Tower/Paddles and Red Crown), the Centers on the route,
        AWACS (SkyEye 269.0, then the in-game AWACS), JTACs, the package, the
        arrival airfield, tankers, then the divert airfield if there's room. A station the inter-flight
        radio can't tune goes on the intra-flight radio's spare channels.
        """
        from game.radio.dcsatc import SKYEYE_AWACS, Station

        atc = mission_data.dcs_atc
        assert atc is not None
        if self.intra_flight_radio_index is not None:
            flight.label_channel(
                self.intra_flight_radio_index,
                1,
                flight.intra_flight_channel,
                flight.custom_name or "Flight",
                "Flight",
            )
        if self.inter_flight_radio_index is None:
            return
        radio_id = self.inter_flight_radio_index
        first = self._first_inter_channel()
        if self.flight_on_inter_radio:
            flight.label_channel(
                radio_id,
                1,
                flight.intra_flight_channel,
                flight.custom_name or "Flight",
                "Flight",
            )
        last = flight.num_radio_channels(radio_id)

        def airfield(
            runway: Optional[RunwayData], role: str
        ) -> list[tuple[str, Station]]:
            if runway is None:
                return []
            name = runway.airfield_name
            section = f"{role}: {name}"
            airport = atc.airport_named(name)
            if airport is None:
                if runway.atc is None:
                    return []
                if any(c.freq == runway.atc for c in mission_data.carriers):
                    # DCS-ATC: every carrier station shares the ship's frequency.
                    found = [
                        (section, Station("Strike/Marshal/Tower/Paddles", runway.atc))
                    ]
                    if (red_crown := mission_data.red_crowns.get(name)) is not None:
                        found.append((section, Station("Red Crown", red_crown)))
                    return found
                return [(section, Station("ATC", runway.atc))]
            stations = atc.airfield_stations(airport, runway.atc)
            return [
                (section, replace(s, label=s.label.removeprefix(f"{name} ")))
                for s in stations
            ]

        same_field = flight.arrival == flight.departure
        side = flight.friendly.name.lower()
        route = [w.position for w in flight.waypoints]
        stations: list[tuple[str, Station]] = []
        stations += airfield(
            flight.departure, "Departure & Arrival" if same_field else "Departure"
        )
        stations += [
            ("Enroute", Station(c.name, c.freq)) for c in atc.centers_along(route, side)
        ]
        stations.append(("Support", Station("AWACS (SkyEye)", SKYEYE_AWACS)))
        # The AI AWACS flying in the mission, after SkyEye.
        stations += [
            ("Support", Station(f"AWACS {a.callsign}", a.freq))
            for a in mission_data.awacs
            if a.blue == flight.friendly  # the enemy's AWACS isn't ours
        ]
        stations += [
            ("Support", Station(f"JTAC {j.callsign}", j.freq))
            for j in mission_data.jtacs
            if j.blue == flight.friendly
        ]
        if (freq := flight.package.frequency) is not None:
            stations.append(("Support", Station("Package", freq)))
        else:
            # No shared package frequency (flights on their own frequencies):
            # preset the other flights in the package instead.
            for other in mission_data.flights:
                if other is not flight and other.package is flight.package:
                    stations.append(
                        (
                            "Package",
                            Station(
                                f"{other.callsign} ({other.flight_type})",
                                other.intra_flight_channel,
                            ),
                        )
                    )
        if not same_field:
            stations += airfield(flight.arrival, "Arrival")
        stations += [
            ("Support", Station(f"Tanker {t.callsign}", t.freq))
            for t in mission_data.tankers
            if t.blue == flight.friendly  # the enemy's tankers aren't ours
        ]
        stations += airfield(flight.divert, "Divert")

        used: set[RadioFrequency] = {flight.intra_flight_channel}
        radio = getattr(flight.aircraft_type, "inter_flight_radio", None)
        # Stations the main radio can't tune (e.g. a VHF-only ATIS on a UHF
        # radio) go on the flight radio's spare channels, when it can tune them.
        second_id = self.intra_flight_radio_index
        second_radio = flight.aircraft_type.intra_flight_radio
        second_ok = second_id is not None and second_id != radio_id
        second_last = (
            flight.num_radio_channels(second_id)
            if second_ok and second_id is not None
            else 0
        )
        second_channel = 2
        channel = first
        for section, station in stations:
            freq = station.tunable_on(radio) if channel <= last else None
            if freq is not None:
                if freq in used:
                    continue
                used.add(freq)
                flight.label_channel(radio_id, channel, freq, station.label, section)
                channel += 1
                continue
            if not second_ok or second_channel > second_last:
                continue
            assert second_id is not None
            alt = station.tunable_on(second_radio) if second_radio else None
            if alt is None or alt in used:
                continue  # neither radio can tune it, or it's already preset
            used.add(alt)
            flight.label_channel(second_id, second_channel, alt, station.label, section)
            second_channel += 1

    @classmethod
    def from_cfg(cls, cfg: dict[str, Any]) -> CommonRadioChannelAllocator:
        return CommonRadioChannelAllocator(
            inter_flight_radio_index=cfg["inter_flight_radio_index"],
            intra_flight_radio_index=cfg["intra_flight_radio_index"],
            flight_on_inter_radio=cfg.get("flight_on_inter_radio", False),
        )

    @classmethod
    def name(cls) -> str:
        return "common"

    def assign_from_squadron_presets(self, flight: FlightData) -> None:
        presets = flight.squadron.radio_presets
        for radio in presets:
            radio_id = 1
            if self.intra_flight_radio_index and radio == "intra_flight":
                radio_id = self.intra_flight_radio_index
            elif self.inter_flight_radio_index and radio == "inter_flight":
                radio_id = self.inter_flight_radio_index
            elif type(radio) == int:
                radio_id = radio
            for channel, freq in enumerate(presets[radio], start=1):
                flight.assign_channel(radio_id, channel, freq)


@dataclass(frozen=True)
class NoOpChannelAllocator(RadioChannelAllocator):
    """Channel allocator for aircraft that don't support preset channels."""

    def assign_channels_for_flight(
        self, flight: FlightData, mission_data: MissionData
    ) -> None:
        pass

    @classmethod
    def name(cls) -> str:
        return "noop"


@dataclass(frozen=True)
class FarmerRadioChannelAllocator(RadioChannelAllocator):
    """Preset channel allocator for the MiG-19P."""

    def assign_channels_for_flight(
        self, flight: FlightData, mission_data: MissionData
    ) -> None:
        # The Farmer only has 6 preset channels. It also only has a VHF radio,
        # and currently our ATC data and AWACS are only in the UHF band.
        radio_id = 1
        flight.assign_channel(radio_id, 1, flight.intra_flight_channel)
        # TODO: Assign 4-6 to VHF frequencies of departure, arrival, and divert.
        # TODO: Assign 2 and 3 to AWACS if it is VHF.

    @classmethod
    def name(cls) -> str:
        return "farmer"


@dataclass(frozen=True)
class ViggenRadioChannelAllocator(RadioChannelAllocator):
    """Preset channel allocator for the AJS37."""

    def assign_channels_for_flight(
        self, flight: FlightData, mission_data: MissionData
    ) -> None:
        # The Viggen's preset channels are handled differently from other
        # aircraft. Since 2.7.9 the group channels will not be generated automatically
        # anymore. So we have to set AWACS and JTAC manually. There are also seven
        # special channels we can modify. We'll set the first channel of the main radio
        # to the intra-flight channel, and the first three emergency channels to each
        # of the flight plan's airfields. The fourth emergency channel is always
        # the guard channel.
        radio_id = 1

        # Possible Group Channels (100-139)
        channel_alloc = iter(range(1, 40))

        # Intra-Flight channel on Special 1 and Group 100 (required by module)
        flight.assign_channel(radio_id, 41, flight.intra_flight_channel)  # Special 1
        flight.assign_channel(
            radio_id, next(channel_alloc), flight.intra_flight_channel
        )

        for awacs in mission_data.awacs:
            flight.assign_channel(radio_id, next(channel_alloc), awacs.freq)

        for jtac in mission_data.jtacs:
            flight.assign_channel(radio_id, next(channel_alloc), jtac.freq)

        if flight.departure.atc is not None:
            flight.assign_channel(radio_id, 44, flight.departure.atc)  # FR24 E
        if flight.arrival.atc is not None:
            flight.assign_channel(radio_id, 45, flight.arrival.atc)  # FR24 F
        if flight.divert is not None and flight.divert.atc is not None:
            flight.assign_channel(radio_id, 46, flight.divert.atc)  # FR24 G

    @classmethod
    def name(cls) -> str:
        return "viggen"


@dataclass(frozen=True)
class SCR522RadioChannelAllocator(RadioChannelAllocator):
    """Preset channel allocator for the SCR522 WW2 radios. (4 channels)"""

    def assign_channels_for_flight(
        self, flight: FlightData, mission_data: MissionData
    ) -> None:
        radio_id = 1
        flight.assign_channel(radio_id, 1, flight.intra_flight_channel)
        if flight.departure.atc is not None:
            flight.assign_channel(radio_id, 2, flight.departure.atc)
        if flight.arrival.atc is not None:
            flight.assign_channel(radio_id, 3, flight.arrival.atc)

        # TODO : Some GCI on Channel 4 ?

    @classmethod
    def name(cls) -> str:
        return "SCR-522"


@dataclass(frozen=True)
class ARC5RadioChannelAllocator(RadioChannelAllocator):
    """Preset channel allocator for the ARC-5 WW2 radios. (4 channels)"""

    def assign_channels_for_flight(
        self, flight: FlightData, mission_data: MissionData
    ) -> None:
        radio_id = 1
        flight.assign_channel(radio_id, 1, flight.intra_flight_channel)
        if flight.departure.atc is not None:
            flight.assign_channel(radio_id, 2, flight.departure.atc)
        if flight.arrival.atc is not None:
            flight.assign_channel(radio_id, 3, flight.arrival.atc)

        # TODO : Some GCI on Channel 4 ?

    @classmethod
    def name(cls) -> str:
        return "ARC-5"


class ChannelNamer:
    """Base class allowing channel name customization per-aircraft.

    Most aircraft will want to customize this behavior, but the default is
    reasonable for any aircraft with numbered radios.
    """

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        """Returns the name of the channel for the given radio and channel."""
        return f"COMM{radio_id} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "default"


class SingleRadioChannelNamer(ChannelNamer):
    """Channel namer for the aircraft with only a single radio.

    Aircraft like the MiG-19P and the MiG-21bis only have a single radio, so
    it's not necessary for us to name the radio when naming the channel.
    """

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        return f"Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "single"


class HueyChannelNamer(ChannelNamer):
    """Channel namer for the UH-1H."""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        return f"COM3 Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "huey"


class MirageChannelNamer(ChannelNamer):
    """Channel namer for the M-2000."""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        radio_name = ["UHF", "V/UHF"][radio_id - 1]
        return f"{radio_name} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "mirage"


class MirageF1CEChannelNamer(ChannelNamer):
    """Channel namer for the Mirage-F1CE."""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        radio_name = ["V/UHF", "UHF"][radio_id - 1]
        return f"{radio_name} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "mirage-f1CE"


class ApacheChannelNamer(ChannelNamer):
    """Channel namer for the AH-64D Apache"""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        # From the manual: Radio identifier (“VHF” for ARC-186, “UHF” for ARC-164,
        # “FM1” for first ARC-201D, “FM2” for second ARC-201D, or “HF” for ARC-220).
        radio_name = [
            "VHF",  # ARC-186
            "UHF",  # ARC-164
            "FM1",  # first ARC-201D
            "FM2",  # second ARC-201D
            "HF",  # ARC-220
        ][radio_id - 1]
        return f"{radio_name} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "apache"


class TomcatChannelNamer(ChannelNamer):
    """Channel namer for the F-14."""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        radio_name = ["UHF", "VHF/UHF"][radio_id - 1]
        return f"{radio_name} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "tomcat"


class ViggenChannelNamer(ChannelNamer):
    """Channel namer for the AJS37."""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        special_channels = [
            "FR 22 Special 1",
            "FR 22 Special 2",
            "FR 22 Special 3",
            "FR 24 E",
            "FR 24 F",
            "FR 24 G",
            "FR 24 H",
        ]
        if channel_id >= 41:  # Special channels are 41-47
            return special_channels[channel_id - 41]
        return f"FR 22 Group {99 + channel_id}"

    @classmethod
    def name(cls) -> str:
        return "viggen"


class ViperChannelNamer(ChannelNamer):
    """Channel namer for the F-16."""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        return f"COM{radio_id} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "viper"


class SCR522ChannelNamer(ChannelNamer):
    """
    Channel namer for P-51 & P-47D
    """

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        if channel_id > 3:
            return "?"
        else:
            return f"Button " + "ABCD"[channel_id - 1]

    @classmethod
    def name(cls) -> str:
        return "SCR-522"


class ARC5ChannelNamer(ChannelNamer):
    """
    Channel namer for F4U-1D Corsair
    """

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        if channel_id > 3:
            return "?"
        else:
            return f"Channel " + "1234"[channel_id - 1]

    @classmethod
    def name(cls) -> str:
        return "ARC-5"


class LegacyWarthogChannelNamer(ChannelNamer):
    """Channel namer for the legacy A-10C."""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        radio_name = {
            1: "VHF AM",
            2: "UHF",
            3: "VHF FM",
        }[radio_id]
        return f"{radio_name} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "a10c-legacy"


class WarthogChannelNamer(ChannelNamer):
    """Channel namer for the legacy A-10C II"""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        radio_name = {
            1: "COM 1",
            2: "UHF",
            3: "VHF FM",
        }[radio_id]
        return f"{radio_name} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "a10c-ii"


class PhantomChannelNamer(ChannelNamer):
    """Channel namer for the F-14."""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        radio_name = ["COMM", "AUX"][radio_id - 1]
        return f"{radio_name} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "phantom"


class KiowaChannelNamer(ChannelNamer):
    """Channel namer for OH58D Kiowa Warrior"""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        radio_name = ["UHF AM", "VHF AM", "VHF FM1", "VHF FM2"][radio_id - 1]
        return f"{radio_name} Ch {channel_id}"

    @classmethod
    def name(cls) -> str:
        return "kiowa"


class FulcrumChannelNamer(ChannelNamer):
    """Channel namer for the MiG-29 Fulcrum A"""

    @staticmethod
    def channel_name(radio_id: int, channel_id: int) -> str:
        return f"Ch {channel_id -1}"

    @classmethod
    def name(cls) -> str:
        return "fulcrum"
