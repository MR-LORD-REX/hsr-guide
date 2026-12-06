"""Pure typed rendering preserves the approved fixed-width drawing surfaces."""

from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw
from prydwen.games.star_rail.models.builds import (
    BuildRating,
    EditorTeam,
    EditorTeamMember,
    EditorTeamSlot,
    StatTarget,
    Synergy,
    TraceBonus,
    TracePriority,
    TraceStep,
)
from prydwen.games.star_rail.models.common import CharacterStats

from hsr_guide import AssetStore, BuildCardRenderer, ImageCache, TierListCardRenderer, surface
from hsr_guide.data import render_assets, top_teams
from hsr_guide.tier_surface import BG, GROUP_H, HEADER_H, ROLE_W, TIER_W, TITLE_H


@pytest.mark.parametrize("width,scale", [(648, .58), (648, 1), (648, 1.6), (320, 1)])
def test_material_grid_uses_large_tiles_and_combined_quantities(materials_build, assets, monkeypatch, width, scale):
    labels, sizes = [], []
    original_text, original_icon, original_put = surface.T, surface.material_icon, surface.put

    def text(label, *args, **kwargs):
        labels.append(label)
        return original_text(label, *args, **kwargs)

    def icon(reference, size, accent):
        sizes.append(size)
        return original_icon(reference, size, accent)

    def put(destination, image, left, top):
        if image is not None:
            assert 0 <= int(left) <= destination.width - image.width
            assert 0 <= int(top) <= destination.height - image.height
        return original_put(destination, image, left, top)

    monkeypatch.setattr(surface, "T", text)
    monkeypatch.setattr(surface, "material_icon", icon)
    monkeypatch.setattr(surface, "put", put)
    token = surface._ASSET_STORE.set(assets)
    before = assets.image(materials_build.character.drawcard)
    try:
        panel = surface.s_mats(materials_build, width, scale, surface.GOLD)
    finally:
        surface._ASSET_STORE.reset(token)
    assert panel.width == width
    assert panel.height <= 320
    assert len(sizes) == 10
    assert min(sizes) > 42 * scale
    assert labels == ["x3.3M", "x56", "x71", "x65", "x73", "x8", "x18", "x69", "x139", "x12"]
    assert assets.image(materials_build.character.drawcard).tobytes() == before.tobytes()


def test_material_tiles_have_highlighted_backgrounds_and_missing_icon_fallback(assets):
    token = surface._ASSET_STORE.set(assets)
    try:
        icon = surface.material_icon(None, 102, surface.GOLD)
    finally:
        surface._ASSET_STORE.reset(token)
    assert icon.size == (102, 102)
    assert icon.getpixel((0, 0))[3] == 0
    assert icon.getpixel((12, 12))[3] == 255
    assert icon.getpixel((12, 12)) != icon.getpixel((82, 82))
    assert icon.getpixel((40, 99))[:3] == surface.GOLD


@pytest.mark.parametrize("quantity,text,expected", [
    (3308000, "3,308,000", "x3.3M"), (3000000, "3,000,000", "x3M"),
    (12000, "12,000", "x12K"), (139, "139", "x139"), (0, "0", "x0"),
    (None, "variable", "xvariable"),
])
def test_material_quantity_formats_counts_without_changing_totals(quantity, text, expected):
    assert surface.material_quantity(quantity, text) == expected


@pytest.mark.parametrize("name,expected_lines", [
    ("Acheron", ["Acheron"]),
    ("March 7th • Evernight", ["March 7th • Evernight"]),
    ("Dan Heng • Permansor Terrae", ["Dan Heng •", "Permansor Terrae"]),
    ("Dan Heng • Imbibitor Lunae", ["Dan Heng •", "Imbibitor Lunae"]),
    ("Trailblazer • Remembrance", ["Trailblazer •", "Remembrance"]),
])
def test_character_name_shrinks_then_wraps_at_a_readable_minimum(name, expected_lines, monkeypatch):
    labels = []
    original = surface.T

    def text(label, size, color=surface.TXT):
        labels.append((label, size))
        return original(label, size, color)

    monkeypatch.setattr(surface, "T", text)
    image = surface.character_name(name, 482, .92)
    assert image.width <= 482
    assert [label for label, _ in labels] == expected_lines
    assert all(48 <= size <= 84 for _, size in labels)
    if len(expected_lines) > 1:
        assert all(size == 48 for _, size in labels)
    if name == "Acheron":
        assert image.tobytes() == original(name, 92 * .92, surface.TXT).tobytes()


