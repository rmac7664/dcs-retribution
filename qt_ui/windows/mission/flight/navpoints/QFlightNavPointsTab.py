"""The "Nav points" tab: F-14 navigation points and F-4E waypoint types.

Shows what mission generation will pick for each point and lets the player choose
something else. Only used when a player flies the flight; AI flights ignore it.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from game.ato.flight import Flight
from game.ato.navpoints import (
    PHANTOM_TAGS,
    TOMCAT_POINTS,
    NavPointChoice,
    automatic_phantom_tag,
    automatic_tomcat_points,
    can_tag,
    is_phantom,
    is_tomcat,
    tomcat_point_options,
)

AUTOMATIC = "auto"
NONE = "none"


def has_nav_points(flight: Flight) -> bool:
    return is_tomcat(flight) or is_phantom(flight)


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: #8E9DAA;")
    return label


class QFlightNavPointsTab(QFrame):
    def __init__(self, flight: Flight) -> None:
        super().__init__()
        self.flight = flight
        layout = QVBoxLayout(self)
        layout.addWidget(
            _note(
                'Only used when a player flies this flight. "Automatic" shows what '
                "the mission will get unless you choose something else."
            )
        )
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(self.area)
        self.rebuild()

    def showEvent(self, event: QShowEvent) -> None:
        # The route may have changed on the Waypoints tab since this was built.
        self.rebuild()
        super().showEvent(event)

    def rebuild(self) -> None:
        body = QWidget()
        grid = QGridLayout(body)
        grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        if is_tomcat(self.flight):
            self._tomcat_rows(grid)
        elif is_phantom(self.flight):
            self._phantom_rows(grid)
        self.area.setWidget(body)

    # -------------------------------------------------------------- F-14

    def _tomcat_rows(self, grid: QGridLayout) -> None:
        automatic = automatic_tomcat_points(self.flight)
        options = tomcat_point_options(self.flight)
        for row, (code, title) in enumerate(TOMCAT_POINTS.items()):
            grid.addWidget(QLabel(f"{code}  {title}"), row, 0)
            combo = QComboBox()
            auto = automatic.get(code)
            combo.addItem(
                f"Automatic: {auto.label}" if auto else "Automatic: none", AUTOMATIC
            )
            combo.addItem("No point", NONE)
            group = None
            for group_name, choice in options:
                if group_name != group:
                    combo.insertSeparator(combo.count())
                    group = group_name
                combo.addItem(f"{group_name}: {choice.label}", choice)
            combo.setCurrentIndex(self._tomcat_index(combo, code))
            combo.currentIndexChanged.connect(
                lambda _i, c=code, box=combo: self._tomcat_chosen(c, box)
            )
            grid.addWidget(combo, row, 1)
        grid.setColumnStretch(1, 1)

    def _tomcat_index(self, combo: QComboBox, code: str) -> int:
        chosen: Optional[NavPointChoice] = self.flight.tomcat_points.get(code)
        if chosen is None:
            return 0
        if chosen.position is None:
            return 1
        for index in range(combo.count()):
            data = combo.itemData(index)
            if (
                isinstance(data, NavPointChoice)
                and data.label == chosen.label
                and data.position == chosen.position
            ):
                return index
        # Chosen earlier but no longer in the list (a waypoint that moved, a site
        # that was destroyed): keep it, and show it.
        combo.addItem(f"Chosen: {chosen.label}", chosen)
        return combo.count() - 1

    def _tomcat_chosen(self, code: str, combo: QComboBox) -> None:
        data = combo.currentData()
        if data == AUTOMATIC:
            self.flight.tomcat_points.pop(code, None)
        elif data == NONE:
            self.flight.tomcat_points[code] = NavPointChoice("none", None)
        elif isinstance(data, NavPointChoice):
            self.flight.tomcat_points[code] = NavPointChoice(data.label, data.position)

    # -------------------------------------------------------------- F-4E

    def _phantom_rows(self, grid: QGridLayout) -> None:
        grid.addWidget(
            _note(
                'Each tag is added to the waypoint\'s name ("INGRESS IP"), and Jester '
                "acts on it. JOIN, SPLIT and racetrack points can't be tagged: mission "
                "generation finds them by name. For a nav fix (VIP), add a waypoint on "
                "the Waypoints tab and tag it here."
            ),
            0,
            0,
            1,
            2,
        )
        for number, waypoint in enumerate(self.flight.flight_plan.waypoints):
            row = number + 1
            grid.addWidget(QLabel(f"{number}  {waypoint.display_name}"), row, 0)
            combo = QComboBox()
            if not can_tag(waypoint):
                combo.addItem("Can't be tagged", None)
                combo.setEnabled(False)
                grid.addWidget(combo, row, 1)
                continue
            auto = automatic_phantom_tag(waypoint)
            combo.addItem(f"Automatic: {auto or 'none'}", None)
            combo.addItem("No tag", "")
            for tag, meaning in PHANTOM_TAGS.items():
                combo.addItem(f"{tag}  {meaning}", tag)
            current = waypoint.nav_tag
            index = 0 if current is None else max(0, combo.findData(current))
            combo.setCurrentIndex(index)
            combo.currentIndexChanged.connect(
                lambda _i, w=waypoint, box=combo: setattr(
                    w, "nav_tag", box.currentData()
                )
            )
            grid.addWidget(combo, row, 1)
        grid.setColumnStretch(1, 1)
