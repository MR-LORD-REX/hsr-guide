"""Typed dashboard fidelity, measured zeroes, sparse sources, and bounded layout."""

import math
from unittest.mock import patch

import pytest
from PIL import Image
from prydwen.games.star_rail.models.sections import (
    CharacterAnalytics,
    EquipmentUsage,
    EquipmentUsagePart,
    GuideEntity,
    ModeAnalytics,
    ObservedValue,
)

from hsr_guide import AnalyticsCardRenderer, surface
from hsr_guide.analytics_surface import bar, equipment_name, fraction, icon_box, render_analytics, wrapped
from hsr_guide.data import render_assets


@pytest.fixture
def dashboard_bounds(monkeypatch):
    panels = []
    original_panel, original_put = surface.panel, surface.put
    monkeypatch.setattr(surface, "bgimg", lambda width, height, *args: Image.new("RGBA", (width, height), "#0c101f"))

    def panel(title, glyph, content, width, height, accent, scale):
        assert content.width <= width - 36
        assert content.height + 73 <= height
        panels.append((title, width, height))
        return original_panel(title, glyph, content, width, height, accent, scale)

    def put(destination, image, left, top):
        if image is not None:
            assert 0 <= int(left) <= destination.width - image.width, (image.size, destination.size, left)
            assert 0 <= int(top) <= destination.height - image.height, (image.size, destination.size, top)
        return original_put(destination, image, left, top)

    monkeypatch.setattr(surface, "panel", panel)
    monkeypatch.setattr(surface, "put", put)
    return panels


def seed(build, assets):
    for reference in render_assets(build, card="analytics"):
        assets.cache.put(assets.key(reference), Image.new("RGBA", (120, 120), (80, 120, 190, 255)))


def test_full_dashboard_renders_models_with_the_supplied_five_panels(usage_build, assets, dashboard_bounds):
    seed(usage_build, assets)
    with patch.object(type(usage_build), "model_dump", side_effect=AssertionError("renderer must use models")):
        image = AnalyticsCardRenderer(assets).render(usage_build)
    assert image.mode == "RGB" and image.size == (1920, 1080)
    assert [title for title, _, _ in dashboard_bounds] == [
        "Top Light Cones", "Top Relics", "Top Planars", "Relic Stat Usage", "Usage by Eidolon",
    ]
    assert dashboard_bounds[-2][1] > dashboard_bounds[-1][1]


@pytest.mark.parametrize("section", ["light_cones", "relic_sets", "planar_sets", "main_stats", "eidolons"])
def test_a_single_section_uses_the_whole_dashboard(section, usage_build, assets, dashboard_bounds):
    analytics = CharacterAnalytics(available=True, **{section: getattr(usage_build.analytics, section)})
    model = usage_build.model_copy(update={"analytics": analytics})
    seed(model, assets)
    assert AnalyticsCardRenderer(assets).render(model).size == (1920, 1080)
    assert len(dashboard_bounds) == 1
    assert dashboard_bounds[0][1] == 1920 - 56


@pytest.mark.parametrize("available", [False, True])
def test_empty_analytics_has_an_explicit_source_message(available, build, assets, dashboard_bounds, monkeypatch):
    model = build.model_copy(update={"analytics": CharacterAnalytics(
        available=available, unavailable_reason="Source statistics are unavailable.",
    )})
    labels, original = [], surface.T

    def text(label, *args, **kwargs):
        labels.append(label)
        return original(label, *args, **kwargs)

    monkeypatch.setattr(surface, "T", text)
    assert AnalyticsCardRenderer(assets).render(model).size == (1920, 1080)
    assert dashboard_bounds[0][0] == "No Published Analytics"
    assert "Source statistics are unavailable." in labels


def test_unavailable_flag_does_not_show_stale_statistics(usage_build, assets, dashboard_bounds):
    model = usage_build.model_copy(update={"analytics": usage_build.analytics.model_copy(update={"available": False})})
    assert AnalyticsCardRenderer(assets).render(model).size == (1920, 1080)
    assert [title for title, _, _ in dashboard_bounds] == ["No Published Analytics"]


@pytest.mark.parametrize("sections", [("light_cones", "eidolons"),
                                     ("relic_sets", "planar_sets", "main_stats"), ("main_stats", "eidolons")])
def test_partial_rows_share_the_available_area(sections, usage_build, assets, dashboard_bounds):
    analytics = CharacterAnalytics(available=True, **{key: getattr(usage_build.analytics, key) for key in sections})
    model = usage_build.model_copy(update={"analytics": analytics})
    seed(model, assets)
    assert AnalyticsCardRenderer(assets).render(model).size == (1920, 1080)
    assert len(dashboard_bounds) == len(sections)


def test_mode_partner_samples_are_not_substituted_for_combined_usage(build, assets, dashboard_bounds):
    analytics = CharacterAnalytics(available=True, modes=[ModeAnalytics(mode="aa", label="Anomaly", sample_size=999)])
    model = build.model_copy(update={"analytics": analytics})
    assert AnalyticsCardRenderer(assets).render(model).size == (1920, 1080)
    assert [title for title, _, _ in dashboard_bounds] == ["No Published Analytics"]


