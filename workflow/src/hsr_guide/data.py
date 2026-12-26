"""Typed source snapshots, bundled shared icons, and runtime-only image caching."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
import threading
import weakref
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterator, Mapping
from io import BytesIO
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import urlsplit

import aiohttp
from PIL import Image
from prydwen.games.star_rail.models.builds import CharacterBuild, TeamMode, TeamVariant
from prydwen.games.star_rail.models.common import AssetRef
from prydwen.games.star_rail.models.sections import EquipmentUsage, MaterialRequirement
from prydwen.games.star_rail.models.tiers import ModeTierList, TierLists
from pydantic import BaseModel

PACKAGE_ASSETS = Path(__file__).resolve().parent / "assets"
ANALYTICS_LIMITS = {"light_cones": 6, "relic_sets": 5, "planar_sets": 5}
MAX_IMAGE_BYTES = 16_000_000
IMAGE_HOSTS = {"cdn.prydwen.gg", "static.nanoka.cc"}
LOGGER = logging.getLogger(__name__)
ModelType = TypeVar("ModelType", bound=BaseModel)
STAT_ICONS = {
    "hp": "IconMaxHP.webp", "atk": "IconAttack.webp", "def": "IconDefence.webp",
    "spd": "IconSpeed.webp", "crit-rate": "IconCriticalChance.webp",
    "crit-dmg": "IconCriticalDamage.webp", "break-effect": "IconBreakUp.webp",
    "effect-hit-rate": "IconStatusProbability.webp", "effect-res": "IconStatusResistance.webp",
    "energy-regeneration-rate": "IconEnergyRecovery.webp",
    "outgoing-healing-boost": "IconHealRatio.webp",
    "lightning-dmg-boost": "IconThunderAddedRatio.webp", "fire-dmg-boost": "IconFireAddedRatio.webp",
    "ice-dmg-boost": "IconIceAddedRatio.webp", "wind-dmg-boost": "IconWindAddedRatio.webp",
    "physical-dmg-boost": "IconPhysicalAddedRatio.webp", "quantum-dmg-boost": "IconQuantumAddedRatio.webp",
    "imaginary-dmg-boost": "IconImaginaryAddedRatio.webp",
}
SOURCE_STATS = {
    "stat_hp.webp": "hp", "stat_atk.webp": "atk", "stat_def.webp": "def",
    "stat_speed.webp": "spd", "stat_critrate.webp": "crit-rate", "stat_critdmg.webp": "crit-dmg",
    "stat_energy.webp": "energy-regeneration-rate", "stat_lightningdmg.webp": "lightning-dmg-boost",
    "stat_icedmg.webp": "ice-dmg-boost",
}
SLOT_ICONS = {
    "relic_body.webp": "body.png", "relic_feet.webp": "feet.png",
    "relic_sphere.webp": "sphere.png", "relic_rope.webp": "rope.png",
}


def normalize_mode(mode: str) -> str:
    if not isinstance(mode, str) or mode.upper() not in {"MOC", "PF", "AS"}:
        raise ValueError("mode must be MOC, PF, or AS")
    return mode.upper()


def safe_slug(identifier: str) -> str:
    import re

    if not isinstance(identifier, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", identifier):
        raise ValueError(f"Invalid character slug: {identifier!r}")
    return identifier


def atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = handle.name
            handle.write(content)
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def save_model(path: Path, model: BaseModel) -> None:
    atomic_bytes(path, model.model_dump_json(indent=2, round_trip=True).encode("utf-8"))


def load_model[ModelType: BaseModel](path: Path, model: type[ModelType]) -> ModelType:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return model.model_validate(payload["data"] if "cache_schema_version" in payload else payload)


def iter_assets(value: Any) -> Iterator[AssetRef]:
    if isinstance(value, AssetRef):
        yield value
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from iter_assets(getattr(value, name))
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from iter_assets(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from iter_assets(item)


def combined_materials(build: CharacterBuild) -> list[MaterialRequirement]:
    """Combine source groups into item totals without changing the source models."""
    materials: dict[str, MaterialRequirement] = {}
    for group in build.profile.materials:
        for material in group.materials:
            key = material.name.strip().casefold()
            previous = materials.get(key)
            if previous is None:
                materials[key] = material.model_copy()
                continue
            quantity = (
                previous.quantity + material.quantity
                if previous.quantity is not None and material.quantity is not None else None
            )
            materials[key] = previous.model_copy(update={
                "quantity": quantity,
                "quantity_text": (
                    f"{quantity:,}" if quantity is not None
                    else f"{previous.quantity_text} + {material.quantity_text}"
                ),
                "icon": previous.icon or material.icon,
                "obtained_from": previous.obtained_from or material.obtained_from,
            })
    return list(materials.values())


def top_teams(build: CharacterBuild) -> list[tuple[str, TeamVariant]]:
    """Choose the best-ranked team per mode only when editorial teams are absent."""
    if build.editorial_teams:
        return []
    selected = []
    for key, label in (("moc", "MoC"), ("pf", "PF"), ("as", "AS"), ("anomaly", "Anomaly")):
        variants = [
            variant for mode in build.teams if mode.mode.casefold() == key
            for variant in mode.variants if variant.characters
        ]
        if variants:
            team = min(variants, key=lambda item: item.rank if item.rank is not None and item.rank > 0 else float("inf"))
            selected.append((label, team))
    return selected


def canonical_team_mode(mode: str) -> str:
    return "aa" if mode.casefold() in {"aa", "anomaly"} else mode.casefold()


def team_modes(build: CharacterBuild) -> list[TeamMode]:
    order = {"moc": 0, "pf": 1, "as": 2, "aa": 3}
    return sorted(
        (mode for mode in build.teams if any(team.characters for team in mode.variants)),
        key=lambda mode: order.get(canonical_team_mode(mode.mode), 4),
    )


def ranked_teams(mode: TeamMode, limit: int = 8) -> list[TeamVariant]:
    return sorted(
        (team for team in mode.variants if team.characters),
        key=lambda team: team.rank if team.rank is not None and team.rank > 0 else float("inf"),
    )[:limit]


def analytics_icon(entry: EquipmentUsage) -> AssetRef | None:
    return next((part.item.icon for part in entry.items if part.item is not None and part.item.icon is not None), None)


def render_assets(data: CharacterBuild | ModeTierList, *, card: str = "guide") -> list[AssetRef]:
    if isinstance(data, CharacterBuild) and card == "analytics":
        analytics = data.analytics
        values = (data.character.drawcard, data.character.icon)
        if analytics.available:
            values += (
                [analytics_icon(entry) for key, limit in ANALYTICS_LIMITS.items()
                 for entry in getattr(analytics, key)[:limit]],
                [(slot.icon, [stat.icon for stat in slot.stats[:3]]) for slot in analytics.main_stats if slot.stats],
                [entry.icon for entry in analytics.eidolons],
            )
    elif isinstance(data, CharacterBuild) and card == "teams":
        modes = team_modes(data)
        keys = {canonical_team_mode(mode.mode) for mode in modes}
        values = (
            data.character.drawcard, data.character.icon,
            [team.character_assets[:4] for mode in modes for team in ranked_teams(mode)],
            [mode.partners[:8] for mode in data.analytics.modes
             if canonical_team_mode(mode.mode) in keys and mode.partners],
            [synergy.character_assets[:1] for synergy in data.synergies if synergy.characters],
        )
    elif isinstance(data, CharacterBuild):
        values = (
            data.character.drawcard, data.light_cones[:4], data.relic_sets, data.editorial_teams[:3],
            data.synergies[:9], data.main_stats, data.stat_targets, data.trace_priority,
            data.trace_bonuses, data.profile.materials,
            [team.character_assets[:4] for _, team in top_teams(data)],
        )
    else:
        values = tuple(
            character.icon
            for tier in data.tiers for role in tier.roles for character in role.characters
        )
    return list({str(asset.source_url or asset.ref): asset for asset in iter_assets(values)}.values())


class ImageCache:
    """Bounded process memory with per-event-loop request deduplication."""

    def __init__(self, max_items: int = 256, max_bytes: int = 256_000_000) -> None:
        if max_items < 1 or max_bytes < 1:
            raise ValueError("Image cache limits must be positive")
        self.max_items = max_items
        self.max_bytes = max_bytes
        self._images: OrderedDict[str, Image.Image] = OrderedDict()
        self._bytes = 0
        self._lock = threading.RLock()
        self._inflight: weakref.WeakKeyDictionary[
            asyncio.AbstractEventLoop, dict[str, asyncio.Task[Image.Image | None]]
        ] = weakref.WeakKeyDictionary()

    def __len__(self) -> int:
        with self._lock:
            return len(self._images)

    def get(self, key: str) -> Image.Image | None:
        with self._lock:
            image = self._images.get(key)
            if image is None:
                return None
            self._images.move_to_end(key)
            return image.copy()

    def put(self, key: str, image: Image.Image) -> None:
        decoded = image.convert("RGBA")
        size = decoded.width * decoded.height * 4
        if size > self.max_bytes:
            raise ValueError("Decoded artwork exceeds the memory-cache limit")
        with self._lock:
            previous = self._images.pop(key, None)
            if previous:
                self._bytes -= previous.width * previous.height * 4
            self._images[key] = decoded
            self._bytes += size
            while len(self._images) > self.max_items or self._bytes > self.max_bytes:
                _, removed = self._images.popitem(last=False)
                self._bytes -= removed.width * removed.height * 4

    async def fetch(
        self, key: str, loader: Callable[[], Awaitable[Image.Image | None]], *, refresh: bool = False,
    ) -> Image.Image | None:
        cached = self.get(key)
        if cached is not None and not refresh:
            return cached
        requests = self._inflight.setdefault(asyncio.get_running_loop(), {})
        pending = requests.get(key)
        if pending is None:
            async def load() -> Image.Image | None:
                image = await loader()
                if image is not None:
                    self.put(key, image)
                return image

            pending = asyncio.create_task(load())
            requests[key] = pending
            pending.add_done_callback(lambda finished: requests.pop(key, None))
        result = await asyncio.shield(pending)
        return result.copy() if result is not None else None


SHARED_IMAGES = ImageCache()


class ReferenceData:
    """Restore typed source data; dynamic artwork still needs runtime preparation."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.assets = AssetStore(self.root)

    def build(self, identifier: str) -> CharacterBuild:
        slug = safe_slug(identifier)
        snapshot = self.root / "data" / "builds" / f"{slug}.json"
        cached = self.root / ".prywen_cache" / "star-rail" / "character_builds" / f"{slug}.json"
        return load_model(snapshot if snapshot.is_file() else cached, CharacterBuild)

    def tierlist(self, mode: str) -> ModeTierList:
        key = normalize_mode(mode).lower()
        snapshot = self.root / "data" / "tierlists" / f"{key}.json"
        if snapshot.is_file():
            return load_model(snapshot, ModeTierList)
        data = load_model(self.root / ".prywen_cache" / "star-rail" / "tier_list.json", TierLists)
        selected = getattr(data, "as_" if key == "as" else key)
        if selected is None:
            raise ValueError(f"No cached {mode} tier list")
        return ModeTierList(
            **selected.model_dump(round_trip=True), source=data.source, diagnostics=data.diagnostics,
            nanoka=data.nanoka,
        )