def test_character_name_wraps_unspaced_names_without_losing_letters(monkeypatch):
    name = "UnusuallyLongUnspacedCharacterName" * 3
    labels = []
    original = surface.T

    def text(label, size, color=surface.TXT):
        labels.append(label)
        image = original(label, size, color)
        assert image.width <= 482
        assert size >= 48
        return image

    monkeypatch.setattr(surface, "T", text)
    image = surface.character_name(name, 482, .92)
    assert image.width == 482
    assert "".join(labels) == name


@pytest.mark.parametrize("groups", [
    [("Damage dealer", None), ("Support DPS", None)],
    [("Damage dealer", "Eidolon 0"), ("Damage dealer", "Eidolon 6")],
])
def test_rating_rows_preserve_each_role_condition_and_mode(groups, monkeypatch):
    ratings = [BuildRating(role=role, condition=condition, mode=mode, tier=tier)
               for role, condition in groups for mode, tier in [("AS", "T0.5"), ("MoC", "T1.5"), ("PF", "T1")]]
    seen, labels = [], []
    original_chip, original_text, original_put = surface.chip_rating, surface.T, surface.put

    def chip(rating, scale):
        seen.append((rating.role, rating.condition, rating.mode, rating.tier))
        return original_chip(rating, scale)

    def text(label, *args, **kwargs):
        labels.append(label)
        return original_text(label, *args, **kwargs)

    def put(destination, image, left, top):
        if image is not None:
            assert 0 <= int(left) <= destination.width - image.width
            assert 0 <= int(top) <= destination.height - image.height
        return original_put(destination, image, left, top)

    monkeypatch.setattr(surface, "chip_rating", chip)
    monkeypatch.setattr(surface, "T", text)
    monkeypatch.setattr(surface, "put", put)
    image = surface.rating_rows(ratings, 482, .92)
    assert image.width == 482
    assert image.height < 130
    assert seen == [(role, condition, mode, tier) for role, condition in groups
                    for mode, tier in [("MoC", "T1.5"), ("PF", "T1"), ("AS", "T0.5")]]
    assert all(role in labels and (condition is None or condition in labels) for role, condition in groups)


def test_single_role_ratings_keep_the_original_badge_appearance():
    ratings = [BuildRating(role="Sustain", mode=mode, tier="T0.5") for mode in ("MoC", "PF", "AS")]
    original = surface.Hs([surface.chip_rating(rating, .92) for rating in ratings], 9)
    actual = surface.rating_rows(ratings, 482, .92)
    left = (482 - original.width) // 2
    assert actual.crop((left, 0, left + original.width, original.height)).tobytes() == original.tobytes()
    assert surface.rating_rows([], 482, .92) is None


def test_guide_draws_models_without_dictionary_serialization(build, assets):
    with patch.object(type(build), "model_dump", side_effect=AssertionError("Renderer must use the model")):
        image = BuildCardRenderer(assets).render(build, height=1080)
    assert image.mode == "RGB"
    assert image.size == (1920, 1080)
    assert image.getbbox() == (0, 0, 1920, 1080)


@pytest.mark.parametrize("limit", [3, 2, 1])
def test_fallback_teams_keep_all_four_modes_and_use_top_teams_title(analytics_build, assets, monkeypatch, limit):
    labels = []
    original = surface.T

    def text(label, *args, **kwargs):
        labels.append(label)
        return original(label, *args, **kwargs)

    monkeypatch.setattr(surface, "T", text)
    token = surface._ASSET_STORE.set(assets)
    try:
        sections = surface._cs(analytics_build, surface.SPEC_L, 640, surface.GOLD, 1, .92, limit)
    finally:
        surface._ASSET_STORE.reset(token)
    assert [title for title, _, _ in sections] == ["Light Cones", "Top Teams"]
    assert [label for label in labels if label.startswith("Top ")] == [
        "Top MoC Team", "Top PF Team", "Top AS Team", "Top Anomaly Team",
    ]


def test_editorial_teams_take_priority_over_analytics(analytics_build, assets):
    editorial = EditorTeam(name="Editorial Team", slots=[EditorTeamSlot(members=[
        EditorTeamMember(name=analytics_build.character.name, asset=analytics_build.character.drawcard),
    ])])
    model = analytics_build.model_copy(update={"editorial_teams": [editorial]})
    assert top_teams(model) == []
    assert not any("/teams/" in str(asset.source_url) for asset in render_assets(model))
    token = surface._ASSET_STORE.set(assets)
    try:
        sections = surface._cs(model, surface.SPEC_L, 640, surface.GOLD, 1, .92, 3)
    finally:
        surface._ASSET_STORE.reset(token)
    assert [title for title, _, _ in sections] == ["Light Cones", "Teams"]


