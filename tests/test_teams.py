"""Teams UI, source identities, mode isolation, and bounded card layout."""

from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image
from prydwen.games.star_rail.models.builds import Synergy
from prydwen.games.star_rail.models.sections import (
    GuideEntity,
    ModeAnalytics,
    ObservedValue,
    PartnerUsage,
    TeamMeasurement,
)

from hsr_guide import TeamsCardRenderer, surface
from hsr_guide.data import render_assets
from hsr_guide.teams_surface import partners_for, portrait, team_row


def seed(model, assets):
    for reference in render_assets(model, card="teams"):
        if assets.image(reference) is None:
            assets.cache.put(assets.key(reference), Image.new("RGBA", (120, 120), (80, 120, 190, 255)))


@pytest.fixture
def bounded_panels(monkeypatch):
    panels = []
    original_panel, original_put = surface.panel, surface.put
    monkeypatch.setattr(surface, "bgimg", lambda width, height, *args: Image.new("RGBA", (width, height), "#0c101f"))

    def panel(title, glyph, content, width, height, accent, scale):
        assert content.width <= width - 36
        assert content.height + 73 <= height
        panels.append((title, glyph, height))
        return original_panel(title, glyph, content, width, height, accent, scale)

    def put(destination, image, left, top):
        if image is not None:
            assert 0 <= int(left) <= destination.width - image.width
            assert 0 <= int(top) <= destination.height - image.height
        return original_put(destination, image, left, top)

    monkeypatch.setattr(surface, "panel", panel)
    monkeypatch.setattr(surface, "put", put)
    return panels


def test_four_mode_columns_use_supplied_icons_and_models(analytics_build, assets, bounded_panels):
    seed(analytics_build, assets)
    with patch.object(type(analytics_build), "model_dump", side_effect=AssertionError("Use modeled objects")):
        image = TeamsCardRenderer(assets).render(analytics_build)
    assert image.mode == "RGB"
    assert image.size == (1920, 1080)
    assert [title for title, _, _ in bounded_panels] == ["MoC", "PF", "AS", "Anomaly"]
    assert [Path(icon).name for _, icon, _ in bounded_panels] == [
        "memory-of-chaos.png", "pure-fiction.png", "apocalyptic-shadow.png", "anomaly-arbitration.png",
    ]
    assert all(Path(icon).is_file() for _, icon, _ in bounded_panels)


def test_many_synergies_expand_the_strip_without_clipping(analytics_build, assets, bounded_panels):
    synergy = Synergy(characters=["Dan Heng • Permansor Terrae"], character_assets=[analytics_build.character.drawcard],
                      role="Imaginary Preservation", note="")
    build = analytics_build.model_copy(update={"synergies": [synergy] * 12})
    seed(build, assets)
    image = TeamsCardRenderer(assets).render(build)
    assert image.size == (1920, 1080)
    assert bounded_panels[-1][0] == "Synergy Characters"
    assert bounded_panels[-1][2] > 150


def test_synergy_only_card_and_empty_source_are_explicit(build, assets, bounded_panels, monkeypatch):
    synergy = Synergy(characters=[build.character.name], character_assets=[build.character.drawcard], note="")
    model = build.model_copy(update={"synergies": [synergy]})
    assert TeamsCardRenderer(assets).render(model).size == (1920, 1080)
    assert [title for title, _, _ in bounded_panels] == ["Synergy Characters"]
    labels = []
    original = surface.wrapt

    def text(label, *args, **kwargs):
        labels.append(label)
        return original(label, *args, **kwargs)

    monkeypatch.setattr(surface, "wrapt", text)
    assert TeamsCardRenderer(assets).render(build).size == (1920, 1080)
    assert bounded_panels[-1][0] == "No Published Teams"
    assert "No team or synergy recommendations are published for this character." in labels


def test_anomaly_partners_match_aa_without_borrowing_other_modes(analytics_build):
    partner = PartnerUsage(character=GuideEntity(name="Partner"), usage=ObservedValue(display="0%", value=0))
    anomaly = ModeAnalytics(mode="aa", label="Anomaly Arbitration", partners=[partner])
    unrelated = ModeAnalytics(mode="moc", label="Anomaly Arbitration", partners=[])
    model = analytics_build.model_copy(update={
        "analytics": analytics_build.analytics.model_copy(update={"modes": [unrelated, anomaly]}),
    })
    assert partners_for(model, model.teams[0]) is anomaly
    assert partners_for(model, model.teams[1]) is None


def test_missing_portraits_and_zero_measurements_remain_visible(analytics_build, assets, bounded_panels, monkeypatch):
    measurement = TeamMeasurement(label="Avg. score", value=ObservedValue(display="0", value=0, unit="score"))
    team = analytics_build.teams[0].variants[0].model_copy(update={
        "rank": 10000, "character_assets": [], "application_rate": "0%", "measurements": [measurement],
    })
    seen = []
    original = surface.T

    def text(label, *args, **kwargs):
        seen.append(label)
        return original(label, *args, **kwargs)

    monkeypatch.setattr(surface, "T", text)
    token = surface._ASSET_STORE.set(assets)
    try:
        image = team_row(team, 500, 1, surface.GOLD, 1, True)
        assert portrait("Missing", None, 48).size == (48, 48)
    finally:
        surface._ASSET_STORE.reset(token)
    assert image.width == 500
    assert {"0", "SCORE", "USAGE 0%", "#10000"} <= set(seen)