class AssetStore:
    """Bundle shared icons; download character-specific art into memory only."""

    def __init__(
        self, root: str | Path | None = None, *, cache: ImageCache | None = None,
        static_root: str | Path | None = None,
    ) -> None:
        self.root = Path(root or Path.cwd()).expanduser().resolve()
        self.static_root = Path(static_root) if static_root else PACKAGE_ASSETS
        self.cache = cache if cache is not None else SHARED_IMAGES
        self.missing: set[str] = set()
        self._unavailable_urls: set[str] = set()

    @staticmethod
    def key(asset: AssetRef) -> str:
        return str(asset.source_url or asset.ref)

    def _static_path(self, asset: AssetRef) -> Path | None:
        relative = asset.relative_path.replace("\\", "/")
        if asset.local_name in SOURCE_STATS:
            return self.static_root / "stats" / STAT_ICONS[SOURCE_STATS[asset.local_name]]
        if asset.local_name in SLOT_ICONS:
            return self.static_root / "icons" / SLOT_ICONS[asset.local_name]
        if asset.provider == "nanoka":
            if "/element/" in "/" + relative:
                names = {"thunder": "lightning"}
                stem = names.get(Path(asset.local_name).stem, Path(asset.local_name).stem)
                return self.static_root / "elements" / f"{stem}.png"
            if "/pathicon/" in "/" + relative and Path(asset.local_name).name == asset.local_name:
                return self.static_root / "paths" / asset.local_name
            if asset.local_name in STAT_ICONS.values():
                return self.static_root / "stats" / asset.local_name
        return None

    def _open(self, path: Path | None, label: str) -> Image.Image | None:
        if path is None or not path.is_file():
            return None
        key = "static:" + str(path.resolve())
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        try:
            with Image.open(path) as source:
                decoded = source.convert("RGBA")
            self.cache.put(key, decoded)
            return decoded
        except (OSError, ValueError):
            self.missing.add(label)
            return None

    def image(self, asset: AssetRef | None, *, required: bool = False) -> Image.Image | None:
        if asset is None and not required:
            return None
        image = None
        if asset is not None:
            image = self.cache.get(self.key(asset))
            if image is None:
                image = self._open(self._static_path(asset), asset.ref)
        if image is None:
            label = asset.ref if asset else "missing asset reference"
            self.missing.add(label)
            if required:
                raise FileNotFoundError(f"Required artwork is unavailable in memory: {label}; await assets.prepare(build)")
        return image

    def icon(self, name: str) -> Image.Image | None:
        stem = Path(name).stem
        if stem in STAT_ICONS:
            candidate = self.static_root / "stats" / STAT_ICONS[stem]
        elif name in SLOT_ICONS:
            candidate = self.static_root / "icons" / SLOT_ICONS[name]
        else:
            candidate = self.static_root / "icons" / name
        return self._open(candidate, name)

    async def prepare(
        self, data: CharacterBuild | ModeTierList, *, session: aiohttp.ClientSession | None = None,
        refresh: bool = False, concurrency: int = 8, card: str = "guide",
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be positive")
        needed = []
        for asset in render_assets(data, card=card):
            if self._open(self._static_path(asset), asset.ref) is not None:
                continue
            if not refresh and self.cache.get(self.key(asset)) is not None:
                continue
            if not refresh and str(asset.source_url) in self._unavailable_urls:
                continue
            if asset.source_url:
                needed.append(asset)
            else:
                self.missing.add(asset.ref)
        if not needed:
            return
        if session is None:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as owned:
                await self._download_many(needed, owned, concurrency, refresh)
        else:
            await self._download_many(needed, session, concurrency, refresh)

    async def _download_many(
        self, assets: list[AssetRef], session: aiohttp.ClientSession, concurrency: int, refresh: bool,
    ) -> None:
        semaphore = asyncio.Semaphore(concurrency)

        async def download(asset: AssetRef) -> None:
            url = str(asset.source_url)

            async def load() -> Image.Image | None:
                parsed = urlsplit(url)
                if parsed.scheme != "https" or parsed.hostname not in IMAGE_HOSTS:
                    return None
                try:
                    async with semaphore, session.get(
                        url, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=60),
                    ) as response:
                        if response.status in {404, 410}:
                            self._unavailable_urls.add(url)
                        response.raise_for_status()
                        if response.status != 200:
                            raise ValueError(f"Unexpected image status: {response.status}")
                        content = bytearray()
                        async for chunk in response.content.iter_chunked(65_536):
                            content.extend(chunk)
                            if len(content) > MAX_IMAGE_BYTES:
                                raise ValueError("Artwork exceeds image size limit")
                    with Image.open(BytesIO(content)) as source:
                        return source.convert("RGBA")
                except (aiohttp.ClientError, TimeoutError, OSError, ValueError) as exc:
                    LOGGER.warning("Cannot load artwork %s: %s", url, exc)
                    return None

            image = await self.cache.fetch(url, load, refresh=refresh)
            if image is None:
                self.missing.add(asset.ref)
            else:
                self.missing.discard(asset.ref)
                self._unavailable_urls.discard(url)

        await asyncio.gather(*(download(asset) for asset in assets))

