"""Typed implementation of the supplied endgame columns and synergy-strip UI."""

from __future__ import annotations

from PIL import Image, ImageDraw
from prydwen.games.star_rail.models.builds import CharacterBuild, TeamMode, TeamVariant
from prydwen.games.star_rail.models.common import AssetRef
from prydwen.games.star_rail.models.sections import ModeAnalytics

from . import surface as ui
from .data import PACKAGE_ASSETS, AssetStore, canonical_team_mode, ranked_teams, team_modes

ABBR = {"moc": "MoC", "pf": "PF", "as": "AS", "aa": "AA"}
MODE_ICONS = {
    "moc": "memory-of-chaos.png", "pf": "pure-fiction.png",
    "as": "apocalyptic-shadow.png", "aa": "anomaly-arbitration.png",
}
TEAM_COUNTS = (8, 7, 6, 5, 4)
MIN_SCALE = .82
PARTNERS_PER_MODE = 8
SCALES = (1.3, 1.2, 1.1, 1.0, .94, .88, .82, .76, .7, .64, .58)


class _LayoutOverflow(ValueError):
    pass


def fmt(value: str) -> str:
    try:
        number = float(value.replace(",", ""))
        return f"{number:,.0f}" if number >= 1000 else value
    except ValueError:
        return value


def pct(value: str | None) -> float:
    try:
        return max(0, min(100, float((value or "").strip().rstrip("%"))))
    except ValueError:
        return 0


def portrait(name: str, reference: AssetRef | None, size: float) -> Image.Image:
    return ui.chip(name, reference, size / ui.CHARACTER_ICON_SCALE, lab=False)


def partners_for(build: CharacterBuild, mode: TeamMode) -> ModeAnalytics | None:
    key = canonical_team_mode(mode.mode)
    return next((item for item in build.analytics.modes if canonical_team_mode(item.mode) == key), None)


