"""Runtime requests share memory and never create downloaded asset files."""

import asyncio
from io import BytesIO

import pytest
from PIL import Image

from hsr_guide import AssetStore, ImageCache, ReferenceData
from hsr_guide.data import load_model, render_assets, save_model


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

