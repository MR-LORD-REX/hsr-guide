"""Endfield-style asynchronous guide, tier-list, and publication pipeline."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import shutil
import threading
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import quote

import aiohttp
from PIL import Image
from prydwen import Prydwen
from prydwen.games.star_rail.models.builds import CharacterBuild
from prydwen.games.star_rail.models.catalogs import Character
from prydwen.games.star_rail.models.common import Identifier
from prydwen.games.star_rail.models.tiers import ModeTierList

from .data import (
    AssetStore,
    ReferenceData,
    atomic_bytes,
    load_model,
    normalize_mode,
    safe_slug,
    save_model,
)
from .model import (
    CARD_KINDS,
    BuildCardImage,
    BuildCharacter,
    BuildMetadata,
    CardKind,
    TierListEntry,
    TierListImage,
    TierListIndex,
    TierListMetadata,
    TierListPlacement,
)
from .render import AnalyticsCardRenderer, BuildCardRenderer, TeamsCardRenderer, TierListCardRenderer

_METADATA_LOCKS: dict[Path, Any] = {}
_LOCKS_GUARD = threading.Lock()
_LOGGER = logging.getLogger(__name__)


class BuildRenderError(RuntimeError):
    """Failures collected after successful cards have been published."""

    def __init__(self, errors: list[tuple[str, str]], rendered_paths: list[Path] | None = None) -> None:
        self.errors = errors
        self.rendered_paths = rendered_paths or []
        details = "\n".join(f"- {name}: {error}" for name, error in errors)
        super().__init__(f"{len(errors)} build card(s) failed:\n{details}")


class BuildDataUnavailable(ValueError):
    """An indexed character has no usable source data for the requested card."""


def _validate_build_data(build: CharacterBuild, card: CardKind = "guide") -> None:
    missing = []
    if card == "guide":
        if not build.light_cones:
            missing.append("light cones")
        if not any(group.recommendations for group in build.relic_sets):
            missing.append("relic sets")
    if build.character.drawcard is None:
        missing.append("splash-art reference")
    if missing:
        raise BuildDataUnavailable(f"{build.character.name} has no published {', '.join(missing)}")
    safe_slug(build.character.slug)


class HSR_Guide:
    """Fetch modeled data, prepare runtime artwork, render, and publish metadata."""

    def __init__(
        self,
        root: str | Path | None = None,
        *,
        repository: str | None = None,
        branch: str = "main",
        concurrency: int = 4,
        request_interval: float = 0.5,
        assets: AssetStore | None = None,
    ) -> None:
        if isinstance(concurrency, bool) or not isinstance(concurrency, int) or concurrency < 1:
            raise ValueError("concurrency must be positive")
        if request_interval < 0:
            raise ValueError("request_interval must be nonnegative")
        self.root = Path(root or Path.cwd()).expanduser().resolve()
        self.output = self.root / "outputs" / "builds"
        self.repository = repository or os.getenv("GITHUB_REPOSITORY")
        if self.repository and not re.fullmatch(r"[\w.-]+/[\w.-]+", self.repository):
            raise ValueError("repository must have the form owner/repository")
        if not isinstance(branch, str) or not branch.strip():
            raise ValueError("branch must be nonempty")
        self.branch = branch
        self.concurrency = concurrency
        self.request_interval = request_interval
        self.assets = assets if assets is not None else AssetStore(self.root)
        with _LOCKS_GUARD:
            self._metadata_lock = _METADATA_LOCKS.setdefault(self.root, threading.RLock())

    def _source(self):
        return Prydwen.StarRail(
            cache_dir=self.root / ".prywen_cache", timeout=60, request_interval=self.request_interval,
        )

    async def list_characters(self, *, refresh: bool = False) -> list[Identifier]:
        async with self._source() as client:
            return await client.list_characters(force_new=refresh)

    @staticmethod
    def _validate_card(card: str, height: int) -> None:
        if card not in CARD_KINDS:
            raise ValueError(f"card must be one of {', '.join(CARD_KINDS)}")
        if isinstance(height, bool) or not isinstance(height, int) or height < 1080:
            raise ValueError("height must be an integer of at least 1080 pixels")

    async def render_build_card(
        self,
        character: str | int | Identifier | CharacterBuild,
        *,
        card: CardKind = "guide",
        height: int | None = None,
        refresh: bool = False,
        cached_data: bool = False,
    ) -> Path:
        height = height if height is not None else (1200 if card == "guide" else 1080)
        self._validate_card(card, height)
        if refresh and cached_data:
            raise ValueError("refresh and cached_data cannot be combined")
        if isinstance(character, CharacterBuild):
            build = character
        elif cached_data:
            identifier = getattr(character, "identifier", character)
            build = ReferenceData(self.root).build(identifier)
        else:
            async with self._source() as client:
                identifier = getattr(character, "official_id", None) or getattr(character, "identifier", character)
                build = await client.character_build(identifier, detailed=False, force_new=refresh)
        _validate_build_data(build, card)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as session:
            await self._cache_build_assets(session, [build], refresh=refresh, card=card)
        path = await asyncio.to_thread(self._render_image, build, height, card)
        await asyncio.to_thread(self._publish_metadata, [(build, path)])
        await asyncio.to_thread(save_model, self.root / "data" / "builds" / f"{build.character.slug}.json", build)
        return path

    async def analytics(
        self, character: str | int | Identifier | CharacterBuild, *, height: int = 1080,
        refresh: bool = False, cached_data: bool = False,
    ) -> Path:
        """Render the supplied analytics UI from combined observed usage data."""
        return await self.render_build_card(
            character, card="analytics", height=height, refresh=refresh, cached_data=cached_data,
        )

    async def teams(
        self, character: str | int | Identifier | CharacterBuild, *, height: int = 1080,
        refresh: bool = False, cached_data: bool = False,
    ) -> Path:
        """Render the supplied teams UI from ranked endgame teams and synergies."""
        return await self.render_build_card(
            character, card="teams", height=height, refresh=refresh, cached_data=cached_data,
        )

    async def render_all_builds(
        self, *, height: int = 1200, teams_height: int = 1080, analytics_height: int = 1080,
        refresh: bool = False, cards: tuple[CardKind, ...] = CARD_KINDS,
    ) -> list[Path]:
        cards = tuple(dict.fromkeys(cards))
        if not cards:
            raise ValueError("cards must contain at least one implemented card kind")
        heights = {"guide": height, "analytics": analytics_height, "teams": teams_height}
        for card in cards:
            self._validate_card(card, heights.get(card, height))
        errors: list[tuple[str, str]] = []
        completed = 0
        async with self._source() as source, aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=60),
        ) as session:
            catalog = await source.characters(force_new=refresh)
            characters = catalog.characters
            semaphore = asyncio.Semaphore(self.concurrency)

            async def render_one(entry: Character) -> list[tuple[CharacterBuild, Path]]:
                nonlocal completed
                try:
                    if entry.is_released is False:
                        completed += 1
                        errors.append((entry.name, f"BuildDataUnavailable: {entry.name} is not released"))
                        _LOGGER.info("[%s/%s] Skipped unreleased character %s", completed, len(characters), entry.name)
                        return []
                    async with semaphore:
                        identifier = getattr(entry, "official_id", None) or entry.identifier
                        build = await source.character_build(identifier, detailed=False, force_new=refresh)
                        records = []
                        for card in cards:
                            try:
                                _validate_build_data(build, card)
                                await self._cache_build_assets(session, [build], refresh=refresh, card=card)
                                path = await asyncio.to_thread(
                                    self._render_image, build, heights[card], card,
                                )
                                records.append((build, path))
                            except Exception as exc:
                                errors.append((f"{entry.name} ({card})", f"{type(exc).__name__}: {exc}"))
                                _LOGGER.warning("%s (%s): %s", entry.name, card, exc)
                        await asyncio.to_thread(
                            save_model, self.root / "data" / "builds" / f"{build.character.slug}.json", build,
                        )
                        completed += 1
                        _LOGGER.info("[%s/%s] Rendered %s card(s) for %s", completed, len(characters), len(records), entry.name)
                        return records
                except Exception as exc:
                    completed += 1
                    errors.append((entry.name, f"{type(exc).__name__}: {exc}"))
                    _LOGGER.warning("[%s/%s] %s: %s", completed, len(characters), entry.name, exc)
                    return []

            results = await asyncio.gather(*(render_one(entry) for entry in characters))
        published = [item for records in results for item in records]
        if published:
            await asyncio.to_thread(self._publish_metadata, published)
        if errors:
            raise BuildRenderError(
                sorted(errors, key=lambda item: item[0].casefold()), [path for _, path in published],
            )
        return [path for _, path in published]

    async def tierlist(
        self, mode: str = "MOC", *, refresh: bool = False, cached_data: bool = False,
    ) -> Path:
        mode = normalize_mode(mode)
        if refresh and cached_data:
            raise ValueError("refresh and cached_data cannot be combined")
        if cached_data:
            data = ReferenceData(self.root).tierlist(mode)
        else:
            async with self._source() as source:
                method = {"MOC": source.moc_tierlist, "PF": source.pf_tierlist, "AS": source.as_tierlist}[mode]
                data = await method(force_new=refresh)
        if not data.tiers:
            raise ValueError("The tier list contains no tiers")
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as session:
            await self.assets.prepare(data, session=session, refresh=refresh)
        path = await asyncio.to_thread(self._render_tier_image, data, mode)
        await asyncio.to_thread(self._publish_tier_metadata, data, path, mode)
        await asyncio.to_thread(save_model, self.root / "data" / "tierlists" / f"{mode.lower()}.json", data)
        return path

    async def _cache_build_assets(
        self, session: aiohttp.ClientSession, builds: list[CharacterBuild], *, refresh: bool = False,
        card: CardKind = "guide",
    ) -> None:
        """Prepare shared runtime memory; no downloaded image is persisted."""
        for build in builds:
            await self.assets.prepare(build, session=session, refresh=refresh, card=card)

    @staticmethod
    def _save_image(image: Image.Image, path: Path) -> None:
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        atomic_bytes(path, buffer.getvalue())

    def _render_image(self, build: CharacterBuild, height: int, card: CardKind = "guide") -> Path:
        renderer = {"guide": BuildCardRenderer, "analytics": AnalyticsCardRenderer, "teams": TeamsCardRenderer}[card]
        image = renderer(self.assets).render(build, height=height)
        directory = self.output / safe_slug(build.character.slug)
        for obsolete in ("materials", "detailed"):
            legacy = directory / obsolete
            if legacy.is_symlink():
                legacy.unlink()
            elif legacy.is_dir():
                shutil.rmtree(legacy)
        for kind in CARD_KINDS:
            (directory / kind).mkdir(parents=True, exist_ok=True)
        path = directory / card / f"{card}.png"
        self._save_image(image, path)
        return path

    def _render_tier_image(self, data: ModeTierList, mode: str) -> Path:
        image = TierListCardRenderer(self.assets).render(data)
        path = self.root / "outputs" / "tierlist" / mode.lower() / "tierlist.png"
        self._save_image(image, path)
        return path

    def _file_urls(self, path: Path) -> tuple[str | None, str | None]:
        relative = path.relative_to(self.root).as_posix()
        raw_url = blob_url = None
        if self.repository:
            location = quote(f"{self.branch}/{relative}", safe="/")
            raw_url = f"https://raw.githubusercontent.com/{self.repository}/{location}"
            blob_url = f"https://github.com/{self.repository}/blob/{location}"
        return raw_url, blob_url

    def _image_link(self, path: Path, source_sha256: str) -> BuildCardImage:
        relative = path.relative_to(self.root).as_posix()
        raw_url, blob_url = self._file_urls(path)
        with Image.open(path) as image:
            width, height = image.size
        return BuildCardImage(
            path=relative, raw_git_url=raw_url, blob_url=blob_url,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(), source_sha256=source_sha256,
            rendered_at=datetime.now(UTC), width=width, height=height,
        )

    def _publish_metadata(self, rendered: list[tuple[CharacterBuild, Path]]) -> None:
        with self._metadata_lock:
            path = self.output / "metadata.json"
            metadata = load_model(path, BuildMetadata) if path.is_file() else BuildMetadata(updated_at=datetime.now(UTC))
            characters = {entry.slug: entry for entry in metadata.characters}
            for build, image_path in rendered:
                identity = build.character
                previous = characters.get(identity.slug)
                images = dict(previous.images) if previous else {}
                images[image_path.parent.name] = self._image_link(image_path, build.source.content_sha256)
                record = BuildCharacter(
                    identifier=identity.slug, slug=identity.slug, name=identity.name,
                    official_id=identity.official_id, images=images,
                )
                characters[identity.slug] = record
                save_model(image_path.parent.parent / "metadata.json", record)
            save_model(path, BuildMetadata(
                updated_at=datetime.now(UTC), characters=sorted(characters.values(), key=lambda item: item.slug),
            ))

    def _publish_tier_metadata(self, data: ModeTierList, path: Path, mode: str) -> None:
        placements = [
            TierListPlacement(
                group=group.key, tier=tier.name, role=role.key, identifier=character.slug,
                name=character.name, official_id=character.official_id, eidolon=character.eidolon,
                tags=character.tags, marks=character.marks,
            )
            for group in data.groups for tier in group.tiers for role in tier.roles
            for character in role.characters
        ]
        metadata = TierListMetadata(
            updated_at=datetime.now(UTC), mode=mode, source_url=str(data.source.url),
            source_fetched_at=data.source.fetched_at, source_updated=data.updated,
            source_sha256=data.source.content_sha256, roles=[role.key for role in data.roles],
            tiers=[tier.name for tier in data.tiers], placements=placements,
            image=TierListImage.model_validate(self._image_link(path, data.source.content_sha256).model_dump()),
        )
        with self._metadata_lock:
            save_model(path.with_name("metadata.json"), metadata)
            self.publish_tierlist_index()

    def publish_tierlist_index(self) -> Path:
        """Rebuild tier-list discovery metadata from the available published cards."""
        directory = self.root / "outputs" / "tierlist"
        with self._metadata_lock:
            entries = []
            for mode, name in (("MOC", "Memory of Chaos"), ("PF", "Pure Fiction"), ("AS", "Apocalyptic Shadow")):
                path = directory / mode.lower() / "metadata.json"
                if not path.is_file():
                    continue
                metadata = load_model(path, TierListMetadata)
                image_path = path.with_name("tierlist.png")
                if metadata.mode != mode or metadata.image.path != image_path.relative_to(self.root).as_posix():
                    raise ValueError(f"Tier-list metadata does not match its mode directory: {path}")
                if not image_path.is_file():
                    continue
                raw_url, blob_url = self._file_urls(path)
                entries.append(TierListEntry(
                    mode=metadata.mode, name=name, metadata_path=path.relative_to(self.root).as_posix(),
                    metadata_raw_git_url=raw_url, metadata_blob_url=blob_url, image=metadata.image,
                ))
            index = directory / "metadata.json"
            save_model(index, TierListIndex(updated_at=datetime.now(UTC), tierlists=entries))
            return index

