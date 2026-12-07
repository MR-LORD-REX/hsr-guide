# HSR Guide

Async Star Rail guide, analytics, teams-card and tier-list rendering backed by **prydwen-py**.
Renderers accept typed Prydwen models directly. The concise guide preserves the supplied
`render.py` design; analytics and teams cards use the supplied `render_analytic.py` and `render_teams.py` layouts, and tier lists
preserve the `hsr_cards` four-role grid.

## Development

Use Python 3.12 or newer:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

The package depends on `prydwen-py` directly from GitHub. Workflow runs explicitly
upgrade to its latest default-branch commit before installing the renderer; they
do not look for `prydwen-py` on PyPI. Git must be available.

## Fetch and render

```python
import asyncio
from hsr_guide import HSR_Guide

async def main():
    guide = HSR_Guide(root=".")
    characters = await guide.list_characters()
    card = await guide.render_build_card("acheron")
    teams = await guide.teams("acheron")
    analytics = await guide.analytics("acheron")
    tier = await guide.tierlist("MOC")
    print(len(characters), card, analytics, teams, tier)

asyncio.run(main())
```

## Render modeled data

```python
from hsr_guide import AssetStore, BuildCardRenderer
from prydwen import Prydwen

async with Prydwen.StarRail() as source:
    build = await source.character_build("acheron", detailed=False)

assets = AssetStore(root=".")
await assets.prepare(build)
image = BuildCardRenderer(assets).render(build, height=1200)
image.save("guide.png")
```

`BuildCardRenderer.render` takes a `CharacterBuild`; `TierListCardRenderer.render`
takes a `ModeTierList`. Neither renderer converts models to dictionaries or reads JSON.
JSON is used only for the SDK cache, optional source snapshots, and publication metadata.

`AnalyticsCardRenderer.render` and `TeamsCardRenderer.render` also take a `CharacterBuild`.
Prepare their artwork with `await assets.prepare(build, card="analytics")` or
`await assets.prepare(build, card="teams")` before rendering.

The concise guide combines ascension and trace materials into one icon grid. Shared items
appear once with their quantities added together. Large framed icons and counts take
priority over item names; large counts use compact labels such as `x3.3M` while source
models retain the exact totals.

Character names shrink to a readable minimum before wrapping onto additional lines.
Ratings use separate labeled rows for multiple roles or Eidolon conditions, preserving
each role's MoC, PF, and AS ratings. Single-role ratings keep the compact badge row.

## Output layout

```text
outputs/
  builds/
    metadata.json
    acheron/
      metadata.json
      guide/guide.png
      analytics/analytics.png
      teams/teams.png
  tierlist/
    moc/tierlist.png
    moc/metadata.json
    pf/tierlist.png
    pf/metadata.json
    as/tierlist.png
    as/metadata.json
```

Guide, analytics and teams cards are implemented. Materials and detailed card kinds
are removed, and renders remove their obsolete output folders.
All cards are 1920 pixels wide. Guides default to 1200 pixels high; analytics and teams default to 1080.
The supplied UI has one appearance, so there is no invented light/dark theme option.

`teams(character)` and `render_build_card(character, card="teams")` render the same
teams card. It has one column per available endgame mode, ranked team portraits,
usage/performance measurements, mode-specific top partners, and a synergy strip.
The four mode-title icons are bundled shared assets. The supplied layout adapts to
missing modes and synergy-only sources. A source with neither teams nor synergies
receives a clearly labeled "No Published Teams" card, so every character has an output
without inventing team recommendations.

`analytics(character)` and `render_build_card(character, card="analytics")` render the
supplied usage dashboard: top six light cones, top five relic and planar options,
top three main stats per relic slot, and observed E0–E6 usage. Equipment statistics
retain the SDK's combined scope; per-mode partner statistics are not substituted.
Mixed relic combinations retain every set and piece count. Missing percentages remain
distinct from measured zeroes, and empty sections give their space to the remaining
panels. A source without published statistics receives a clearly labeled
"No Published Analytics" card using its source reason when available.

`HSR_Guide.render_all_builds()` renders guides, analytics and teams together with bounded concurrency and
raises `BuildRenderError` containing every failed character/card after publishing successful
cards. A guide without published light cones or relic recommendations raises
`BuildDataUnavailable` and leaves existing output intact. `refresh=True` asks the
SDK to refresh source data and the asset store to refresh downloaded artwork.
Use `cards=("guide",)`, `cards=("analytics",)` or `cards=("teams",)` to render only one type.
`analytics_height` and `teams_height` independently control the dashboard card heights.

`tierlist(mode)` accepts `MOC`, `PF`, or `AS` (case-insensitive). It keeps the
source groups, empty tiers, role columns, tags, movement markers, and eidolons.

## Cached source data and tools

```powershell
.\.venv\Scripts\python.exe -m tools.render_build acheron --cached-data
.\.venv\Scripts\python.exe -m tools.render_build acheron --card teams --cached-data
.\.venv\Scripts\python.exe -m tools.render_build acheron --card analytics --cached-data
.\.venv\Scripts\python.exe -m tools.render_build acheron --height 1080
.\.venv\Scripts\python.exe -m tools.render_all_builds --allow-errors
.\.venv\Scripts\python.exe -m tools.refresh
.\.venv\Scripts\python.exe -m tools.render_tierlists --mode MOC
.\.venv\Scripts\python.exe -m tools.render_tierlists --mode PF --cached-data
.\.venv\Scripts\python.exe -m pytest -q
```