def team_row(team: TeamVariant, width: int, scale: float, accent, max_rate: float, first: bool) -> Image.Image:
    padding, icon_size = int(8 * scale), int(48 * scale)
    rank_width = int(62 * scale)
    rank_text = ui.T(f"#{team.rank}" if team.rank is not None else "-", max(18, 23 * scale), ui.GOLD)
    rank_text.thumbnail((rank_width, rank_text.height), ui.LZ)
    rank = ui.V([ui.T("RANK", max(11, 12 * scale), ui.MUT), rank_text], 0, "center", rank_width)
    chips = ui.Hs([
        portrait(name, team.character_assets[index] if index < len(team.character_assets) else None, icon_size)
        for index, name in enumerate(team.characters[:4])
    ], int(5 * scale), "top")
    blocks = []
    if team.measurements:
        primary = team.measurements[0]
        second = next((item for item in team.measurements[1:] if "E2" in item.label), None)
        blocks.append(ui.T(fmt(primary.value.display), max(21, 27 * scale), ui.TXT))
        label = primary.label.replace("Avg. ", "").upper()
        if second:
            label += f"   E2 {fmt(second.value.display)}"
        blocks.append(ui.T(label, max(11, 13 * scale), ui.GOLD))
    bar_width = int(110 * scale)
    bar = Image.new("RGBA", (bar_width, max(4, int(5 * scale))), (255, 255, 255, 28))
    share = pct(team.application_rate) / max_rate if max_rate else 0
    if share:
        ImageDraw.Draw(bar).rectangle(
            [0, 0, min(bar_width - 1, max(1, int((bar_width - 1) * share))), bar.height - 1],
            fill=tuple(accent) + (255,),
        )
    blocks.extend([ui.T(f"USAGE {team.application_rate or '-'}", max(11, 12 * scale), ui.MUT), bar])
    right = ui.V(blocks, int(2 * scale), "left")
    rank_gap, detail_gap = int(14 * scale), max(4, int(8 * scale))
    if 2 * padding + rank.width + rank_gap + chips.width + detail_gap + right.width > width:
        raise _LayoutOverflow("Team portraits and measurements need a smaller scale")
    height = max(chips.height, right.height, rank.height) + 2 * padding
    row = Image.new("RGBA", (width, height))
    ImageDraw.Draw(row).rounded_rectangle(
        [0, 0, width - 1, height - 1], 8,
        fill=tuple(ui.GOLD) + (30,) if first else (255, 255, 255, 12),
        outline=tuple(ui.GOLD) + (130,) if first else None, width=1,
    )
    ui.put(row, rank, padding, (height - rank.height) // 2)
    ui.put(row, chips, padding + rank.width + rank_gap, (height - chips.height) // 2)
    ui.put(row, right, width - padding - right.width, (height - right.height) // 2)
    return row


def partner_block(mode: ModeAnalytics | None, width: int, scale: float) -> Image.Image | None:
    if not mode or not mode.partners:
        return None
    gap, size = int(6 * scale), int(46 * scale)
    cell_width = (width - gap * 3) // 4
    cells = []
    for partner in mode.partners[:PARTNERS_PER_MODE]:
        icon = portrait(partner.character.name, partner.character.icon, size)
        label = ui.wrapt(partner.usage.display, max(13, 15 * scale), ui.GOLD, cell_width, 1, "center")
        cells.append(ui.V([icon, label], 2, "center", cell_width))
    return ui.V([
        ui.subhead("Top partners", width, scale), ui.flow(cells, width, gap, int(6 * scale)),
    ], 6 * scale, "left", width)


def mode_content(build: CharacterBuild, mode: TeamMode, width: int, scale: float, accent, count: int) -> Image.Image:
    variants = ranked_teams(mode, count)
    maximum = max((pct(team.application_rate) for team in variants), default=0) or 1
    badge = ui.pill(ABBR.get(canonical_team_mode(mode.mode), mode.label[:3]), 15 * scale, ui.GOLD)
    phase = ui.wrapt((mode.phase or "").replace(" — ", "  ·  "), max(13, 15 * scale), ui.MUT,
                    width - badge.width - 8, 2)
    header = ui.Hs([badge, phase], 8)
    rows = ui.V([team_row(team, width, scale, accent, maximum, index == 0)
                 for index, team in enumerate(variants)], 6 * scale, "left", width)
    return ui.V([header, rows, partner_block(partners_for(build, mode), width, scale)], 8 * scale, "left", width)


def synergy_chips(build: CharacterBuild, width: int, scale: float, columns: int = 5) -> Image.Image:
    gap = int(10 * scale)
    cell_width = (width - gap * (columns - 1)) // columns
    cells = []
    for synergy in build.synergies:
        if not synergy.characters:
            continue
        reference = synergy.character_assets[0] if synergy.character_assets else None
        icon = portrait(synergy.characters[0], reference, 52 * scale)
        text_width = cell_width - icon.width - 8
        role = synergy.role or ""
        color = ui.ELEM.get(role.split(" ")[0], ui.MUT)
        labels = ui.V([
            ui.wrapt(synergy.characters[0], max(15, 18 * scale), ui.TXT, text_width, 2),
            ui.wrapt(role, max(12, 14 * scale), color, text_width, 2),
        ], 2)
        cells.append(ui.V([ui.Hs([icon, labels], 8)], 0, "left", cell_width))
    return ui.flow(cells, width, gap, int(8 * scale))


def fit_modes(build: CharacterBuild, modes: list[TeamMode], width: int, available: int, accent, overhead: int):
    for count in TEAM_COUNTS:
        scales = SCALES if count == TEAM_COUNTS[-1] else tuple(scale for scale in SCALES if scale >= MIN_SCALE)
        for scale in scales:
            try:
                contents = [mode_content(build, mode, width, scale, accent, count) for mode in modes]
            except _LayoutOverflow:
                continue
            if max(content.height for content in contents) + overhead <= available:
                return contents
    raise _LayoutOverflow("Team columns do not fit the available card area")


def _header(build: CharacterBuild):
    character = build.character
    icon = ui.asset(character.icon, 60)
    title = ui.Hs([
        ui.rround(icon, 12) if icon else None,
        ui.Hs([ui.T(character.name.upper(), 44, ui.TXT), ui.T("TEAMS", 44, ui.GOLD)], 16),
    ], 14)
    analytics = build.analytics
    subtitle = (f"Based on {analytics.sample_size:,} runs  |  ranked by usage"
                if analytics.available and analytics.sample_size else "")
    return title, ui.T(subtitle, 17, ui.MUT)


def _render_teams(build: CharacterBuild, width: int, height: int) -> Image.Image:
    canvas, accent, margin, top, bottom = ui.frame(build, width, height, 1, .5, title="Teams")
    title, subtitle = _header(build)
    ui.put(canvas, title, margin, top)
    ui.put(canvas, subtitle, width - margin - subtitle.width, top + 22)
    start = top + title.height + 10
    modes = team_modes(build)
    has_synergies = any(synergy.characters for synergy in build.synergies)
    padding, gap = 18, 12
    if not modes and not has_synergies:
        content_width = width - 2 * margin - 2 * padding
        content = ui.V([
            ui.wrapt("No team or synergy recommendations are published for this character.",
                     30, ui.TXT, content_width),
            ui.wrapt("This card will update when source data becomes available.",
                     22, ui.MUT, content_width),
        ], 16, "left", content_width)
        ui.put(canvas, ui.panel("No Published Teams", ui.TITLE_ICONS["teams"], content,
                              width - 2 * margin, bottom - start, accent, 1), margin, start)
        return canvas
    overhead = 46 + padding // 2 + padding
    strip_height = 0
    synergy_width = width - 2 * margin - 2 * padding
    if has_synergies:
        minimum = synergy_chips(build, synergy_width, SCALES[-1]).height + overhead
        strip_height = max(150, minimum) if modes else bottom - start
    available = bottom - start - strip_height - (gap if modes and has_synergies else 0)
    if modes:
        column_width = (width - 2 * margin - gap * (len(modes) - 1)) // len(modes)
        contents = fit_modes(build, modes, column_width - 2 * padding, available, accent, overhead)
        for index, (mode, content) in enumerate(zip(modes, contents, strict=True)):
            icon_name = MODE_ICONS.get(canonical_team_mode(mode.mode))
            icon = str(PACKAGE_ASSETS / "modes" / icon_name) if icon_name else ui.TITLE_ICONS["teams"]
            ui.put(canvas, ui.panel(mode.label, icon, content, column_width, available, accent, 1),
                   margin + index * (column_width + gap), start)
    if has_synergies:
        content = next((synergy_chips(build, synergy_width, scale) for scale in SCALES
                        if synergy_chips(build, synergy_width, scale).height + overhead <= strip_height), None)
        if content is None:
            raise _LayoutOverflow("Synergy characters do not fit the available card area")
        ui.put(canvas, ui.panel("Synergy Characters", "character", content, width - 2 * margin,
                              strip_height, accent, 1), margin, bottom - strip_height)
    return canvas


def render_teams(build: CharacterBuild, *, height: int = 1080, assets: AssetStore | None = None) -> Image.Image:
    if not isinstance(build, CharacterBuild):
        raise TypeError("build must be a prydwen CharacterBuild model")
    if isinstance(height, bool) or not isinstance(height, int) or height < 1080:
        raise ValueError("height must be an integer of at least 1080 pixels")
    token = ui._ASSET_STORE.set(assets or AssetStore())
    try:
        return _render_teams(build, 1920, height)
    finally:
        ui._ASSET_STORE.reset(token)