def test_zero_sample_size_and_long_character_names_are_preserved(usage_build, assets, dashboard_bounds, monkeypatch):
    model = usage_build.model_copy(update={
        "character": usage_build.character.model_copy(update={"name": "Trailblazer of the Distant Constellation " * 4}),
        "analytics": usage_build.analytics.model_copy(update={"sample_size": 0}),
    })
    labels, original = [], surface.T

    def text(label, *args, **kwargs):
        labels.append(label)
        return original(label, *args, **kwargs)

    monkeypatch.setattr(surface, "T", text)
    seed(model, assets)
    assert AnalyticsCardRenderer(assets).render(model).size == (1920, 1080)
    assert "Based on 0 runs" in labels


@pytest.mark.parametrize("value, expected", [(None, 0), (0, 0), (-20, 0), (150, 1),
                                           (float("nan"), 0), (float("inf"), 0), (25, .25)])
def test_usage_fractions_are_safe_without_converting_missing_values_to_observations(value, expected):
    observation = ObservedValue(display="N/A" if value is None else f"{value}%", value=value)
    assert fraction(observation) == expected
    if value is None:
        assert observation.value is None
    elif math.isnan(value):
        assert math.isnan(observation.value)
    else:
        assert observation.value == value


def test_zero_bar_has_no_accent_pixels():
    image = bar(100, 10, 0, (255, 0, 0))
    assert not any(color == (255, 0, 0, 255) for _, color in image.getcolors())
    assert any(color == (255, 0, 0, 255) for _, color in bar(100, 10, 1, (255, 0, 0)).getcolors())


def test_missing_equipment_art_uses_a_bounded_shared_glyph(assets):
    token = surface._ASSET_STORE.set(assets)
    try:
        icon = icon_box(None, 46, rounded=True, fallback="lightcone")
        assert icon.size == (46, 46) and icon.getbbox() is not None
    finally:
        surface._ASSET_STORE.reset(token)


def test_mixed_relic_combinations_keep_each_set_and_actual_flex_label():
    first = EquipmentUsagePart(item=GuideEntity(name="First Set"), pieces=2)
    second = EquipmentUsagePart(item=GuideEntity(name="Second Set"), pieces=2)
    observation = ObservedValue(display="0%", value=0)
    assert equipment_name(EquipmentUsage(items=[first, second], usage=observation)) == "2PC First Set + 2PC Second Set"
    assert equipment_name(EquipmentUsage(items=[first, EquipmentUsagePart(flex=True)], usage=observation)) == "2PC First Set + Flex"
    assert equipment_name(EquipmentUsage(items=[], usage=observation, label="Flex")) == "Flex"


@pytest.mark.parametrize("value, display", [(0, "0%"), (None, "N/A"), (float("nan"), "N/A")])
def test_zero_missing_and_nonfinite_eidolons_keep_aligned_icons(value, display, usage_build, assets, dashboard_bounds):
    eidolons = [entry.model_copy(update={"usage": ObservedValue(display=display, value=value),
                                         "icon": None if entry.level == 0 else entry.icon})
                for entry in usage_build.analytics.eidolons]
    model = usage_build.model_copy(update={"analytics": usage_build.analytics.model_copy(update={"eidolons": eidolons})})
    seed(model, assets)
    assert AnalyticsCardRenderer(assets).render(model).size == (1920, 1080)


def test_long_names_stats_percentages_and_sparse_eidolon_levels_fit(usage_build, assets, dashboard_bounds):
    analytics = usage_build.analytics
    entry = analytics.relic_sets[0]
    combination = entry.model_copy(update={"items": [
        EquipmentUsagePart(item=GuideEntity(name="Scholar of the Extremely Long Forgotten Constellation"), pieces=2),
        EquipmentUsagePart(item=GuideEntity(name="MessengerTraversingTheIncomprehensiblyLongHackerspace"), pieces=2),
    ]})
    slots = [slot.model_copy(update={"stats": [stat.model_copy(update={
        "stat": "Imaginary Damage Boost and an unusually long stat suggestion",
        "usage": ObservedValue(display="100.00%", value=100),
    }) for stat in slot.stats]}) for slot in analytics.main_stats]
    model = usage_build.model_copy(update={"analytics": analytics.model_copy(update={
        "relic_sets": [combination] * 5, "main_stats": slots, "eidolons": [analytics.eidolons[-1]],
    })})
    seed(model, assets)
    assert AnalyticsCardRenderer(assets).render(model).size == (1920, 1080)
    assert wrapped("Unbroken" * 30, 17, surface.TXT, 80).width <= 80


@pytest.mark.parametrize("height", [True, 1000, 1080.5])
def test_invalid_height_is_rejected(build, height):
    with pytest.raises(ValueError, match="1080"):
        render_analytics(build, height=height)


def test_unmodeled_input_is_rejected():
    with pytest.raises(TypeError, match="CharacterBuild"):
        render_analytics({})