`ReferenceData(root).build(slug)` restores a typed model from `data/builds/` or the
SDK's existing `.prywen_cache/star-rail/character_builds/` cache. Successful online
renders save modeled source snapshots under `data/`. `--cached-data` reuses those
source records while fetching dynamic artwork at runtime. Source timestamps and SHA-256 revisions
are retained in metadata; the image footer uses the source editorial update date.

## Website and scheduled publishing

The Star Rail archive includes character search, element/path/rarity filters,
full-size guide/analytics/teams previews and PNG downloads, mode-specific tier lists, and a
Python-library quick start. Every character and tier list also has a crawlable
standalone page. Artwork loads from source URLs at runtime. Generated card previews
and downloads use the metadata's raw GitHub URLs, with the main-branch repository
path as a fallback. Card PNGs stay under `outputs/` and are not duplicated into
the website artifact.

Build and preview the complete website from the repository root:

```powershell
.\.venv\Scripts\python.exe -m tools.build_gallery --stage _site
.\.venv\Scripts\python.exe -m http.server 8765 --directory _site
```

Open `http://localhost:8765`. Author the UI under `site/`; `docs/` is generated.
Serve `docs/` or its staged copy `_site/` for local previews and deployment. Card
images load directly from the GitHub repository, so commit and push newly rendered
cards before expecting them to appear online. Downloads fetch the remote PNG into
memory to preserve the save-file behavior across origins. Set `SITE_URL` when
publishing at a different origin or repository path.

`.github/workflows/render-builds.yml` follows the Endfield publishing pipeline.
It checks daily at **03:00 UTC** and refreshes after three UTC calendar days
since the last successful run, including across month boundaries. Manual
**Run workflow** always refreshes immediately. Each refresh installs the latest
`prydwen-py` Git commit, tests the library, renders every guide, analytics and teams card
along with the three tier lists, verifies images, regenerates the website, commits the
generated snapshots/cards/pages, and deploys the Pages artifact with raw card links.
Only SDK source data is cached between workflow runs; downloaded artwork remains
in process memory. The workflow requires Actions write access to repository contents.

In GitHub repository **Settings → Pages**, choose **GitHub Actions** as the build
source, then run **Refresh Star Rail archive** from the Actions tab for the initial
deployment. The default site address is `https://mr-lord-rex.github.io/hsr-guide/`.
The configured workflow publishes there; creating these files alone does not
enable Pages or deploy a public site.

`outputs/render-report.json` distinguishes unavailable character/card data from actual render
failures. Successful cards are retained on partial failure, but a failed refresh
does not advance the three-day checkpoint or deploy a partial update. The report
is uploaded as a workflow artifact. All three character card types are implemented.

## Structure and assets

The Endfield-style package contains `client.py` (pipeline), `data.py` (asset store and
cached source data), `render.py` (typed renderers), `surface.py` (approved guide drawing),
`analytics_surface.py` (supplied analytics drawing), `teams_surface.py` (supplied teams drawing),
`tier_surface.py` (copied tier drawing),
and standalone consumer models under `model/`.

Fonts and element/stat icons are copied from `hsr_cards`; panel icons and slot icons
come from the supplied root files. Only shared fonts, panel/slot icons, elements, paths,
stat icons, and endgame-mode icons are bundled. Character-specific art, skills, cones, relics, and materials
are fetched from modeled URLs at runtime and kept in a bounded in-memory LRU cache.
Concurrent requests for the same URL share one fetch; dynamic images are never saved
to an asset folder or disk cache. Asset identity uses full references and URLs. Optional missing artwork
uses the existing UI placeholders; missing hero art is an explicit render error.
Analytics uses shared fallback glyphs when optional equipment or Eidolon artwork is
missing. HTTP 404/410 artwork failures are remembered in memory for the asset-store
lifetime; `refresh=True` retries them. Transient network failures remain retryable.
See `src/hsr_guide/assets/SOURCES.md` for provenance.

`AssetStore` instances share a process cache by default. Pass `cache=ImageCache(...)`
for an isolated cache with custom item and decoded-byte limits. Cache reads return
image copies so drawing cannot mutate artwork used by another render.

Pass `repository="owner/repository"` and optionally `branch="main"` to publish
raw and GitHub blob links. Without a repository, URL fields remain null. Metadata models
live under `hsr_guide.model` and preserve the guide/analytics/teams contract without
claiming unfinished cards exist.


## Template behavior

The supplied layout controls content limits: up to four light cones, three editorial
teams, and nine synergies. When editorial teams are absent, TOP TEAMS shows the
highest-ranked available analytics team for MoC, PF, AS, and Anomaly, in that order.
Tied or unranked teams retain source order, and modes without data are omitted.
All four available mode teams remain visible while the left column adapts to their
height, reclaiming spare light-cone panel space as needed. Only the selected teams’
portraits are fetched at runtime and cached in memory.
Long trace priorities wrap labels and tighten spacing to
fit the center column, scaling the complete row only when necessary. The central
character artwork is raised by 20% of its frame height. Long stat-target values
wrap onto additional lines within their cells, preserving the complete suggestion.
Optional recommendations without artwork, such as Flex relic slots, use the existing
glyph tile. Unpublished scores remain blank instead of printing a Python null value.
