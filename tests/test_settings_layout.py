"""How the settings dialog is laid out, as the settings themselves describe it.

Three things the pages rely on and nothing else enforces: a section a switch owns is
not also listed as a section of its own, a box within a section does not leak into
the section's own rows, and neither trick hides a setting from anything reading them
all -- the API among them.
"""

from __future__ import annotations

from game.settings import Settings
from game.settings.settings import (
    BUILDING_REPAIR_TUNING_SECTION,
    CAMPAIGN_MANAGEMENT_PAGE,
    GROUND_OBJECT_REPAIR_TUNING_SECTION,
    HQ_AUTOMATION_SECTION,
)


def test_a_section_a_switch_owns_is_not_listed_on_its_page() -> None:
    """It is reached from the gear on the switch, so listing it offers it twice."""
    assert GROUND_OBJECT_REPAIR_TUNING_SECTION not in list(
        Settings.sections(CAMPAIGN_MANAGEMENT_PAGE)
    )
    assert (
        GROUND_OBJECT_REPAIR_TUNING_SECTION in Settings.sections_opened_from_a_switch()
    )
    assert list(
        Settings.fields(CAMPAIGN_MANAGEMENT_PAGE, GROUND_OBJECT_REPAIR_TUNING_SECTION)
    ), "and it still has its settings"


def test_the_switch_that_owns_it_says_so() -> None:
    owners = [
        name
        for name, description in Settings.fields(
            CAMPAIGN_MANAGEMENT_PAGE, HQ_AUTOMATION_SECTION
        )
        if description.opens_section == GROUND_OBJECT_REPAIR_TUNING_SECTION
    ]
    assert owners == ["automate_ground_object_repairs"]


def test_both_repair_tuning_sections_are_behind_their_own_switch() -> None:
    listed = list(Settings.sections(CAMPAIGN_MANAGEMENT_PAGE))
    owned = Settings.sections_opened_from_a_switch()
    for section in (
        GROUND_OBJECT_REPAIR_TUNING_SECTION,
        BUILDING_REPAIR_TUNING_SECTION,
    ):
        assert section not in listed
        assert section in owned


def test_the_settings_that_cost_frames_live_with_the_other_ones() -> None:
    performance = {
        name for name, _ in Settings.fields("Mission Generator", "Performance")
    }
    for name in (
        "max_frontline_width",
        "ground_start_scenery_remove_triggers",
        "ground_start_trucks",
        "ground_start_trucks_roadbase",
        "ground_start_ground_power_trucks",
        "ground_start_ground_power_trucks_roadbase",
        "ground_start_airbase_statics_farps_remove",
    ):
        assert name in performance
