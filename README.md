# HSR Guides

Lightweight async Python SDK for the published Honkai: Star Rail guide cards and tier
lists from the [HSR Guide archive](https://mr-lord-rex.github.io/hsr-guide/). The cards
are regenerated every three days; this package only pulls and validates the published
metadata and serves the raw image URLs. It does not need Pillow, aiohttp, or Prydwen.

[Browse the archive](https://mr-lord-rex.github.io/hsr-guide/) ·
[Workflow](https://github.com/MR-LORD-REX/hsr-guide/actions/workflows/render-builds.yml)

## Install

```sh
pip install git+https://github.com/MR-LORD-REX/hsr-guide.git
```

Requires Python 3.10+ and Pydantic v2.

## Quick start

```python
import asyncio

from hsr_guides import Client


async def main() -> None:
    async with Client() as hsr:
        guide = await hsr.fetch_guide("acheron")
        print(guide.character.name, guide.url("guide"))
        print(guide.url("analytics"), guide.url("teams"))

        tier = await hsr.fetch_tier_list("MOC")
        print(tier.metadata.mode, tier.image.raw_git_url)
        print(len(tier.metadata.placements), "placements")


asyncio.run(main())
```

A client can also be created once and used without a context manager.

## API

### `Client(...)`

- `cache_dir` — where metadata and image files are cached (default `~/.cache/hsr-guides`).
- `base_url` — archive raw base URL (defaults to the `main` branch of this repository).
- `timeout` — per-request timeout in seconds (default `30`).
- `ttl` — metadata cache lifetime in seconds (default one day).

### `await hsr.fetch_guide(identifier, *, force_new=False, url_only=False)`

`identifier` accepts a character slug (`"acheron"`), display name (`"Acheron"`), an
alias from `assets/aliases.json` (e.g. `"mei"`), an official id (`1308`), or a numeric
string (`"1308"`).

Returns a `CharacterGuide` with `character` (validated `BuildCharacter`), `cards`
(`{"guide" | "analytics" | "teams": BuildCardImage}`), and `urls`. Passing
`url_only=True` returns just the card URL dict.

Each URL entry is a `CardURL` with `url`, `path`, `width`, `height`, `sha256`, and
`rendered_at`. `guide.url("guide")` is a shortcut for the raw image URL.

### `await hsr.fetch_tier_list(game_mode, *, force_new=False, url_only=False)`

`game_mode` is `"MOC"`, `"PF"`, or `"AS"`. Returns a `TierListGuide` with the validated
`TierListMetadata` (roles, tiers and placements) and the `TierListImage` record. Passing
`url_only=True` returns a single `CardURL`.

### `await hsr.fetch_builds(*, force_new=False)` / `await hsr.fetch_tier_lists(*, force_new=False)`

Return the validated discovery indexes (`BuildMetadata` / `TierListIndex`).

### Updating without a new release

`hsr.update_assets()` brings metadata and aliases up to date on disk (fetching once a
day is enough). `force_new=True` on any fetch ignores the local cache and pulls fresh
metadata. `await hsr.download_image(card_or_url)` downloads a card PNG and caches it.

## Models

All models are Pydantic v2 and available from the package root: `BuildMetadata`,
`BuildCharacter`, `BuildCardImage`, `TierListIndex`, `TierListEntry`,
`TierListMetadata`, `TierListPlacement`, `TierListImage`, plus `CardKind` and
`GameMode`.

## Notes

- Published URLs point at the latest `main` branch; `raw_git_url` is the direct PNG URL.
- Cached metadata is reused for `ttl` seconds and also used as an offline fallback.
- `update_assets()` / `force_new=True` are safe to call from long-running bots.
- Cards derive from [Prydwen](https://www.prydwen.gg/star-rail/), rendered by the
  `workflow/` project in this repository.
