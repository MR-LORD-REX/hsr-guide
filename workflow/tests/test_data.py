"""Runtime requests share memory and never create downloaded asset files."""

import asyncio
from io import BytesIO

import aiohttp
import pytest
from PIL import Image

from hsr_guide import AssetStore, ImageCache, ReferenceData
from hsr_guide.data import (
    combined_materials,
    load_model,
    ranked_teams,
    render_assets,
    save_model,
    team_modes,
    top_teams,
)


def test_combined_materials_adds_shared_totals_without_changing_source(materials_build):
    before = materials_build.model_copy(deep=True)
    materials = combined_materials(materials_build)
    assert [(material.name, material.quantity) for material in materials] == [
        ("Credit", 3308000), ("Component", 56), ("Valve", 71), ("Ascension", 65), ("Engine", 73),
        ("Tracks", 8), ("Spirit", 18), ("Essence", 69), ("Incinerator", 139), ("Boss", 12),
    ]
    assert materials[0].quantity_text == "3,308,000"
    assert materials_build == before
    assert materials[0] is not materials_build.profile.materials[0].materials[0]


def test_combined_materials_preserves_unknown_amounts_and_recovers_icons(materials_build):
    first = materials_build.profile.materials[0].materials[0]
    materials_build.profile.materials[0].materials[0] = first.model_copy(update={
        "name": " CREDIT ", "quantity": None, "quantity_text": "variable", "icon": None,
    })
    combined = combined_materials(materials_build)
    assert len(combined) == 10
    assert combined[0].quantity is None
    assert combined[0].quantity_text == "variable + 3,000,000"
    assert combined[0].icon == materials_build.profile.materials[1].materials[0].icon


class ImageResponse:
    status = 200

    def __init__(self, content: bytes) -> None:
        self.content = self
        self.payload = content

    async def __aenter__(self):
        await asyncio.sleep(0)
        return self

    async def __aexit__(self, *args):
        return None

    def raise_for_status(self):
        return None

    async def iter_chunked(self, size):
        yield self.payload


class ImageSession:
    def __init__(self) -> None:
        self.calls: list[str] = []
        buffer = BytesIO()
        Image.new("RGBA", (30, 60), "red").save(buffer, format="PNG")
        self.content = buffer.getvalue()

    def get(self, url, **kwargs):
        self.calls.append(url)
        return ImageResponse(self.content)


async def test_parallel_stores_fetch_each_url_once_and_never_write_files(tmp_path, build):
    cache = ImageCache()
    first, second = AssetStore(tmp_path, cache=cache), AssetStore(tmp_path, cache=cache)
    session = ImageSession()
    await asyncio.gather(first.prepare(build, session=session), second.prepare(build, session=session))
    assert len(session.calls) == len(set(session.calls)) == len(render_assets(build))
    assert first.image(build.character.drawcard).size == (30, 60)
    await second.prepare(build, session=session)
    assert len(session.calls) == len(render_assets(build))
    assert list(tmp_path.iterdir()) == []


async def test_teams_cache_fetches_ranked_portraits_but_not_guide_equipment(tmp_path, analytics_build):
    store, session = AssetStore(tmp_path, cache=ImageCache()), ImageSession()
    await store.prepare(analytics_build, card="teams", session=session)
    references = render_assets(analytics_build, card="teams")
    assert len(session.calls) == len({str(reference.source_url) for reference in references})
    assert not any("light-cones/" in url or "relics/" in url for url in session.calls)
    assert all(store.image(reference) is not None for reference in references)
    assert [mode.mode for mode in team_modes(analytics_build)] == ["moc", "pf", "as", "anomaly"]
    assert [team.rank for team in ranked_teams(analytics_build.teams[0])] == [2, 20, None]
    assert list(tmp_path.iterdir()) == []


async def test_refresh_replaces_only_memory_and_cache_reads_are_copies(tmp_path, build):
    store, session = AssetStore(tmp_path, cache=ImageCache()), ImageSession()
    await store.prepare(build, session=session)
    downloaded = len(session.calls)
    image = store.image(build.character.drawcard)
    image.putpixel((0, 0), (0, 0, 255, 255))
    assert store.image(build.character.drawcard).getpixel((0, 0)) == (255, 0, 0, 255)
    await store.prepare(build, session=session, refresh=True)
    assert len(session.calls) == downloaded * 2
    assert list(tmp_path.iterdir()) == []


async def test_shared_stat_icon_requires_no_network(tmp_path, build):
    generic = build.character.drawcard.model_copy(update={
        "provider": "nanoka", "ref": "stat:Attack", "local_name": "IconAttack.webp",
        "relative_path": "skillicons/IconAttack.webp",
    })
    model = build.model_copy(update={"character": build.character.model_copy(update={"drawcard": generic}),
                                     "light_cones": [], "relic_sets": []})
    session, store = ImageSession(), AssetStore(tmp_path, cache=ImageCache())
    await store.prepare(model, session=session)
    assert session.calls == []
    assert store.image(generic) is not None


def test_same_filename_different_urls_never_collide(assets, build):
    first = build.character.drawcard
    second = first.model_copy(update={"source_url": "https://cdn.prydwen.gg/other/acheron.webp"})
    assets.cache.put(assets.key(second), Image.new("RGBA", (2, 2), "blue"))
    assert assets.image(first).size == (300, 600)
    assert assets.image(second).getpixel((0, 0)) == (0, 0, 255, 255)


