"""Pipeline output paths, failure isolation, and consumer metadata contracts."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from hsr_guide import (
    BuildCharacter,
    BuildDataUnavailable,
    BuildMetadata,
    BuildRenderError,
    HSR_Guide,
    TierListIndex,
    TierListMetadata,
)
from hsr_guide.data import load_model, save_model
from tools.verify_build_cards import verify


class Source:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None


async def test_modeled_build_uses_three_card_folders_and_removes_obsolete_outputs(tmp_path, build, assets):
    guide = HSR_Guide(tmp_path, assets=assets, repository="owner/repository")
    directory = tmp_path / "outputs/builds/acheron"
    for obsolete in ("materials", "detailed"):
        (directory / obsolete).mkdir(parents=True)
        (directory / obsolete / "old.png").write_bytes(b"obsolete")
    result = await guide.render_build_card(build, height=1080)
    assert result == tmp_path / "outputs/builds/acheron/guide/guide.png"
    assert {path.name for path in result.parents[1].iterdir() if path.is_dir()} == {"guide", "analytics", "teams"}
    for kind in ("analytics", "teams"):
        directory = result.parents[1] / kind
        assert directory.is_dir() and list(directory.iterdir()) == []
    metadata = load_model(tmp_path / "outputs/builds/metadata.json", BuildMetadata)
    character = metadata.characters[0]
    assert character.official_id == 1308
    assert set(character.images) == {"guide"}
    assert character.images["guide"].width == 1920
    assert character.images["guide"].source_sha256 == build.source.content_sha256
    assert character.images["guide"].raw_git_url.endswith("/main/outputs/builds/acheron/guide/guide.png")
    assert not list(tmp_path.rglob("*.webp"))
    assert not list(tmp_path.rglob(".asset-cache"))


async def test_unpublished_build_preserves_previous_image(tmp_path, build, assets):
    target = tmp_path / "outputs/builds/acheron/guide/guide.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"previous")
    with pytest.raises(BuildDataUnavailable, match="light cones"):
        await HSR_Guide(tmp_path, assets=assets).render_build_card(build.model_copy(update={"light_cones": []}))
    assert target.read_bytes() == b"previous"


async def test_teams_method_keeps_guide_metadata_and_does_not_require_equipment(tmp_path, analytics_build, assets, monkeypatch):
    guide = HSR_Guide(tmp_path, assets=assets, repository="owner/repository")
    monkeypatch.setattr(assets, "prepare", AsyncMock())
    original = await guide.render_build_card(analytics_build)
    build = analytics_build.model_copy(update={"light_cones": [], "relic_sets": []})
    result = await guide.teams(build)
    assert result == tmp_path / "outputs/builds/acheron/teams/teams.png"
    with Image.open(result) as image:
        assert image.size == (1920, 1080)
    character = load_model(result.parents[1] / "metadata.json", BuildCharacter)
    assert set(character.images) == {"guide", "teams"}
    assert character.images["guide"].path == original.relative_to(tmp_path).as_posix()
    assert character.images["teams"].raw_git_url.endswith("/outputs/builds/acheron/teams/teams.png")
    assert verify(tmp_path) == 2
    save_model(result.parents[1] / "metadata.json", character.model_copy(update={"name": "Outdated"}))
    with pytest.raises(ValueError, match="Character and build metadata differ"):
        verify(tmp_path)


async def test_missing_team_data_still_publishes_a_teams_card(tmp_path, build, assets, monkeypatch):
    source = Source()
    source.characters = AsyncMock(return_value=SimpleNamespace(
        characters=[SimpleNamespace(name="Acheron", identifier="acheron", is_released=None)],
    ))
    source.character_build = AsyncMock(return_value=build)
    guide = HSR_Guide(tmp_path, assets=assets)
    monkeypatch.setattr(guide, "_source", lambda: source)

    def render(model, height, card="guide"):
        path = tmp_path / f"outputs/builds/{model.character.slug}/{card}/{card}.png"
        guide._save_image(Image.new("RGB", (24, 24)), path)
        return path

    monkeypatch.setattr(guide, "_render_image", render)
    paths = await guide.render_all_builds()
    assert len(paths) == 3
    metadata = load_model(tmp_path / "outputs/builds/metadata.json", BuildMetadata)
    assert set(metadata.characters[0].images) == {"guide", "analytics", "teams"}


async def test_default_batch_renders_three_cards_from_one_source_fetch(tmp_path, analytics_build, assets, monkeypatch):
    source = Source()
    source.characters = AsyncMock(return_value=SimpleNamespace(
        characters=[SimpleNamespace(name="Acheron", identifier="acheron", is_released=None)],
    ))
    source.character_build = AsyncMock(return_value=analytics_build)
    guide = HSR_Guide(tmp_path, assets=assets)
    monkeypatch.setattr(guide, "_source", lambda: source)
    monkeypatch.setattr(assets, "prepare", AsyncMock())
    seen = []

    def render(model, height, card="guide"):
        seen.append((card, height))
        path = tmp_path / f"outputs/builds/{model.character.slug}/{card}/{card}.png"
        guide._save_image(Image.new("RGB", (24, 24)), path)
        return path

    monkeypatch.setattr(guide, "_render_image", render)
    paths = await guide.render_all_builds()
    assert seen == [("guide", 1200), ("analytics", 1080), ("teams", 1080)]
    assert [path.parent.name for path in paths] == ["guide", "analytics", "teams"]
    source.character_build.assert_awaited_once_with("acheron", detailed=False, force_new=False)
    assert [call.kwargs["card"] for call in assets.prepare.await_args_list] == ["guide", "analytics", "teams"]
    metadata = load_model(tmp_path / "outputs/builds/metadata.json", BuildMetadata)
    assert set(metadata.characters[0].images) == {"guide", "analytics", "teams"}


async def test_analytics_method_preserves_other_cards_and_publishes_metadata(tmp_path, usage_build, assets, monkeypatch):
    guide = HSR_Guide(tmp_path, assets=assets, repository="owner/repository")
    monkeypatch.setattr(assets, "prepare", AsyncMock())
    original = await guide.render_build_card(usage_build)
    teams = await guide.teams(usage_build)
    build = usage_build.model_copy(update={"light_cones": [], "relic_sets": []})
    result = await guide.analytics(build, height=1200)
    assert result == tmp_path / "outputs/builds/acheron/analytics/analytics.png"
    assert assets.prepare.await_args.kwargs["card"] == "analytics"
    character = load_model(result.parents[1] / "metadata.json", BuildCharacter)
    assert set(character.images) == {"guide", "analytics", "teams"}
    assert character.images["guide"].path == original.relative_to(tmp_path).as_posix()
    assert character.images["teams"].path == teams.relative_to(tmp_path).as_posix()
    assert character.images["analytics"].raw_git_url.endswith("/outputs/builds/acheron/analytics/analytics.png")
    assert (character.images["analytics"].width, character.images["analytics"].height) == (1920, 1200)
    assert verify(tmp_path) == 3


@pytest.mark.parametrize("card", ["materials", "detailed"])
async def test_removed_cards_are_rejected(tmp_path, card):
    with pytest.raises(ValueError, match="guide, analytics, teams"):
        await HSR_Guide(tmp_path).render_build_card("acheron", card=card)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("repository", [None, "owner/repository"])
async def test_batch_publishes_successes_before_reporting_every_failure(tmp_path, build, assets, monkeypatch, repository):
    if repository is None:
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    else:
        monkeypatch.setenv("GITHUB_REPOSITORY", repository)
    source = Source()
    source.characters = AsyncMock(return_value=SimpleNamespace(characters=[
        SimpleNamespace(name="Acheron", identifier="acheron", is_released=None),
        SimpleNamespace(name="Pending", identifier="pending", is_released=None),
    ]))
    source.character_build = AsyncMock(side_effect=[build, build.model_copy(update={"light_cones": []})])
    guide = HSR_Guide(tmp_path, assets=assets, concurrency=1)
    monkeypatch.setattr(guide, "_source", lambda: source)

    def render(model, height, card="guide"):
        path = tmp_path / f"outputs/builds/{model.character.slug}/guide/guide.png"
        guide._save_image(Image.new("RGB", (24, 24)), path)
        return path

    monkeypatch.setattr(guide, "_render_image", render)
    with pytest.raises(BuildRenderError) as caught:
        await guide.render_all_builds(cards=("guide",))
    assert caught.value.errors[0][0] == "Pending (guide)"
    assert caught.value.rendered_paths == [tmp_path / "outputs/builds/acheron/guide/guide.png"]
    metadata = load_model(tmp_path / "outputs/builds/metadata.json", BuildMetadata)
    assert [character.slug for character in metadata.characters] == ["acheron"]
    expected_url = (
        f"https://raw.githubusercontent.com/{repository}/main/outputs/builds/acheron/guide/guide.png"
        if repository else None
    )
    assert metadata.characters[0].images["guide"].raw_git_url == expected_url


async def test_batch_skips_explicitly_unreleased_characters(tmp_path, build, assets, monkeypatch):
    source = Source()
    source.characters = AsyncMock(return_value=SimpleNamespace(characters=[
        SimpleNamespace(name="Acheron", identifier="acheron", is_released=None),
        SimpleNamespace(name="Obsidian", identifier="obsidian", is_released=False),
    ]))
    source.character_build = AsyncMock(return_value=build)
    guide = HSR_Guide(tmp_path, assets=assets, concurrency=1)
    monkeypatch.setattr(guide, "_source", lambda: source)

    def render(model, height, card="guide"):
        path = tmp_path / f"outputs/builds/{model.character.slug}/{card}/{card}.png"
        guide._save_image(Image.new("RGB", (24, 24)), path)
        return path

    monkeypatch.setattr(guide, "_render_image", render)
    with pytest.raises(BuildRenderError) as caught:
        await guide.render_all_builds(cards=("guide",))

    assert caught.value.errors == [("Obsidian", "BuildDataUnavailable: Obsidian is not released")]
    assert len(caught.value.rendered_paths) == 1
    assert source.character_build.await_count == 1


async def test_identifier_object_uses_official_id_for_ambiguous_forms(tmp_path, build, assets, monkeypatch):
    from prydwen.games.star_rail.models.common import Identifier

    source = Source()
    source.character_build = AsyncMock(return_value=build)
    guide = HSR_Guide(tmp_path, assets=assets)
    monkeypatch.setattr(guide, "_source", lambda: source)
    await guide.render_build_card(Identifier(name="March 7th", identifier="march-7th", official_id=1001))
    source.character_build.assert_awaited_once_with(1001, detailed=False, force_new=False)


async def test_cached_source_still_prepares_runtime_images(tmp_path, build, assets, monkeypatch):
    save_model(tmp_path / "data/builds/acheron.json", build)
    guide = HSR_Guide(tmp_path, assets=assets)
    prepare = AsyncMock()
    monkeypatch.setattr(assets, "prepare", prepare)
    monkeypatch.setattr(guide, "_source", lambda: pytest.fail("Cached data must bypass source HTTP"))
    monkeypatch.setattr(guide, "_render_image", lambda model, height, card="guide": tmp_path / "unused.png")
    monkeypatch.setattr(guide, "_publish_metadata", lambda records: None)
    await guide.render_build_card("acheron", cached_data=True)
    assert prepare.call_args.args[0] == build


@pytest.mark.parametrize("mode", ["MOC", "PF", "AS"])
async def test_tier_metadata_preserves_role_duplicates_and_markers(tmp_path, tiers, assets, monkeypatch, mode):
    source = Source()
    for name in ("moc_tierlist", "pf_tierlist", "as_tierlist"):
        setattr(source, name, AsyncMock(return_value=tiers.model_copy(update={"mode": mode})))
    guide = HSR_Guide(tmp_path, assets=assets)
    monkeypatch.setattr(guide, "_source", lambda: source)
    result = await guide.tierlist(mode.lower())
    assert result == tmp_path / f"outputs/tierlist/{mode.lower()}/tierlist.png"
    metadata = load_model(result.with_name("metadata.json"), TierListMetadata)
    assert metadata.mode == mode
    assert metadata.tiers == ["T0", "T1"]
    assert len(metadata.placements) == 2
    assert {placement.role for placement in metadata.placements} == {"dps", "support"}
    assert all(placement.eidolon == "E2" for placement in metadata.placements)
    assert metadata.placements[0].marks == ["new", "up", "watchlist"]
    index = load_model(tmp_path / "outputs/tierlist/metadata.json", TierListIndex)
    assert [entry.mode for entry in index.tierlists] == [mode]
    assert index.tierlists[0].image == metadata.image


def test_invalid_configuration_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="concurrency"):
        HSR_Guide(tmp_path, concurrency=0)
    with pytest.raises(ValueError, match="repository"):
        HSR_Guide(tmp_path, repository="https://example.com/repo")

