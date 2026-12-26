"""SDK behavior against the published archive and its metadata contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hsr_guides import (
    BuildCharacter,
    BuildMetadata,
    CardURL,
    CharacterGuide,
    Client,
    TierListGuide,
    TierListIndex,
    TierListMetadata,
)


@pytest.fixture
async def client(base_url, tmp_path):
    async with Client(base_url=base_url, cache_dir=tmp_path / "cache") as instance:
        yield instance


async def test_fetch_guide_returns_validated_character_and_cards(client):
    guide = await client.fetch_guide("acheron")
    assert isinstance(guide, CharacterGuide)
    assert isinstance(guide.character, BuildCharacter)
    assert guide.character.name == "Acheron"
    assert guide.character.official_id == 1308
    assert set(guide.cards) == {"guide", "analytics", "teams"}
    assert guide.url("guide") == guide.cards["guide"].raw_git_url
    assert guide.url("guide").endswith("/outputs/builds/acheron/guide/guide.png")
    assert guide.urls["teams"].width == guide.cards["teams"].width
    assert isinstance(guide.urls["teams"], CardURL)


@pytest.mark.parametrize("identifier", ["acheron", "Acheron", "ACHERON", "mei", 1308, "1308", "1308 "])
async def test_fetch_guide_resolves_slug_name_alias_and_official_id(client, identifier):
    guide = await client.fetch_guide(identifier)
    assert guide.character.slug == "acheron"


async def test_fetch_guide_rejects_unknown_character(client):
    with pytest.raises(LookupError):
        await client.fetch_guide("not-a-real-character")


async def test_fetch_guide_url_only_returns_card_urls(client):
    urls = await client.fetch_guide("bronya", url_only=True)
    assert set(urls) == {"guide", "analytics", "teams"}
    assert all(isinstance(card, CardURL) and card.url for card in urls.values())


async def test_fetch_tier_list_returns_metadata_and_image(client):
    tier = await client.fetch_tier_list("MOC")
    assert isinstance(tier, TierListGuide)
    assert tier.mode == "MOC"
    assert isinstance(tier.metadata, TierListMetadata)
    assert tier.metadata.mode == "MOC"
    assert tier.metadata.placements
    assert tier.image.raw_git_url.endswith("/outputs/tierlist/moc/tierlist.png")


async def test_fetch_tier_list_accepts_lowercase_and_rejects_other_modes(client):
    tier = await client.fetch_tier_list("as")
    assert tier.mode == "AS"
    with pytest.raises(ValueError):
        await client.fetch_tier_list("SOMETHING")


async def test_fetch_tier_list_url_only(client):
    card = await client.fetch_tier_list("PF", url_only=True)
    assert isinstance(card, CardURL)
    assert card.url.endswith("/outputs/tierlist/pf/tierlist.png")


async def test_discovery_indexes_validate(client):
    builds = await client.fetch_builds()
    tierlists = await client.fetch_tier_lists()
    assert isinstance(builds, BuildMetadata)
    assert isinstance(tierlists, TierListIndex)
    assert len(builds.characters) > 50
    assert [entry.mode for entry in tierlists.tierlists] == ["MOC", "PF", "AS"]


async def test_download_image_caches_png_bytes(client):
    card = await client.fetch_tier_list("MOC", url_only=True)
    data = await client.download_image(card)
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    stored = client.assets._stored(card.path)
    assert stored.is_file()
    assert stored.read_bytes() == data


async def test_download_image_rejects_external_urls(client):
    with pytest.raises(ValueError):
        await client.download_image("https://example.com/image.png")


async def test_second_client_reads_metadata_from_cache_without_network(client, tmp_path):
    await client.fetch_guide("acheron")
    offline = Client(base_url="http://127.0.0.1:9/", cache_dir=tmp_path / "cache", ttl=3600)
    guide = await offline.fetch_guide("acheron")
    assert guide.character.name == "Acheron"


async def test_force_new_refreshes_metadata_and_falls_back_on_failure(client, tmp_path):
    guide = await client.fetch_guide("acheron")
    assert guide.character.name == "Acheron"
    # A dead base URL with a fresh cache still answers via force_new fallback.
    offline = Client(base_url="http://127.0.0.1:9/", cache_dir=tmp_path / "cache", ttl=3600)
    cached = await offline.fetch_guide("acheron", force_new=True)
    assert cached.character.slug == "acheron"


async def test_update_assets_refreshes_alias_and_metadata_snapshots(client):
    client.update_assets()
    assert client.assets.aliases_path.is_file()
    assert json.loads(client.assets.aliases_path.read_text(encoding="utf-8"))["mei"] == 1308
    assert client.assets._stored("outputs/builds/metadata.json").is_file()
    assert client.assets._stored("outputs/tierlist/moc/metadata.json").is_file()
    updated = await client.fetch_guide("mei")
    assert updated.character.slug == "acheron"


async def test_bundled_aliases_are_used_without_a_cache(tmp_path, base_url):
    client = Client(base_url=base_url, cache_dir=tmp_path / "empty", preload=False)
    assert client.assets.read_aliases()["acheron"] == 1308
    assert client.assets.read_aliases()["mei"] == 1308


async def test_models_validate_published_metadata_files(client):
    project = Path(__file__).resolve().parents[1]
    index = BuildMetadata.model_validate_json((project / "outputs/builds/metadata.json").read_bytes())
    for character in index.characters:
        record = BuildCharacter.model_validate_json(
            (project / "outputs/builds" / character.slug / "metadata.json").read_bytes()
        )
        assert record == character
    tier_index = TierListIndex.model_validate_json(
        (project / "outputs/tierlist/metadata.json").read_bytes()
    )
    for entry in tier_index.tierlists:
        metadata = TierListMetadata.model_validate_json((project / entry.metadata_path).read_bytes())
        assert metadata.image == entry.image
