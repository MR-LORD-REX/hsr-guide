"""Local cache and bundled alias data for the HSR Guides SDK."""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

RAW_BASE = "https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/"
REPOSITORY = "https://github.com/MR-LORD-REX/hsr-guide"
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
BUNDLED_ALIASES = ASSETS_DIR / "aliases.json"
DEFAULT_TTL = 24 * 60 * 60
DEFAULT_TIMEOUT = 30.0


class AssetsUnavailable(RuntimeError):
    """Raised when neither the remote archive nor a local cache can be read."""


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


class AssetCache:
    """Fetch published JSON and aliases, falling back to a local cache."""

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        *,
        base_url: str = RAW_BASE,
        timeout: float = DEFAULT_TIMEOUT,
        ttl: float = DEFAULT_TTL,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if ttl < 0:
            raise ValueError("ttl must be nonnegative")
        self.root = Path(cache_dir or Path.home() / ".cache" / "hsr-guides").expanduser().resolve()
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout = timeout
        self.ttl = ttl

    @property
    def aliases_path(self) -> Path:
        return self.root / "aliases.json"

    @property
    def metadata_path(self) -> Path:
        return self.root / "metadata"

    def url(self, relative: str) -> str:
        return self.base_url + relative.lstrip("/")

    def _fetch(self, url: str) -> bytes:
        request = Request(
            url,
            headers={"Accept": "application/json", "User-Agent": "hsr-guides-sdk"},
        )
        with urlopen(request, timeout=self.timeout) as response:
            return response.read()

    def _stored(self, relative: str) -> Path:
        return self.metadata_path / relative

    def get_json(self, relative: str, *, force_new: bool = False) -> dict[str, Any]:
        """Return a published JSON document, refreshing once per TTL unless forced."""
        relative = relative.lstrip("/")
        path = self._stored(relative)
        if path.is_file() and not force_new and (time.time() - path.stat().st_mtime) < self.ttl:
            return json.loads(path.read_text(encoding="utf-8"))
        try:
            raw = self._fetch(self.url(relative))
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError(f"Expected a JSON object at {relative}")
            _atomic_write(path, raw)
            return payload
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
            if path.is_file():
                return json.loads(path.read_text(encoding="utf-8"))
            raise AssetsUnavailable(f"Cannot load {self.url(relative)}: {exc}") from exc

    def get_bytes(self, relative: str, *, force_new: bool = False) -> bytes:
        """Return raw bytes for a published asset, refreshing once per TTL unless forced."""
        relative = relative.lstrip("/")
        path = self._stored(relative)
        if path.is_file() and not force_new and (time.time() - path.stat().st_mtime) < self.ttl:
            return path.read_bytes()
        try:
            raw = self._fetch(self.url(relative))
            _atomic_write(path, raw)
            return raw
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            if path.is_file():
                return path.read_bytes()
            raise AssetsUnavailable(f"Cannot load {self.url(relative)}: {exc}") from exc

    def read_aliases(self) -> dict[str, Any]:
        if self.aliases_path.is_file():
            return json.loads(self.aliases_path.read_text(encoding="utf-8"))
        return json.loads(BUNDLED_ALIASES.read_text(encoding="utf-8"))

    def refresh_aliases(self) -> Path:
        try:
            raw = self._fetch(self.url("assets/aliases.json"))
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError("aliases.json must contain a JSON object")
            _atomic_write(self.aliases_path, raw)
            return self.aliases_path
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
            raise AssetsUnavailable(f"Cannot update aliases: {exc}") from exc

    def update(self, *, force_new: bool = False) -> AssetCache:
        """Refresh remote metadata and alias snapshots for offline reuse."""
        builds = self.get_json("outputs/builds/metadata.json", force_new=True)
        tierlists = self.get_json("outputs/tierlist/metadata.json", force_new=True)
        for entry in tierlists.get("tierlists", []):
            metadata_path = entry.get("metadata_path")
            if metadata_path:
                self.get_json(metadata_path, force_new=True)
        for character in builds.get("characters", []):
            slug = character.get("slug")
            if slug:
                self.get_json(f"outputs/builds/{slug}/metadata.json", force_new=True)
        try:
            self.refresh_aliases()
        except AssetsUnavailable:
            pass
        return self
