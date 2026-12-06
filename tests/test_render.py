"""Pure typed rendering preserves the approved fixed-width drawing surfaces."""

from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw
from prydwen.games.star_rail.models.builds import TracePriority, TraceStep
from prydwen.games.star_rail.models.common import CharacterStats

from hsr_guide import AssetStore, BuildCardRenderer, ImageCache, TierListCardRenderer, surface
from hsr_guide.tier_surface import BG, GROUP_H, HEADER_H, ROLE_W, TIER_W, TITLE_H


def test_guide_draws_models_without_dictionary_serialization(build, assets):
    with patch.object(type(build), "model_dump", side_effect=AssertionError("Renderer must use the model")):
        image = BuildCardRenderer(assets).render(build, height=1080)
    assert image.mode == "RGB"
    assert image.size == (1920, 1080)
    assert image.getbbox() == (0, 0, 1920, 1080)


def test_missing_optional_sections_and_unknown_stats_render(build, assets, monkeypatch):
    labels = []
    original = surface.T

    def text(label, *args, **kwargs):
        labels.append(label)
        return original(label, *args, **kwargs)

    monkeypatch.setattr(surface, "T", text)
    minimal = build.model_copy(update={
        "stats": CharacterStats(), "relic_sets": [],
        "light_cones": [build.light_cones[0].model_copy(update={"score_text": None})],
    })
    image = BuildCardRenderer(assets).render(minimal)
    assert image.size == (1920, 1200)
    assert not any("None" in label for label in labels)


@pytest.mark.parametrize("height", [800, 1080.5, True])
def test_invalid_height_fails_before_drawing(build, assets, height):
    with pytest.raises(ValueError, match="height"):
        BuildCardRenderer(assets).render(build, height=height)


def test_raw_dictionary_is_not_a_renderer_input(assets):
    with pytest.raises(TypeError, match="CharacterBuild"):
        BuildCardRenderer(assets).render({})


def test_missing_hero_art_is_explicit(tmp_path, build):
    renderer = BuildCardRenderer(AssetStore(tmp_path, cache=ImageCache()))
    with pytest.raises(FileNotFoundError, match="prepare"):
        renderer.render(build)
    assert list(tmp_path.iterdir()) == []


def test_tier_grid_preserves_dimensions_colors_duplicates_and_empty_tiers(tiers, assets):
    with patch.object(type(tiers), "model_dump", side_effect=AssertionError("Renderer must use the model")):
        image = TierListCardRenderer(assets).render(tiers)
    assert image.mode == "RGB"
    assert image.width == TIER_W + ROLE_W * 4 == 1280
    assert image.getpixel((0, 0)) == BG
    row_top = TITLE_H + HEADER_H + GROUP_H
    assert image.getpixel((0, row_top)) == (244, 79, 79)
    assert len(tiers.tiers) == 2
    assert sum(len(role.characters) for role in tiers.tiers[0].roles) == 2


def test_empty_tier_list_is_rejected(tiers, assets):
    with pytest.raises(ValueError, match="no tiers"):
        TierListCardRenderer(assets).render(tiers.model_copy(update={"groups": []}))


def test_bad_role_grid_is_rejected(tiers, assets):
    with pytest.raises(ValueError, match="four role"):
        TierListCardRenderer(assets).render(tiers.model_copy(update={"roles": tiers.roles[:3]}))


def test_cached_images_cannot_be_mutated_by_drawing(build, assets):
    before = assets.image(build.character.drawcard)
    BuildCardRenderer(assets).render(build, height=1080)
    after = assets.image(build.character.drawcard)
    assert isinstance(after, Image.Image)
    assert after.tobytes() == before.tobytes()


@pytest.mark.parametrize("width", [500, 320])
def test_long_trace_priority_fits_available_width(build, assets, width, monkeypatch):
    labels = ["Memosprite Skill", "Skill", "Talent", "Ultimate", "Memosprite Talent", "Basic ATK"]
    traces = TracePriority(
        skill_steps=[TraceStep(label=label) for label in labels],
        skill_operators=[">", ">", "=", ">", ">"],
    )
    seen = []
    original = surface.T

    def text(label, *args, **kwargs):
        seen.append(label)
        return original(label, *args, **kwargs)

    monkeypatch.setattr(surface, "T", text)
    token = surface._ASSET_STORE.set(assets)
    try:
        row = surface.s_tracepriority(build.model_copy(update={"trace_priority": traces}), width, .92, surface.GOLD)
    finally:
        surface._ASSET_STORE.reset(token)
    assert 0 < row.width <= width
    assert row.height > 0
    assert all(word in seen for label in labels for word in label.split())
    assert not any("…" in label for label in seen)


def test_short_trace_priority_keeps_existing_size(build, assets):
    traces = TracePriority(
        skill_steps=[TraceStep(label=label) for label in ["Ultimate", "Skill", "Talent", "Basic"]],
        skill_operators=[">", ">", ">"],
    )
    build = build.model_copy(update={"trace_priority": traces})
    token = surface._ASSET_STORE.set(assets)
    try:
        narrow = surface.s_tracepriority(build, 500, .92, surface.GOLD)
        wide = surface.s_tracepriority(build, 1000, .92, surface.GOLD)
    finally:
        surface._ASSET_STORE.reset(token)
    assert narrow.size == wide.size
    assert narrow.tobytes() == wide.tobytes()


def test_hero_moves_up_twenty_percent_inside_its_frame(build, assets):
    artwork = Image.new("RGBA", (300, 600))
    draw = ImageDraw.Draw(artwork)
    for row in range(artwork.height):
        draw.line((0, row, artwork.width - 1, row), fill=(row % 256, row // 3, 100, 255))
    assets.cache.put(assets.key(build.character.drawcard), artwork)
    width, height = 200, 400
    offset = round(height * .2)
    token = surface._ASSET_STORE.set(assets)
    try:
        original = surface.hero(build, width, height, fade=(), lift=0)
        raised = surface.hero(build, width, height, fade=())
    finally:
        surface._ASSET_STORE.reset(token)
    assert raised.size == original.size == (width, height)
    assert raised.crop((0, 0, width, height - offset)).tobytes() == original.crop((0, offset, width, height)).tobytes()
    assert raised.getpixel((width // 2, height - 1))[3] == 0

