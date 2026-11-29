"""Plugin option help survives JSON loading and reaches labels and controls."""

from __future__ import annotations

import json
import os
from html import escape
from pathlib import Path
from typing import Any

import pytest

from game.plugins.luaplugin import LuaPlugin

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def qt_app() -> Any:
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


@pytest.mark.parametrize(
    "parent,child",
    [
        ("imac_avoid_sam_threats", "imac_never_divert_sead"),
        ("imac_evade_fighters", "imac_never_evade_fighter_missions"),
    ],
)
def test_imac_avoidance_exemptions_are_forced_only_when_parent_is_off(
    qt_app: Any, parent: str, child: str
) -> None:
    from types import SimpleNamespace
    from PySide6.QtWidgets import QCheckBox, QWidget
    from game.settings import Settings
    from game.settings.settings import IMAC_SECTION, MISSION_GENERATOR_PAGE
    from qt_ui.windows.settings.QSettingsWindow import AutoSettingsLayout

    settings = Settings(imac_enabled=True)
    container: Any = SimpleNamespace(settings=settings)
    widget = QWidget()
    layout = AutoSettingsLayout(
        MISSION_GENERATOR_PAGE, IMAC_SECTION, container, lambda: None
    )
    widget.setLayout(layout)
    box = next(box for box in layout.boxes if parent in box.settings_map)

    def refresh() -> None:
        layout.apply_visibility()

    box.on_settings_changed = refresh
    try:
        main = box.settings_map[parent]
        exception = box.settings_map[child]
        assert isinstance(main, QCheckBox) and isinstance(exception, QCheckBox)
        assert main.isChecked() and exception.isChecked() and exception.isEnabled()
        exception.setChecked(False)
        assert getattr(settings, child) is False
        main.setChecked(False)
        assert exception.isChecked() and not exception.isEnabled()
        assert not box.label_map[child].isEnabled()
        assert getattr(settings, child) is True
        main.setChecked(True)
        assert exception.isEnabled() and exception.isChecked()
        exception.setChecked(False)
        layout.update_from_settings()
        assert not exception.isChecked() and exception.isEnabled()
        setattr(settings, parent, False)
        setattr(settings, child, False)
        layout.update_from_settings()
        assert exception.isChecked() and not exception.isEnabled()
        assert getattr(settings, child) is True
        setattr(settings, child, False)
        layout.update_from_settings()
        assert exception.isChecked() and not exception.isEnabled()
        assert getattr(settings, child) is True
    finally:
        widget.close()


@pytest.mark.parametrize("value", [True, 20, 0.5, "text"])
@pytest.mark.parametrize("help_text", ["Range < 5 & height > 2.", ""])
def test_option_help_and_editing(
    qt_app: Any, tmp_path: Path, value: Any, help_text: str
) -> None:
    from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QLineEdit, QSpinBox

    from qt_ui.windows.settings.plugins import PluginOptionsBox

    option = {"mnemonic": "value", "nameInUI": "Value", "defaultValue": value}
    if help_text:
        option["descriptionInUI"] = help_text
    manifest = tmp_path / "plugin.json"
    manifest.write_text(
        json.dumps(
            {
                "nameInUI": "Test",
                "descriptionInUI": "Plugin description, not option help.",
                "specificOptions": [option],
                "scriptsWorkOrders": [],
                "configurationWorkOrders": [],
            }
        )
    )
    plugin = LuaPlugin.from_json("testhelp", manifest)
    assert plugin is not None
    assert plugin.options[0].description == help_text
    box = PluginOptionsBox(plugin)
    try:
        widget = box.widgets["testhelp.value"]
        expected = f"<qt>{escape(help_text)}</qt>" if help_text else ""
        assert box.labels["testhelp.value"].toolTip() == expected
        assert widget.toolTip() == expected
        if isinstance(widget, QCheckBox):
            widget.setChecked(False)
            assert plugin.options[0].get_value is False
        elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            widget.setValue(2)
            assert plugin.options[0].get_value == 2
        elif isinstance(widget, QLineEdit):
            widget.setText("edited")
            assert plugin.options[0].get_value == "edited"
        else:
            pytest.fail("Missing option control")
    finally:
        box.close()
