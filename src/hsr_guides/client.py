"""Async client for the published HSR Guide archive."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal, overload
from urllib.parse import urlparse

from .assets import AssetCache
from .model.builds import BuildCardImage, BuildCharacter, BuildMetadata, CardKind
from .model.tierlists import GameMode, TierListIndex, TierListMetadata
from .models import CardURL, CharacterGuide, TierListGuide

MODES: dict[str, str] = {"MOC": "moc", "PF": "pf", "AS": "as"}
PUBLISHED_BASE = "https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/"


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().casefold()).strip("-")


class Client:
    """Fetch rendered HSR guide cards and tier lists from the published repository.

    Use as an async context manager (``async with Client() as hsr:``) or keep one
    instance alive for long-running processes.
    """

    def __init__(
        self,
        *,
        cache_dir: str | Path | None = None,
        base_url: str = "https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/",
        timeout: float = 30.0,
        ttl: float = 24 * 60 * 60,
        preload: bool = True,
        assets: AssetCache | None = None,
    ) -> None:
        """Create a client for reading the published HSR Guide archive.

        Args:
            cache_dir: Directory used to cache downloaded metadata, aliases, and
                images. The default is ``~/.cache/hsr-guides``.
            base_url: Base URL for published archive files.
            timeout: Maximum number of seconds for each HTTP request.
            ttl: Maximum cache age in seconds before new metadata is fetched.
            preload: When true, load the character build index on context entry.
            assets: Optional custom asset cache. When supplied, the cache settings
                are used instead of creating a cache from the individual arguments.
        """
        self.assets = assets or AssetCache(cache_dir, base_url=base_url, timeout=timeout, ttl=ttl)
        self._builds: BuildMetadata | None = None
        self._tierlists: TierListIndex | None = None
        self._preload = preload

    async def __aenter__(self) -> Client:
        """Enter an async context and optionally preload the build index.

        Returns:
            This client instance, ready for metadata and image operations.
        """
        if self._preload:
            await self._ensure_builds()
        return self

    async def __aexit__(self, *exc: object) -> None:
        """Exit an async context without suppressing an exception.

        Args:
            *exc: Optional exception type, exception instance, and traceback
                supplied by the async context manager protocol.
        """
        return None

    async def aclose(self) -> None:
        """Release client resources.

        This is currently a no-op and is provided for symmetry with clients that
        manage long-lived network resources.
        """

    async def _builds_metadata(self, *, force_new: bool = False) -> BuildMetadata:
        if force_new or self._builds is None:
            payload = self.assets.get_json("outputs/builds/metadata.json", force_new=force_new)
            self._builds = BuildMetadata.model_validate(payload)
        return self._builds

    async def _tierlists_index(self, *, force_new: bool = False) -> TierListIndex:
        if force_new or self._tierlists is None:
            payload = self.assets.get_json("outputs/tierlist/metadata.json", force_new=force_new)
            self._tierlists = TierListIndex.model_validate(payload)
        return self._tierlists

    async def _ensure_builds(self) -> BuildMetadata:
        return await self._builds_metadata()

    async def fetch_builds(self, *, force_new: bool = False) -> BuildMetadata:
        """Fetch the discovery index for all published character builds.

        Args:
            force_new: If true, bypass the cached build index and fetch a fresh
                copy. A cached copy is used when the refresh request fails.

        Returns:
            A validated :class:`BuildMetadata` containing every available character
            and its card image metadata.

        Raises:
            ValueError: If the published build index cannot be validated.
        """
        return await self._builds_metadata(force_new=force_new)

    async def fetch_tier_lists(self, *, force_new: bool = False) -> TierListIndex:
        """Fetch the discovery index for published tier lists.

        Args:
            force_new: If true, bypass the cached tier-list index and fetch a fresh
                copy. A cached copy is used when the refresh request fails.

        Returns:
            A validated :class:`TierListIndex` containing MOC, PF, AS, and other
            available mode entries.

        Raises:
            ValueError: If the published tier-list index cannot be validated.
        """
        return await self._tierlists_index(force_new=force_new)

    async def _resolve(self, identifier: str | int) -> BuildCharacter:
        metadata = await self._builds_metadata()
        text = str(identifier).strip()
        if text.isdigit():
            for character in metadata.characters:
                if character.official_id == int(text):
                    return character
        direct = text.casefold()
        slug = _slugify(text)
        aliased = self.assets.read_aliases().get(direct)
        for character in metadata.characters:
            if direct in {character.slug.casefold(), character.name.casefold(), character.identifier.casefold()}:
                return character
            if slug and slug in {character.slug.casefold(), _slugify(character.name)}:
                return character
        if aliased is not None:
            for character in metadata.characters:
                if character.official_id == aliased:
                    return character
        if slug:
            for character in metadata.characters:
                if _slugify(character.slug).startswith(slug):
                    return character
        raise LookupError(f"Unknown character: {identifier!r}")

    @overload
    async def fetch_guide(
        self, identifier: str | int, *, force_new: bool = False, url_only: Literal[False] = False,
    ) -> CharacterGuide: ...

    @overload
    async def fetch_guide(
        self, identifier: str | int, *, force_new: bool = False, url_only: Literal[True],
    ) -> dict[CardKind, CardURL]: ...

    async def fetch_guide(
        self, identifier: str | int, *, force_new: bool = False, url_only: bool = False,
    ) -> CharacterGuide | dict[CardKind, CardURL]:
        """Fetch the published build cards for one character.

        Use this method when you need a character's metadata, card metadata, or
        raw image URLs. ``identifier`` may be a character slug such as
        ``"acheron"``, a display name, a bundled alias such as ``"mei"``, or an
        official numeric character ID.

        Args:
            identifier: Character slug, display name, alias, or official ID.
            force_new: If true, refresh the build discovery index before resolving
                the character.
            url_only: If true, return only a mapping of card kinds to
                :class:`CardURL` objects. If false, return full character and card
                metadata.

        Returns:
            A :class:`CharacterGuide` with character metadata and card records, or
            a ``dict[CardKind, CardURL]`` when ``url_only=True``.

        Raises:
            LookupError: If the identifier does not match a published character.
            ValueError: If the published metadata cannot be validated.
        """
        if force_new:
            await self._builds_metadata(force_new=True)
        record = await self._resolve(identifier)
        metadata = await self._builds_metadata()
        entry = next((item for item in metadata.characters if item.slug == record.slug), record)
        cards: dict[CardKind, BuildCardImage] = dict(entry.images)
        urls = {kind: self._card_url(entry, kind, image) for kind, image in cards.items()}
        if url_only:
            return urls
        return CharacterGuide(character=entry, cards=cards, urls=urls)

    async def fetch_tier_list(
        self, game_mode: GameMode, *, force_new: bool = False, url_only: bool = False,
    ) -> TierListGuide | CardURL:
        """Fetch a tier-list image and its placement metadata.

        Use this method for the Memory of Chaos (MOC), Pure Fiction (PF), or
        Apocalyptic Shadow (AS) archive. Mode names are case-insensitive.

        Args:
            game_mode: Game mode identifier, such as ``"MOC"``, ``"PF"``,
                ``"AS"``, or the corresponding :class:`GameMode` value.
            force_new: If true, refresh the tier-list discovery index before
                fetching the selected mode.
            url_only: If true, return only the tier-list :class:`CardURL`. If
                false, return the full tier-list entry and validated metadata.

        Returns:
            A :class:`TierListGuide` with mode metadata and placement data, or a
            :class:`CardURL` when ``url_only=True``.

        Raises:
            ValueError: If ``game_mode`` is not MOC, PF, or AS.
            LookupError: If the selected mode has no published tier list.
            ValueError: If the published tier-list metadata cannot be validated.
        """
        mode = str(game_mode).upper()
        if mode not in MODES:
            raise ValueError(f"game_mode must be one of {', '.join(MODES)}")
        if force_new:
            await self._tierlists_index(force_new=True)
        index = await self._tierlists_index()
        entry = next((item for item in index.tierlists if item.mode == mode), None)
        if entry is None:
            raise LookupError(f"No tier list is published for {mode}")
        metadata_payload = self.assets.get_json(entry.metadata_path, force_new=force_new)
        metadata = TierListMetadata.model_validate(metadata_payload)
        card = CardURL(
            character=mode, kind="guide", path=entry.image.path, url=entry.image.raw_git_url,
            width=entry.image.width, height=entry.image.height, sha256=entry.image.sha256,
            rendered_at=entry.image.rendered_at,
        )
        if url_only:
            return card
        return TierListGuide(mode=mode, entry=entry, metadata=metadata, image=entry.image)

    @staticmethod
    def _card_url(character: BuildCharacter, kind: CardKind, image: BuildCardImage) -> CardURL:
        return CardURL(
            character=character.slug,
            kind=kind,
            path=image.path,
            url=image.raw_git_url,
            width=image.width,
            height=image.height,
            sha256=image.sha256,
            rendered_at=image.rendered_at,
        )

    async def download_image(self, card: CardURL | str) -> bytes:
        """Download a published card image and cache it locally.

        Args:
            card: A :class:`CardURL` object or a raw published image URL.

        Returns:
            The complete image file as bytes. PNG files use bytes beginning with
            the PNG signature.

        Raises:
            ValueError: If the card URL is missing or points outside the archive.
        """
        url = card.url if isinstance(card, CardURL) else card
        if not url:
            raise ValueError("This card has no published URL")
        relative = self._archive_path(url)
        if relative is None:
            raise ValueError(f"Image URL is outside the archive: {url}")
        return self.assets.get_bytes(relative)

    def _archive_path(self, url: str) -> str | None:
        base = self.assets.base_url
        if url.startswith(base):
            return url.removeprefix(base).split("?", 1)[0]
        published = urlparse(PUBLISHED_BASE)
        parsed = urlparse(url)
        if parsed.scheme != published.scheme or parsed.netloc != published.netloc:
            return None
        if not parsed.path.startswith(published.path):
            return None
        return parsed.path.removeprefix(published.path).lstrip("/")

    async def fetch_metadata(self, kind: Literal["builds", "tierlists"]) -> BuildMetadata | TierListIndex:
        """Fetch a discovery index without fetching individual card metadata.

        Args:
            kind: Index to fetch. Use ``"builds"`` for character build metadata
                or ``"tierlists"`` for tier-list metadata.

        Returns:
            A :class:`BuildMetadata` for builds, or a :class:`TierListIndex` for
            tier lists.

        Raises:
            ValueError: If ``kind`` is neither ``"builds"`` nor ``"tierlists"``.
        """
        if kind == "builds":
            return await self.fetch_builds()
        if kind == "tierlists":
            return await self.fetch_tier_lists()
        raise ValueError("kind must be 'builds' or 'tierlists'")

    def update_assets(self, *, force_new: bool = True) -> AssetCache:
        """Refresh published metadata and alias files for offline use.

        Args:
            force_new: If true, request fresh files even if cached copies exist.

        Returns:
            The client's :class:`AssetCache`, containing the cache paths and
            refreshed files.

        This method also clears the in-memory build and tier-list indexes so the
        next fetch validates and returns the newly downloaded metadata.
        """
        self.assets.update(force_new=force_new)
        self._builds = None
        self._tierlists = None
        return self.assets


__all__ = ["Client"]
