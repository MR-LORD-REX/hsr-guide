"""Pipeline output paths, failure isolation, and consumer metadata contracts."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from hsr_guide import BuildDataUnavailable, BuildMetadata, BuildRenderError, HSR_Guide, TierListMetadata
from hsr_guide.data import load_model, save_model


class Source:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None


async def test_modeled_build_publishes_only_guide_and_reserves_three_cards(tmp_path, build, assets):
    guide = HSR_Guide(tmp_path, assets=assets, repository="owner/repository")
    result = await guide.render_build_card(build, height=1080)
    assert result == tmp_path / "outputs/builds/acheron/guide/guide.png"
    for kind in ("materials", "analytics", "detailed"):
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


@pytest.mark.parametrize("card", ["materials", "analytics", "detailed"])
async def test_future_cards_are_explicitly_unimplemented(tmp_path, card):
    with pytest.raises(NotImplementedError, match="reserved"):
        await HSR_Guide(tmp_path).render_build_card("acheron", card=card)
    assert list(tmp_path.iterdir()) == []


async def test_batch_publishes_successes_before_reporting_every_failure(tmp_path, build, assets, monkeypatch):
    source = Source()
    source.list_characters = AsyncMock(return_value=[
        SimpleNamespace(name="Acheron", identifier="acheron"), SimpleNamespace(name="Pending", identifier="pending"),
    ])
    source.character_build = AsyncMock(side_effect=[build, build.model_copy(update={"light_cones": []})])
    guide = HSR_Guide(tmp_path, assets=assets, concurrency=1)
    monkeypatch.setattr(guide, "_source", lambda: source)

    def render(model, height):
        path = tmp_path / f"outputs/builds/{model.character.slug}/guide/guide.png"
        guide._save_image(Image.new("RGB", (24, 24)), path)
        return path

    monkeypatch.setattr(guide, "_render_image", render)
    with pytest.raises(BuildRenderError) as caught:
        await guide.render_all_builds()
    assert caught.value.errors[0][0] == "Pending"
    assert caught.value.rendered_paths == [tmp_path / "outputs/builds/acheron/guide/guide.png"]
    metadata = load_model(tmp_path / "outputs/builds/metadata.json", BuildMetadata)
    assert [character.slug for character in metadata.characters] == ["acheron"]
    assert metadata.characters[0].images["guide"].raw_git_url is None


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
    monkeypatch.setattr(guide, "_render_image", lambda model, height: tmp_path / "unused.png")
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


def test_invalid_configuration_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="concurrency"):
        HSR_Guide(tmp_path, concurrency=0)
    with pytest.raises(ValueError, match="repository"):
        HSR_Guide(tmp_path, repository="https://example.com/repo")

