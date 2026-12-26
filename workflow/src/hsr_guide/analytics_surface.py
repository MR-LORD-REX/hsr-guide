"""Typed implementation of the supplied ranked-usage analytics dashboard."""

from __future__ import annotations

import math

from PIL import Image, ImageDraw
from prydwen.games.star_rail.models.builds import CharacterBuild
from prydwen.games.star_rail.models.sections import EquipmentUsage, ObservedValue, StatUsage

from . import surface as ui
from .data import ANALYTICS_LIMITS, AssetStore, analytics_icon


class _LayoutOverflow(ValueError):
    pass


def fraction(usage: ObservedValue) -> float:
    value = usage.value
    return max(0, min(1, value / 100)) if value is not None and math.isfinite(value) else 0


def wrapped(label: str, size: float, color, width: int) -> Image.Image:
    if width < 8:
        raise _LayoutOverflow("Analytics text has no available width")
    font, lines, current = ui.F(size), [], ""
    for word in label.split():
        candidate = f"{current} {word}".strip()
        if int(font.getlength(candidate)) + 4 <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = ""
        for character in word:
            if current and int(font.getlength(current + character)) + 4 > width:
                lines.append(current)
                current = ""
            current += character
    if current:
        lines.append(current)
    return ui.V([ui.T(line, size, color) for line in lines], 1)