@pytest.mark.parametrize("height", [1080, 1200])
def test_four_mode_teams_fit_with_maximum_light_cones_and_synergies(analytics_build, assets, monkeypatch, height):
    model = analytics_build.model_copy(update={
        "light_cones": analytics_build.light_cones * 4,
        "synergies": [Synergy(characters=[f"Character {index}"], note="") for index in range(9)],
    })
    panels = []
    original = surface.panel

    def panel(title, glyph, content, width, panel_height, accent, scale):
        assert content.height + int(46 * scale) + int(18 * scale) // 2 + int(18 * scale) <= panel_height
        panels.append((title, panel_height))
        return original(title, glyph, content, width, panel_height, accent, scale)

    monkeypatch.setattr(surface, "panel", panel)
    token = surface._ASSET_STORE.set(assets)
    try:
        with patch.object(type(model), "model_dump", side_effect=AssertionError("Use typed models")):
            column = surface.fit_cols(model, [surface.SPEC_L], [640], height - 114, surface.GOLD, 1, 12)[0]
    finally:
        surface._ASSET_STORE.reset(token)
    assert column.size == (640, height - 114)
    assert [title for title, _ in panels] == ["Light Cones", "Top Teams", "Synergies"]
    assert sum(panel_height for _, panel_height in panels) + 24 <= column.height


@pytest.mark.parametrize("size", [60, 54])
def test_character_portraits_are_thirty_percent_larger(build, assets, size):
    token = surface._ASSET_STORE.set(assets)
    try:
        portrait = surface.chip(build.character.name, build.character.drawcard, size, lab=False)
    finally:
        surface._ASSET_STORE.reset(token)
    assert portrait.size == (int(size * 1.3), int(size * 1.3))


def test_light_cone_art_is_thirty_percent_larger(build, assets, monkeypatch):
    sizes = []
    original = surface.asset

    def asset(reference, size=None, trim=False):
        sizes.append(size)
        return original(reference, size, trim)

    monkeypatch.setattr(surface, "asset", asset)
    token = surface._ASSET_STORE.set(assets)
    try:
        surface.s_lc(build, 604, 1, surface.GOLD)
    finally:
        surface._ASSET_STORE.reset(token)
    assert sizes == [int(104 * 1.3)]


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


@pytest.mark.parametrize("with_bonuses", [False, True])
def test_long_stat_target_wraps_without_clipping_or_truncation(build, assets, monkeypatch, with_bonuses):
    target = "Base Speed / 134 / 160 with buffs and additional breakpoints"
    build = build.model_copy(update={
        "stat_targets": [StatTarget(stat="Speed", target=target)],
        "trace_bonuses": [TraceBonus(stat="ATK", value="+18%")] if with_bonuses else [],
    })
    rendered_lines = []
    original_text = surface.T
    original_put = surface.put

    def text(label, size, color=surface.TXT):
        if size in (25, 26):
            rendered_lines.append(label)
        return original_text(label, size, color)

    def put(destination, source, x, y):
        if source is not None:
            assert x >= 0 and y >= 0
            assert x + source.width <= destination.width
            assert y + source.height <= destination.height
        return original_put(destination, source, x, y)

    monkeypatch.setattr(surface, "T", text)
    monkeypatch.setattr(surface, "put", put)
    token = surface._ASSET_STORE.set(assets)
    try:
        image = surface.s_goalsbonus(build, 648, 1, surface.GOLD)
    finally:
        surface._ASSET_STORE.reset(token)
    assert image is not None
    assert len(rendered_lines) >= 3
    assert " ".join(rendered_lines) == target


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


def test_dense_relic_recommendations_reduce_to_the_available_rows(build, assets):
    group = build.relic_sets[0]
    dense = build.model_copy(update={"relic_sets": [group.model_copy(update={
        "recommendations": group.recommendations * 12,
    }), *build.relic_sets[1:]]})
    token = surface._ASSET_STORE.set(assets)
    try:
        full = surface.s_relics(dense, 660, .58, surface.GOLD, 3)
        compact = surface.s_relics(dense, 660, .58, surface.GOLD, 1)
    finally:
        surface._ASSET_STORE.reset(token)
    assert compact.height < full.height

