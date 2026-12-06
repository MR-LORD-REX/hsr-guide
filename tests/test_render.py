"""Pure typed rendering preserves the approved fixed-width drawing surfaces."""

from unittest.mock import patch

import pytest
from PIL import Image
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