def bar(width: int, height: int, share: float, color) -> Image.Image:
    width, height = max(int(width), 4), max(int(height), 3)
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([0, 0, width - 1, height - 1], height // 2, fill=(255, 255, 255, 26))
    share = max(0, min(1, share)) if math.isfinite(share) else 0
    if share:
        end = max(1, int(width * share))
        draw.rounded_rectangle([0, 0, end - 1, height - 1], min(height, end) // 2,
                               fill=tuple(color) + (255,))
    return image


def equipment_name(entry: EquipmentUsage) -> str:
    real = [part for part in entry.items if part.item is not None]
    if len(entry.items) == 1 and real:
        return real[0].item.name
    labels = []
    for part in entry.items:
        if part.item is not None:
            prefix = f"{part.pieces}PC " if part.pieces else ""
            labels.append(prefix + part.item.name)
        elif part.flex:
            labels.append("Flex")
        elif part.label:
            labels.append(part.label)
    return " + ".join(labels) or entry.label or "Unspecified equipment"


def icon_box(reference, size: int, *, rounded: bool = False, fallback: str | None = None) -> Image.Image:
    image = Image.new("RGBA", (size, size))
    icon = ui.asset(reference, size)
    if icon is None and fallback:
        icon = ui.gly(fallback, size, ui.MUT)
        if icon is not None:
            icon.thumbnail((size, size), ui.LZ)
    if icon is not None:
        icon = ui.rround(icon, max(6, size // 8)) if rounded else icon
        ui.put(image, icon, (size - icon.width) // 2, (size - icon.height) // 2)
    return image


def rank_row(entry: EquipmentUsage, index: int, width: int, scale: float, accent, rounded: bool) -> Image.Image:
    padding, gap, size = int(7 * scale), int(8 * scale), int(46 * scale)
    rank_width, percent_width = int(22 * scale), int(68 * scale)
    text_width = width - 2 * padding - rank_width - size - percent_width - 3 * gap
    name = wrapped(equipment_name(entry), max(14, 17 * scale), ui.TXT, text_width)
    middle = ui.V([name, bar(text_width, max(5, int(6 * scale)), fraction(entry.usage), accent)], 4)
    color = ui.GOLD if index == 0 else ui.TXT
    share = wrapped(entry.usage.display, max(15, 19 * scale), color, percent_width)
    rank = ui.V([ui.T(str(index + 1), max(14, 18 * scale), ui.GOLD if index == 0 else ui.MUT)],
                0, "center", rank_width)
    content = ui.Hs([rank, icon_box(analytics_icon(entry), size, rounded=rounded,
                                  fallback="lightcone" if rounded else "cogs"), middle,
                     ui.V([share], 0, "right", percent_width)], gap)
    image = Image.new("RGBA", (width, content.height + 2 * padding))
    ImageDraw.Draw(image).rounded_rectangle(
        [0, 0, width - 1, image.height - 1], 8,
        fill=tuple(ui.GOLD) + (28,) if index == 0 else (255, 255, 255, 12),
        outline=tuple(ui.GOLD) + (120,) if index == 0 else None, width=1,
    )
    ui.put(image, content, padding, padding)
    return image


def ranked(build: CharacterBuild, key: str, width: int, scale: float, accent) -> Image.Image:
    entries = getattr(build.analytics, key)[:ANALYTICS_LIMITS[key]]
    return ui.V([rank_row(entry, index, width, scale, accent, key == "light_cones")
                 for index, entry in enumerate(entries)], 5 * scale, "left", width)


def stat_row(stat: StatUsage, width: int, scale: float, accent, top: bool) -> Image.Image:
    icon = ui.asset(stat.icon, int(22 * scale))
    share = wrapped(stat.usage.display, max(14, 16 * scale), ui.GOLD if top else ui.MUT,
                    max(int(65 * scale), width // 4))
    left = icon.width + 6 if icon is not None else 0
    name = wrapped(stat.stat, max(14, 16 * scale), ui.TXT, width - left - share.width - 8)
    line = Image.new("RGBA", (width, max(name.height, share.height, icon.height if icon else 0)))
    ui.put(line, icon, 0, (line.height - icon.height) // 2 if icon else 0)
    ui.put(line, name, left, (line.height - name.height) // 2)
    ui.put(line, share, width - share.width, (line.height - share.height) // 2)
    return ui.V([line, bar(width, max(4, int(5 * scale)), fraction(stat.usage), accent)], 3, "left", width)


def slots(build: CharacterBuild, width: int, scale: float, accent) -> Image.Image:
    gap, columns, padding = int(10 * scale), 4 if width >= 900 else 2, int(10 * scale)
    cell_width = (width - gap * (columns - 1)) // columns
    inner_width, cards = cell_width - 2 * padding, []
    for slot in build.analytics.main_stats:
        if not slot.stats:
            continue
        icon = ui.asset(slot.icon, 28 * scale)
        title = wrapped(slot.slot.upper(), max(15, 17 * scale), ui.GOLD,
                        inner_width - (icon.width + 8 if icon else 0))
        header = ui.Hs([icon, title], 8)
        content = ui.V([header] + [stat_row(stat, inner_width, scale, accent, index == 0)
                                  for index, stat in enumerate(slot.stats[:3])], 7 * scale, "left", inner_width)
        card = Image.new("RGBA", (cell_width, content.height + 2 * padding))
        ImageDraw.Draw(card).rounded_rectangle([0, 0, cell_width - 1, card.height - 1], 8,
                                              fill=(255, 255, 255, 12))
        ui.put(card, content, padding, padding)
        cards.append(card)
    return ui.flow(cards, width, gap, int(10 * scale))


def eidolons(build: CharacterBuild, width: int, scale: float, accent) -> Image.Image:
    entries = sorted(build.analytics.eidolons, key=lambda entry: entry.level)
    count, height = len(entries), int(120 * scale)
    column_width = min(int(70 * scale), (width - int(10 * scale) * (count - 1)) // count)
    if column_width < 8:
        raise _LayoutOverflow("Eidolon columns have no available width")
    maximum = max((fraction(entry.usage) for entry in entries), default=0)
    labels = [wrapped(entry.usage.display, max(14, 17 * scale),
                      ui.GOLD if maximum and fraction(entry.usage) == maximum else ui.TXT, column_width)
              for entry in entries]
    top_height, columns = max(label.height for label in labels), []
    for entry, label in zip(entries, labels, strict=True):
        share = fraction(entry.usage) / maximum if maximum else 0
        filled = int(height * share)
        chart = Image.new("RGBA", (column_width, height + top_height + 4))
        draw = ImageDraw.Draw(chart)
        draw.rounded_rectangle([0, top_height + 4, column_width - 1, chart.height - 1], 7,
                               fill=(255, 255, 255, 16))
        if filled:
            draw.rounded_rectangle([0, chart.height - filled, column_width - 1, chart.height - 1],
                                   min(7, filled // 2), fill=tuple(accent) + (255,))
        ui.put(chart, label, (column_width - label.width) // 2, chart.height - filled - label.height - 4)
        icon = icon_box(entry.icon, min(int(38 * scale), column_width), fallback="character")
        level = wrapped(f"E{entry.level}", max(14, 17 * scale), ui.GOLD, column_width)
        columns.append(ui.V([chart, icon, level], 4, "center", column_width))
    gap = (width - count * column_width) // (count + 1)
    image = Image.new("RGBA", (width, max(column.height for column in columns)))
    for index, column in enumerate(columns):
        ui.put(image, column, gap + index * (column_width + gap), 0)
    return image


def _header(build: CharacterBuild, width: int):
    sample = build.analytics.sample_size
    subtitle = ui.T(f"Based on {sample:,} runs" if build.analytics.available and sample is not None else "", 17, ui.MUT)
    suffix = ui.T("ANALYTICS", 44, ui.GOLD)
    icon = ui.asset(build.character.icon, 60)
    available = width - subtitle.width - 24 - suffix.width - 16 - (icon.width + 14 if icon else 0)
    name = None
    for size in range(44, 27, -2):
        name = wrapped(build.character.name.upper(), size, ui.TXT, available)
        if name.height <= ui.T("Ag", size).height * 2 + 1:
            break
    return ui.Hs([ui.rround(icon, 12) if icon else None, ui.Hs([name, suffix], 16)], 14), subtitle


def _render_analytics(build: CharacterBuild, height: int) -> Image.Image:
    width, gap, padding, overhead = 1920, 12, 18, 73
    canvas, accent, margin, top, bottom = ui.frame(build, width, height, 1, .5, title="Analytics")
    title, subtitle = _header(build, width - 2 * margin)
    ui.put(canvas, title, margin, top)
    ui.put(canvas, subtitle, width - margin - subtitle.width, top + 22)
    start = top + title.height + 10
    analytics = build.analytics
    first = [(title, icon, key) for title, icon, key in (
        ("Top Light Cones", "lightcone", "light_cones"),
        ("Top Relics", ui.TITLE_ICONS["relics"], "relic_sets"), ("Top Planars", "cogs", "planar_sets"),
    ) if analytics.available and getattr(analytics, key)]
    second = []
    if analytics.available and any(slot.stats for slot in analytics.main_stats):
        second.append(("Relic Stat Usage", ui.TITLE_ICONS["relics"], "main_stats"))
    if analytics.available and analytics.eidolons:
        second.append(("Usage by Eidolon", "character", "eidolons"))
    if not first and not second:
        reason = analytics.unavailable_reason or "No usage statistics are published for this character."
        content = ui.V([wrapped(reason, 30, ui.TXT, width - 2 * margin - 2 * padding),
                        wrapped("This card will update when source data becomes available.", 22,
                                ui.MUT, width - 2 * margin - 2 * padding)], 16)
        ui.put(canvas, ui.panel("No Published Analytics", "cogs", content, width - 2 * margin,
                              bottom - start, accent, 1), margin, start)
        return canvas
    unit, rows = (width - 2 * margin - 2 * gap) // 3, []
    if first:
        column_width = (width - 2 * margin - gap * (len(first) - 1)) // len(first)
        rows.append((first, [column_width] * len(first)))
    if second:
        rows.append((second, [width - 2 * margin] if len(second) == 1 else [2 * unit + gap, unit]))
    available = bottom - start
    heights = ([available] if len(rows) == 1 else
               [int((available - gap) * .585), available - gap - int((available - gap) * .585)])
    for scale in ui.LADDER:
        contents = []
        try:
            for (sections, widths), row_height in zip(rows, heights, strict=True):
                row = []
                for (_, _, key), column_width in zip(sections, widths, strict=True):
                    inner = column_width - 2 * padding
                    content = (slots(build, inner, scale, accent) if key == "main_stats" else
                               eidolons(build, inner, scale, accent) if key == "eidolons" else
                               ranked(build, key, inner, scale, accent))
                    if content.width > inner or content.height + overhead > row_height:
                        raise _LayoutOverflow("Analytics section needs a smaller scale")
                    row.append(content)
                contents.append(row)
        except _LayoutOverflow:
            continue
        position = start
        for (sections, widths), row_contents, row_height in zip(rows, contents, heights, strict=True):
            left = margin
            for (label, icon, _), content, column_width in zip(sections, row_contents, widths, strict=True):
                ui.put(canvas, ui.panel(label, icon, content, column_width, row_height, accent, 1), left, position)
                left += column_width + gap
            position += row_height + gap
        return canvas
    raise _LayoutOverflow("Analytics dashboard does not fit the available card area")


def render_analytics(build: CharacterBuild, *, height: int = 1080,
                     assets: AssetStore | None = None) -> Image.Image:
    if not isinstance(build, CharacterBuild):
        raise TypeError("build must be a prydwen CharacterBuild model")
    if isinstance(height, bool) or not isinstance(height, int) or height < 1080:
        raise ValueError("height must be an integer of at least 1080 pixels")
    token = ui._ASSET_STORE.set(assets or AssetStore())
    try:
        return _render_analytics(build, height)
    finally:
        ui._ASSET_STORE.reset(token)
