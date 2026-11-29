"""Plugin consumers tolerate missing settings and use the active campaign."""

import os
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from game.plugins import LuaPlugin, LuaPluginManager
from game.plugins.luaplugin import PluginSettings
from game.settings import Settings


@pytest.fixture
def plugins(monkeypatch: pytest.MonkeyPatch) -> dict[str, LuaPlugin]:
    result = {}
    for name in ("ctld",):
        plugin = LuaPlugin.from_json(
            name, Path("resources/plugins") / name / "plugin.json"
        )
        assert plugin is not None
        result[name] = plugin
    monkeypatch.setattr(LuaPluginManager, "_plugins", result)
    monkeypatch.setattr(LuaPluginManager, "_plugins_loaded", True)
    return result


@pytest.fixture(scope="module")
def app() -> Any:
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("value", [False, 0, "", None])
def test_existing_plugin_values_are_not_replaced(value: Any) -> None:
    option = PluginSettings("test.value", 42)
    option.set_value(value)
    assert option.get_value == value


@pytest.mark.parametrize("name", ["ctld"])
def test_missing_plugin_and_option_values_use_manifest_defaults(
    plugins: dict[str, LuaPlugin], name: str
) -> None:
    plugin = plugins[name]
    settings = Settings()
    plugin.set_settings(settings)
    settings.plugins.clear()
    assert plugin.enabled == plugin.definition.enabled_by_default
    for option in plugin.options:
        assert option.get_value == option.value
        assert settings.plugin_option(option.identifier) == option.value