async def test_tiers_fetch_portraits_without_unused_splash_arts(tmp_path, tiers, build):
    unrelated = build.light_cones[0].asset
    groups = [group.model_copy(update={"tiers": [tier.model_copy(update={
        "roles": [role.model_copy(update={"characters": [
            character.model_copy(update={"drawcard": unrelated}) for character in role.characters
        ]}) for role in tier.roles],
    }) for tier in group.tiers]}) for group in tiers.groups]
    model = tiers.model_copy(update={"groups": groups})
    store, session = AssetStore(tmp_path, cache=ImageCache()), ImageSession()
    await store.prepare(model, session=session)
    assert session.calls == [str(build.character.drawcard.source_url)]
    assert store.cache.get(str(unrelated.source_url)) is None


def test_top_teams_selects_one_best_ranked_team_per_mode_in_display_order(analytics_build):
    selected = top_teams(analytics_build)
    assert [mode for mode, _ in selected] == ["MoC", "PF", "AS", "Anomaly"]
    assert all(team.rank == 2 for _, team in selected)
    assert all(team.characters[0] == f"{mode} Damage" for mode, team in selected)


@pytest.mark.parametrize("rank", [None, 2])
def test_top_teams_keeps_source_order_for_ties_and_omits_missing_modes(analytics_build, rank):
    mode = analytics_build.teams[0]
    first, second = [variant.model_copy(update={"rank": rank}) for variant in mode.variants[:2]]
    missing = mode.model_copy(update={"mode": "moc", "variants": []})
    model = analytics_build.model_copy(update={"teams": [mode.model_copy(update={"variants": [first, second]}), missing]})
    assert top_teams(model) == [("Anomaly", first)]


async def test_fallback_teams_fetch_only_selected_portraits_in_memory(tmp_path, analytics_build):
    store, session = AssetStore(tmp_path, cache=ImageCache()), ImageSession()
    await store.prepare(analytics_build, session=session)
    selected = {str(icon.source_url) for _, team in top_teams(analytics_build) for icon in team.character_assets}
    assert len(selected) == 16
    assert selected <= set(session.calls)
    assert not any("/unused.webp" in url or "/unranked.webp" in url for url in session.calls)
    assert list(tmp_path.iterdir()) == []


def test_memory_cache_enforces_lru_and_byte_limits():
    cache = ImageCache(max_items=2, max_bytes=32)
    for name in ("first", "second"):
        cache.put(name, Image.new("RGBA", (2, 2), "red"))
    cache.get("first")
    cache.put("third", Image.new("RGBA", (2, 2), "blue"))
    assert cache.get("second") is None
    assert cache.get("first") is not None
    with pytest.raises(ValueError, match="memory-cache limit"):
        cache.put("oversized", Image.new("RGBA", (3, 3)))


def test_snapshots_restore_models_and_reject_traversal(tmp_path, build):
    path = tmp_path / "data" / "builds" / "acheron.json"
    save_model(path, build)
    restored = ReferenceData(tmp_path).build("acheron")
    assert type(restored) is type(build)
    assert restored.character == build.character
    assert load_model(path, type(build)) == build
    with pytest.raises(ValueError, match="Invalid character slug"):
        ReferenceData(tmp_path).build("../acheron")


async def test_analytics_fetches_only_visible_usage_art_into_memory(tmp_path, usage_build):
    store, session = AssetStore(tmp_path, cache=ImageCache()), ImageSession()
    await store.prepare(usage_build, session=session, card="analytics")
    expected = {str(reference.source_url) for reference in render_assets(usage_build, card="analytics")}
    assert set(session.calls) == expected
    assert not any("cone-6.webp" in url or "cone-7.webp" in url for url in session.calls)
    assert not any("relic-5.webp" in url or "planar-5.webp" in url for url in session.calls)
    assert str(usage_build.light_cones[0].asset.source_url) not in session.calls
    assert list(tmp_path.iterdir()) == []


def test_unavailable_analytics_fetches_no_stale_usage_assets(usage_build):
    model = usage_build.model_copy(update={"analytics": usage_build.analytics.model_copy(update={"available": False})})
    references = render_assets(model, card="analytics")
    assert references == [model.character.drawcard]


async def test_missing_artwork_is_cached_in_memory_and_explicit_refresh_retries(tmp_path, usage_build):
    class MissingResponse(ImageResponse):
        status = 404

        def raise_for_status(self):
            raise aiohttp.ClientError("404 Not Found")

    class MissingSession(ImageSession):
        missing = True

        def get(self, url, **kwargs):
            self.calls.append(url)
            return MissingResponse(self.content) if self.missing else ImageResponse(self.content)

    model = usage_build.model_copy(update={"analytics": usage_build.analytics.model_copy(update={"available": False})})
    store, session = AssetStore(tmp_path, cache=ImageCache()), MissingSession()
    await store.prepare(model, session=session, card="analytics")
    await store.prepare(model, session=session, card="analytics")
    assert len(session.calls) == 1
    session.missing = False
    await store.prepare(model, session=session, card="analytics", refresh=True)
    await store.prepare(model, session=session, card="analytics")
    assert len(session.calls) == 2
    assert store.image(model.character.drawcard) is not None
    assert not store.missing and list(tmp_path.iterdir()) == []

