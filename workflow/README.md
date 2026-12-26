# HSR Guide

Generated Honkai: Star Rail guide, analytics, teams, and tier-list cards, published by
GitHub Actions. Fetch the metadata you need, validate it with the supplied Pydantic
models, and use the PNG's raw GitHub URL in your app, website, or bot.

[Browse the cards](https://mr-lord-rex.github.io/hsr-guide/) ·
[Scheduled workflow](https://github.com/MR-LORD-REX/hsr-guide/actions/workflows/render-builds.yml)

## 1. Copy the metadata models

You only need Python 3.10+ and Pydantic v2 to consume the published metadata:

```sh
pip install "pydantic>=2.8,<3"
```

Copy [builds.py](https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/workflow/src/hsr_guide/model/builds.py)
and/or [tierlists.py](https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/workflow/src/hsr_guide/model/tierlists.py)
into your project. Each file stands alone and imports only Pydantic and the Python
standard library. Installing the renderer or `prydwen-py` is unnecessary for this workflow.

The examples below assume these files sit beside your Python script. Pylance can infer
character fields, card kinds, game modes, timestamps, and nested image fields from the
validated objects.

## 2. Choose your metadata

All links below return JSON from the published `main` branch.

| Metadata | Pydantic model | Model file |
| --- | --- | --- |
| [All character builds](https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/outputs/builds/metadata.json) | `BuildMetadata` | [builds.py](https://github.com/MR-LORD-REX/hsr-guide/blob/main/workflow/src/hsr_guide/model/builds.py) |
| [One character: Acheron](https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/outputs/builds/acheron/metadata.json) | `BuildCharacter` | [builds.py](https://github.com/MR-LORD-REX/hsr-guide/blob/main/workflow/src/hsr_guide/model/builds.py) |
| [Available tier lists](https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/outputs/tierlist/metadata.json) | `TierListIndex` | [tierlists.py](https://github.com/MR-LORD-REX/hsr-guide/blob/main/workflow/src/hsr_guide/model/tierlists.py) |
| [Memory of Chaos](https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/outputs/tierlist/moc/metadata.json) | `TierListMetadata` | [tierlists.py](https://github.com/MR-LORD-REX/hsr-guide/blob/main/workflow/src/hsr_guide/model/tierlists.py) |
| [Pure Fiction](https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/outputs/tierlist/pf/metadata.json) | `TierListMetadata` | [tierlists.py](https://github.com/MR-LORD-REX/hsr-guide/blob/main/workflow/src/hsr_guide/model/tierlists.py) |
| [Apocalyptic Shadow](https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/outputs/tierlist/as/metadata.json) | `TierListMetadata` | [tierlists.py](https://github.com/MR-LORD-REX/hsr-guide/blob/main/workflow/src/hsr_guide/model/tierlists.py) |

For another character, replace `acheron` with its `slug` from the build index in
`outputs/builds/<slug>/metadata.json`. Each character's metadata is the same
`BuildCharacter` object included in the build index.

## 3. Load character cards

```python
from urllib.request import urlopen

from builds import BuildMetadata

BUILDS_URL = (
    "https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/"
    "outputs/builds/metadata.json"
)

with urlopen(BUILDS_URL, timeout=30) as response:
    builds = BuildMetadata.model_validate_json(response.read())

character = next(item for item in builds.characters if item.slug == "acheron")
card = character.images["guide"]

print(character.name, character.official_id)
print(card.raw_git_url)
print(card.width, card.height, card.rendered_at)
```

Use `character.images["analytics"]` or `character.images["teams"]` to select the other
cards. The `images` dictionary describes the cards currently published for that
character; use `.get("analytics")` when your app should handle an absent card.

If you already know the character's slug, fetch just that character:

```python
from urllib.request import urlopen

from builds import BuildCharacter

CHARACTER_URL = (
    "https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/"
    "outputs/builds/acheron/metadata.json"
)

with urlopen(CHARACTER_URL, timeout=30) as response:
    character = BuildCharacter.model_validate_json(response.read())

print(character.images["teams"].raw_git_url)
```

## 4. Discover tier lists

The tier-list index lists available modes, their display names, per-mode metadata
URLs, and image records. You can get a PNG URL directly from the index, then fetch
per-mode metadata only when you need rankings or source details.

```python
from urllib.request import urlopen

from tierlists import TierListIndex, TierListMetadata

TIERLISTS_URL = (
    "https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/"
    "outputs/tierlist/metadata.json"
)

with urlopen(TIERLISTS_URL, timeout=30) as response:
    tierlists = TierListIndex.model_validate_json(response.read())

for entry in tierlists.tierlists:
    print(entry.mode, entry.name, entry.image.raw_git_url)

entry = next(item for item in tierlists.tierlists if item.mode == "MOC")
if entry.metadata_raw_git_url is None:
    raise ValueError("No published metadata URL for this tier list")

with urlopen(entry.metadata_raw_git_url, timeout=30) as response:
    tierlist = TierListMetadata.model_validate_json(response.read())

for placement in tierlist.placements:
    print(placement.name, placement.role, placement.group, placement.tier)
```

Modes are `MOC` (Memory of Chaos), `PF` (Pure Fiction), and `AS` (Apocalyptic Shadow).
A character can have multiple placements for different roles or groups. Preserve
those rows when using the ranking data.

## URLs, caching, and updates

- `raw_git_url` is the direct PNG URL to display, embed, or download. `blob_url` opens
  GitHub's file page; `path` is relative to this repository.
- Tier-list entries also provide `metadata_raw_git_url`, `metadata_blob_url`, and
  `metadata_path` for their per-mode JSON. Only modes with published metadata and an
  available PNG appear in the index.
- Image records include `width`, `height`, `rendered_at`, `sha256`, and `source_sha256`.
  Use `sha256` to detect changed image content or check a downloaded PNG.
- Root metadata includes `model_version` and `updated_at`. Per-mode tier metadata also
  includes its source URL, source timestamps, roles, tiers, and placements. Per-character
  files are `BuildCharacter` objects and do not have root-index fields.
- Published URLs use the latest `main` branch. Refresh your metadata when checking for
  new cards and use its image URLs. Raw GitHub responses may be cached briefly after
  publication. URL fields can be `null` in metadata generated locally without a repository.

The [GitHub workflow](https://github.com/MR-LORD-REX/hsr-guide/blob/main/.github/workflows/render-builds.yml)
checks daily at 03:00 UTC and refreshes the archive when three UTC calendar days have
elapsed since the last successful refresh. It publishes character cards, tier lists,
and their metadata together. Maintainers can also trigger a refresh manually.

Cards use data from [Prydwen](https://www.prydwen.gg/star-rail/). Where the source has
no published analytics or teams, the corresponding card displays a no-data notice.
