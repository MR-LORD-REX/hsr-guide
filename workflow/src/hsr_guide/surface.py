"""HSR concise-guide card renderer (layout "A": hero in the middle, two flexible side columns).

Usage:
    image = render_guide(build, H=1200, assets=assets)
    image.convert('RGB').save('guide.png')

How the dynamic layout works
  * every section is a function  s_xxx(D, w, s, acc, lim) -> RGBA image (or None when it has no data)
      w = inner width, s = scale factor, acc = element accent colour, lim = 3/2/1 "how much content to keep"
  * fit_cols() renders all sections of every column at decreasing scales (LADDER) until every column fits the
    available height, then builds the panels with one shared scale so text sizes stay consistent
  * sections that return None are skipped and the freed height is shared by the remaining panels
  * if even the smallest scale does not fit with lim=3, fewer editorial teams/synergies are shown (lim 2, then 1)
"""
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
from prydwen.games.star_rail.models.builds import BuildRating, CharacterBuild
from prydwen.games.star_rail.models.common import AssetRef

from .data import PACKAGE_ASSETS, AssetStore, combined_materials, top_teams

FD = str(PACKAGE_ASSETS / 'fonts' / 'DIN-Bold.ttf')
FI = str(PACKAGE_ASSETS / 'fonts' / 'hsr-icon.ttf')
CHARACTER_ICON_SCALE = 1.3
LIGHT_CONE_ICON_SCALE = 1.3
TITLE_ICONS = {
    'teams': str(PACKAGE_ASSETS / 'icons' / 'teams.png'),
    'relics': str(PACKAGE_ASSETS / 'icons' / 'relics.png'),
    'key': str(PACKAGE_ASSETS / 'icons' / 'materials.png'),
}
_ASSET_STORE: ContextVar[AssetStore] = ContextVar('guide_assets')
LZ = Image.LANCZOS
ELEM = {'Lightning': (185, 130, 255), 'Fire': (255, 110, 80), 'Ice': (110, 205, 255), 'Wind': (90, 225, 175), 'Physical': (200, 200, 205), 'Quantum': (125, 125, 255), 'Imaginary': (246, 209, 74)}
GOLD, TXT, MUT, PANEL = ((226, 196, 134), (238, 235, 250), (165, 162, 192), (12, 14, 30))
GL = {'preservation': 'l', 'nihility': 'm', 'hunt': 'n', 'harmony': 'o', 'erudition': 'p', 'destruction': 'q', 'abundance': 'r', 'remembrance': '_', 'wind': 't', 'quantum': 'u', 'fire': 'v', 'ice': 'w', 'imaginary': 'x', 'lightning': 'y', 'physical': 'z', 'star': 'b', 'lightcone': 'Q', 'character': 'K', 'bulb': 'D', 'rec': 'O', 'cogs': 'X', 'embers': 'N', 'warp': 'C', 'check': 'L'}

@lru_cache(maxsize=128)
def F(s):
    return ImageFont.truetype(FD, max(8, int(s)))

def T(s, sz, col=TXT):
    f = F(sz)
    a, d = f.getmetrics()
    im = Image.new('RGBA', (int(f.getlength(s)) + 4, a + d + 2), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), s, font=f, fill=tuple(col[:3]) + (255,))
    return im

def put(d, s, x, y):
    if s is None:
        return
    x, y = (int(x), int(y))
    if x < 0 or y < 0 or x + s.width > d.width or (y + s.height > d.height):
        left, t = (max(0, -x), max(0, -y))
        r, b = (min(s.width, d.width - x), min(s.height, d.height - y))
        if r <= left or b <= t:
            return
        s = s.crop((left, t, r, b))
        x += left
        y += t
    d.alpha_composite(s, (x, y))

def V(ims, gap=0, al='left', w=None):
    ims = [i for i in ims if i is not None]
    W = w or max([i.width for i in ims] + [1])
    H = sum(i.height for i in ims) + int(gap) * max(0, len(ims) - 1)
    o = Image.new('RGBA', (W, max(H, 1)), (0, 0, 0, 0))
    y = 0
    for i in ims:
        put(o, i, {'left': 0, 'center': (W - i.width) // 2, 'right': W - i.width}[al], y)
        y += i.height + int(gap)
    return o

def Hs(ims, gap=0, va='center', h=None):
    ims = [i for i in ims if i is not None]
    H = h or max([i.height for i in ims] + [1])
    W = sum(i.width for i in ims) + int(gap) * max(0, len(ims) - 1)
    o = Image.new('RGBA', (max(W, 1), H), (0, 0, 0, 0))
    x = 0
    for i in ims:
        put(o, i, x, {'top': 0, 'center': (H - i.height) // 2, 'bottom': H - i.height}[va])
        x += i.width + int(gap)
    return o

def flow(ims, w, gx, gy, al='left'):
    rows, cur, cw = ([], [], 0)
    for i in ims:
        if cur and cw + gx + i.width > w:
            rows.append(cur)
            cur, cw = ([], 0)
        cur.append(i)
        cw += i.width + (gx if len(cur) > 1 else 0)
    if cur:
        rows.append(cur)
    return V([Hs(r, gx, 'top') for r in rows], gy, al, w) if rows else Image.new('RGBA', (w, 1))

def wrapt(s, sz, col, w, ml=2, al='left'):
    f = F(sz)
    L, c = ([], '')
    for x in s.split():
        t = (c + ' ' + x).strip()
        if f.getlength(t) <= w or not c:
            c = t
        else:
            L.append(c)
            c = x
    if c:
        L.append(c)
    if len(L) > ml:
        L = L[:ml]
        while f.getlength(L[-1] + '…') > w and len(L[-1]) > 1:
            L[-1] = L[-1][:-1]
        L[-1] += '…'
    return V([T(line, sz, col) for line in L], 1, al)

def ico(name, sz, tint=None, trim=False):
    im = _ASSET_STORE.get().icon(name)
    if im is None:
        return None
    if trim and im.getbbox():
        im = im.crop(im.getbbox())
        s = max(im.size)
        sq = Image.new('RGBA', (s, s), (0, 0, 0, 0))
        sq.paste(im, ((s - im.width) // 2, (s - im.height) // 2))
        im = sq
    im = im.resize((int(sz), int(sz)), LZ)
    if tint:
        a = im.split()[3]
        im = Image.new('RGBA', im.size, tuple(tint) + (255,))
        im.putalpha(a)
    return im

def gly(n, sz, col):
    f = ImageFont.truetype(FI, int(sz))
    c = GL.get(n, GL['character'])
    left, t, r, b = f.getbbox(c)
    im = Image.new('RGBA', (r - left + 2, b - t + 2), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((-left, -t), c, font=f, fill=tuple(col) + (255,))
    return im

def stat_ico(label, sz, tint):
    lower_label = label.lower()
    k = 'crit-rate' if 'crit' in lower_label and 'rate' in lower_label else 'crit-dmg' if 'crit' in lower_label else 'spd' if 'spd' in lower_label or 'speed' in lower_label else 'break-effect' if 'break' in lower_label else 'effect-hit-rate' if 'hit' in lower_label else 'effect-res' if 'res' in lower_label else 'energy-regeneration-rate' if 'energy' in lower_label else 'outgoing-healing-boost' if 'heal' in lower_label else next((e.lower() + '-dmg-boost' for e in ELEM if e.lower() in lower_label), None) or ('atk' if 'atk' in lower_label else 'def' if 'def' in lower_label else 'hp' if 'hp' in lower_label else None)
    return ico(k + '.png', sz, None, trim=True) if k else None

def cham(w, h, c, ss=3, outline=0):
    m = Image.new('L', (w * ss, h * ss), 0)
    d = ImageDraw.Draw(m)
    e = ss
    pts = [(c * ss, e), (w * ss - e, e), (w * ss - e, (h - c) * ss), ((w - c) * ss, h * ss - e), (e, h * ss - e), (e, c * ss)]
    if outline:
        d.line(pts + [pts[0]], fill=255, width=outline * ss, joint='curve')
    else:
        d.polygon(pts, fill=255)
    return m.resize((w, h), LZ)

def rround(im, r):
    m = Image.new('L', (im.width * 3, im.height * 3), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, im.width * 3 - 1, im.height * 3 - 1], r * 3, fill=255)
    im = im.copy()
    im.putalpha(ImageChops.multiply(im.split()[3], m.resize(im.size, LZ)))
    return im

def tile(w, h, col, glyph, ini=None):
    a = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array(col) * 0.22 * (1 - a) + np.array(col) * 0.7 * a) * np.ones((1, w, 1))
    im = Image.fromarray(arr.astype('uint8')).convert('RGBA')
    d = ImageDraw.Draw(im)
    for k in range(-h, w, 16):
        d.line([(k, h), (k + h, 0)], fill=tuple(col) + (30,), width=2)
    g = gly(glyph, min(w, h) * 0.5, col)
    g.putalpha(g.split()[3].point(lambda v: int(v * 0.5)))
    put(im, g, (w - g.width) // 2, (h - g.height) // 2)
    if ini:
        t = T(ini, min(w, h) * 0.3, (255, 255, 255))
        put(im, t, (w - t.width) // 2, h - t.height - 4)
    d.rectangle([0, 0, w - 1, h - 1], outline=tuple(col) + (210,), width=2)
    return im

def pill(s, sz, fg, a=70, px=10, py=2):
    t = T(s, sz, fg)
    w, h = (t.width + 2 * px, t.height + 2 * py)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w - 1, h - 1], h // 2, fill=tuple(fg) + (a,), outline=tuple(fg) + (170,), width=1)
    put(im, t, px, py)
    return im

def short(n):
    if '•' in n:
        a, b = [x.strip() for x in n.split('•', 1)]
        return a + ' ' + ''.join(w[0] for w in b.split())
    return n

def chip(name, asset, sz, lab=True):
    source = _ASSET_STORE.get().image(asset)
    icon_size = int(sz * CHARACTER_ICON_SCALE)
    ic = source.resize((icon_size, icon_size), LZ) if source is not None else tile(icon_size, icon_size, MUT, 'character')
    ic = rround(ic, max(6, int(icon_size / 7)))
    ImageDraw.Draw(ic).rounded_rectangle([0, 0, ic.width - 1, ic.height - 1], max(6, int(icon_size / 7)), outline=(255, 255, 255, 70), width=2)
    return V([ic, wrapt(short(name), max(16, sz * 0.27), TXT, sz + 18, 3, 'center') if lab else None], 3, 'center')

def op(o, sz=20):
    S = 3
    n = int(sz * 1.0)
    im = Image.new('RGBA', (n * S, n * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = GOLD + (255,)
    w = max(2, n // 9) * S
    cx, cy, r = (n * S * 0.5, n * S * 0.5, n * S * 0.26)
    if o in ('>', '>='):
        yo = -r * 0.35 if o == '>=' else 0
        d.line([(cx - r * 0.6, cy + yo - r), (cx + r * 0.6, cy + yo), (cx - r * 0.6, cy + yo + r)], fill=c, width=w, joint='curve')
    if o == '>=':
        d.line([(cx - r * 0.7, cy + r * 1.25), (cx + r * 0.7, cy + r * 1.25)], fill=c, width=w)
    if o == '=':
        for dy in (-r * 0.45, r * 0.45):
            d.line([(cx - r, cy + dy), (cx + r, cy + dy)], fill=c, width=w)
    return im.resize((n, n), LZ)

def tiercol(t):
    return (255, 198, 92) if t.startswith('T0') else (190, 140, 255) if t.startswith('T1') else (120, 180, 255) if t.startswith('T2') else (170, 170, 190)

def chain(labels, ops, sz, tint, icons=True):
    out = []
    for i, label in enumerate(labels):
        out.append(Hs([stat_ico(label, sz * 1.25, tint) if icons else None, T(label, sz, TXT)], 5))
        if i < len(ops):
            out.append(op(ops[i], sz * 1.2))
    return out

def s_lc(D: CharacterBuild, w, s, acc, lim=3):
    L = D.light_cones[:4]
    n = len(L)
    if not n:
        return None
    gx = int(12 * s)
    cols = min(n, 4)
    cw = (w - gx * (cols - 1)) // cols
    ah = int(min(cw * 1.05, 104 * s) * LIGHT_CONE_ICON_SCALE)
    items = []
    for c in L:
        art = asset(c.asset, ah, trim=True) or tile(int(ah * 0.8), ah, GOLD, 'lightcone')
        rc = {5: (255, 205, 100), 4: (190, 140, 255)}.get(c.rarity, (120, 180, 255))
        stars = Hs([gly('star', 15 * s, rc) for _ in range(c.rarity or 0)], 2)
        tag = pill('Best' if c.weight == 'best' else 'Alt', 16 * s, GOLD if c.weight == 'best' else MUT)
        sc = f'S{c.superimposition}  {c.score_text or ""}' if c.superimposition else c.score_text or ''
        items.append(V([art, stars, wrapt(c.name, max(15, 19 * s), TXT, cw, 3, 'center'), T(sc, max(15, 19 * s), GOLD), tag], 4, 'center', cw))
    return flow(items, w, gx, int(8 * s))

def s_teams(D: CharacterBuild, w, s, acc, lim=3):
    out = []
    if not D.editorial_teams:
        for mode, team in top_teams(D):
            members = [
                chip(name, team.character_assets[index] if index < len(team.character_assets) else None, 60 * s)
                for index, name in enumerate(team.characters[:4])
            ]
            out.append(V([T(f'Top {mode} Team', 21 * s, GOLD), spread(members, w, s, 0)], 6, 'left', w))
        return V(out, 10 * s) if out else None
    lh = T('Ag', 16 * s).height
    for t in D.editorial_teams[:lim]:
        gs = []
        for sl in t.slots:
            cs = [chip(m.name, m.asset, 60 * s) for m in sl.members]
            gs.append(V([T(sl.role or '', 16 * s, MUT), Hs(cs, int(6 * s), 'top')], 3, 'center'))
        out.append(V([T(t.name, 21 * s, GOLD), spread(gs, w, s, lh)], 6, 'left', w))
    return V(out, 10 * s) if out else None

def s_syn(D: CharacterBuild, w, s, acc, lim=3):
    S = [x for x in D.synergies if x.characters][:{3: 9, 2: 6, 1: 4}[lim]]
    if not S:
        return None
    cols = 3 if w >= 380 * s else 2
    gx = int(10 * s)
    iw = (w - gx * (cols - 1)) // cols
    sz = 54 * s
    items = []
    for x in S:
        ic = chip(x.characters[0], x.character_assets[0] if x.character_assets else None, sz, lab=False)
        items.append(Hs([ic, wrapt(x.characters[0], 19 * s, TXT, iw - ic.width - 12, 3)], 8))
    return flow([V([i], 0, 'left', iw) for i in items], w, gx, int(9 * s))

def s_relics(D: CharacterBuild, w, s, acc, lim=3):
    dw = int(26 * s)
    sw = (w - dw) // 2
    subs = []
    for slot, lab in (('cavern', 'Relics'), ('planar', 'Planar')):
        its = [r for g in D.relic_sets if g.slot == slot for r in g.recommendations][:max(3, lim * 3)]
        if not its:
            continue
        pc = its[0].pieces or (4 if slot == 'cavern' else 2)
        gx = int(8 * s)
        ncol = min(len(its), 3)
        iw = (sw - gx * (ncol - 1)) // ncol
        cells = []
        for r in its:
            ic = asset(r.asset, 60 * s) or tile(int(58 * s), int(58 * s), GOLD, 'cogs')
            cells.append(V([ic, wrapt(r.name, 18 * s, TXT, iw, 3, 'center'), T(r.score_text or '', 19 * s, acc)], 3, 'center', iw))
        subs.append(V([Hs([T(lab.upper(), 19 * s, GOLD), pill(f'{pc}P', 15 * s, GOLD)], 8), flow(cells, sw, gx, int(8 * s), 'center')], 8, 'center', sw))
    if len(subs) < 2:
        return subs[0] if subs else None
    return Hs([subs[0], vline(max(x.height for x in subs), dw), subs[1]], 0, 'top')

def s_goals(D: CharacterBuild, w, s, acc, lim=3):
    G = D.stat_targets
    if not G:
        return None
    cols = 3 if w >= 440 * s else 2
    gx = int(10 * s)
    cw = (w - gx * (cols - 1)) // cols
    return flow([V([Hs([stat_ico(g.stat, 24 * s, acc), T(g.stat.upper(), 17 * s, MUT)], 5), wrapt(g.target, 26 * s, TXT, cw - 4, max(1, len(g.target.split())))], 2, 'left', cw) for g in G], w, gx, int(10 * s))

def s_eid(D: CharacterBuild, w, s, acc, lim=3):
    E = D.analytics.eidolons if D.analytics.available else None
    if not E:
        return None
    bh = int(78 * s)
    gx = int(10 * s)
    bw = (w - gx * (len(E) - 1)) // len(E)
    mx = max(e.usage.value for e in E) or 1
    cols = []
    for e in E:
        v = e.usage.value
        h = max(4, int(bh * v / mx))
        bar = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
        d = ImageDraw.Draw(bar)
        d.rectangle([0, 0, bw - 1, bh - 1], fill=(255, 255, 255, 14))
        for y in range(h):
            d.line([(0, bh - 1 - y), (bw, bh - 1 - y)], fill=tuple(int(c * (0.55 + 0.45 * y / max(h, 1))) for c in acc) + (255,))
        cols.append(V([T(f'{v:g}%', 16 * s, TXT), bar, T(f'E{e.level}', 17 * s, GOLD)], 3, 'center', bw))
    return Hs(cols, gx, 'bottom')

def s_tracepriority(D: CharacterBuild, w, s, acc):
    tr = D.trace_priority

    def parts(wrapped):
        row = []
        for i, step in enumerate(tr.skill_steps):
            ring = Image.new('RGBA', (int(56 * s), int(56 * s)), (0, 0, 0, 0))
            draw = ImageDraw.Draw(ring)
            draw.ellipse([1, 1, ring.width - 2, ring.height - 2], fill=tuple(acc) + (40,), outline=tuple(acc) + (200,), width=2)
            icon = asset(step.asset, 42 * s)
            if icon:
                put(ring, icon, (ring.width - icon.width) // 2, (ring.height - icon.height) // 2)
            label = T(step.label, 17 * s, TXT)
            if wrapped:
                words = step.label.split()
                width = max([ring.width] + [T(word, 17 * s, TXT).width for word in words])
                label = wrapt(step.label, 17 * s, TXT, width, max(1, len(words)), 'center')
            row.append(V([ring, label], 2, 'center'))
            if i < len(tr.skill_operators):
                operator = op(tr.skill_operators[i], 30 * s)
                column = Image.new('RGBA', (operator.width, ring.height + 2 + 20), (0, 0, 0, 0))
                put(column, operator, 0, (ring.height - operator.height) // 2)
                row.append(column)
        return row

    gap = int(12 * s)
    result = Hs(parts(False), gap, 'top')
    if result.width <= w:
        return result
    row = parts(True)
    gap = min(gap, max(int(4 * s), (w - sum(part.width for part in row)) // max(1, len(row) - 1)))
    result = Hs(row, gap, 'top')
    if result.width > w:
        result = result.resize((w, max(1, round(result.height * w / result.width))), LZ)
    return result


def character_name(name, width, scale):
    maximum, minimum = int(92 * scale), round(52 * scale)
    size = max(maximum, minimum)
    while size > minimum and F(size).getlength(name) + 4 > width:
        size -= 1
    if F(size).getlength(name) + 4 <= width:
        return T(name, size, TXT)
    base, separator, variant = name.partition(' • ')
    if separator and all(F(size).getlength(line) + 4 <= width for line in (base + ' •', variant)):
        lines = [base + ' •', variant]
    else:
        lines, current = [], ''
        for word in name.split():
            candidate = f'{current} {word}'.strip()
            if F(size).getlength(candidate) + 4 <= width:
                current = candidate
                continue
            if current:
                lines.append(current)
                current = ''
            for letter in word:
                candidate = current + letter
                if current and F(size).getlength(candidate) + 4 > width:
                    lines.append(current)
                    current = ''
                current += letter
        if current:
            lines.append(current)
    return V([T(line, size, TXT) for line in lines], max(2, int(3 * scale)), 'center', width)

def rating_rows(ratings: list[BuildRating], width, scale):
    if not ratings:
        return None
    groups: dict[tuple[str, str | None], list[BuildRating]] = {}
    for rating in ratings:
        groups.setdefault((rating.role, rating.condition), []).append(rating)
    gap = int(10 * scale)
    if len(groups) == 1 and ratings[0].condition is None:
        return flow([chip_rating(rating, scale) for rating in ratings], width, gap, gap, 'center')
    label_size, condition_size = max(14, 17 * scale), max(12, 15 * scale)
    label_width = min(int(width * .28), max(
        max(T(role or 'Rating', label_size, GOLD).width, T(condition or '', condition_size, MUT).width)
        for role, condition in groups
    ))
    badge_width = width - label_width - gap
    modes = {'moc': 0, 'pf': 1, 'as': 2, 'anomaly': 3}
    rows = []
    for (role, condition), group in groups.items():
        label = V([
            wrapt(role or 'Rating', label_size, GOLD, label_width, max(1, len(role.split()))),
            wrapt(condition, condition_size, MUT, label_width, max(1, len(condition.split()))) if condition else None,
        ], max(1, int(2 * scale)), 'left', label_width)
        badges = flow([
            chip_rating(rating, scale) for rating in sorted(group, key=lambda item: modes.get(item.mode.casefold(), 4))
        ], badge_width, gap, gap, 'center')
        rows.append(Hs([label, badges], gap))
    return V(rows, max(4, int(8 * scale)), 'center', width)

def s_info(D: CharacterBuild, w, s, acc, lim=3):
    c = D.character
    el = c.element
    ec = ELEM.get(el, acc)
    def sp(height):
        return Image.new('RGBA', (1, int(height * s)))
    name = character_name(c.name, w - int(20 * s), s)
    stars = Hs([gly('star', 28 * s, GOLD) for _ in range(c.rarity or 0)], 4)
    badges = Hs([gly(el.lower(), 30 * s, ec), T(el, 24 * s, ec), Image.new('RGBA', (int(18 * s), 1)), gly(c.path.lower(), 28 * s, GOLD), T(c.path, 24 * s, GOLD)], 7)
    rat = rating_rows(D.review_ratings, w - int(20 * s), s)
    cw = int(205 * s)
    cells = [V([Hs([ico(k + '.png', 32 * s, None, True), T(lab, 17 * s, MUT), T(f'{getattr(D.stats, key):,}' if getattr(D.stats, key) is not None else '—', 32 * s, TXT)], 8)], 0, 'left', cw) for k, lab, key in (('hp', 'HP', 'hp'), ('atk', 'ATK', 'atk'), ('def', 'DEF', 'defence'), ('spd', 'SPD', 'speed'))]
    grid = V([Hs(cells[:2], int(10 * s)), Hs(cells[2:], int(10 * s))], 8 * s, 'center')
    traces = s_tracepriority(D, w, s, acc)
    return V([name, sp(2), stars, sp(6), badges, sp(8), rat, sp(14), T('BASE STATS  LV.80', 16 * s, MUT), sp(2), grid, sp(12), T('TRACE PRIORITY', 16 * s, GOLD), sp(2), traces], 0, 'center', w)

def chip_rating(r: BuildRating, s):
    c = tiercol(r.tier)
    t = Hs([T(r.mode, 17 * s, MUT), T(r.tier, 28 * s, c)], 6)
    im = Image.new('RGBA', (t.width + 24, t.height + 10), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, im.width - 1, im.height - 1], 9, fill=tuple(c) + (30,), outline=tuple(c) + (150,), width=1)
    put(im, t, 12, 5)
    return im

def panel(title, g, content, w, h, acc, k=1.0):
    pad, th = (int(18 * k), int(46 * k) if title else 0)
    base = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    c = int(16 * k)
    f = Image.new('RGBA', (w, h), PANEL + (212,))
    f.putalpha(ImageChops.multiply(f.split()[3], cham(w, h, c)))
    base.alpha_composite(f)
    b = Image.new('RGBA', (w, h), GOLD + (125,))
    b.putalpha(ImageChops.multiply(b.split()[3], cham(w, h, c, outline=2)))
    base.alpha_composite(b)
    d = ImageDraw.Draw(base)
    if title:
        x = pad + 4
        sz = int(30 * k)
        if g and Path(g).is_file():
            gi = Image.open(g).convert('RGBA')
            gi = gi.crop(gi.getbbox())
            sc = sz / max(gi.size)
            gi = gi.resize((int(gi.width * sc), int(gi.height * sc)), LZ)
        else:
            gi = gly(g, 24 * k, GOLD) if g else None
        if gi:
            put(base, gi, x, pad + (sz - gi.height) // 2)
            x += gi.width + 12
        t = T(title.upper(), 27 * k, GOLD)
        put(base, t, x, pad - 3)
        lx = x + t.width + 14
        ry = pad + int(14 * k)
        r = int(4 * k)
        d.line([(lx + r, ry), (w - pad - r, ry)], fill=GOLD + (95,), width=2)
        for xx in (lx + r, w - pad - r):
            d.polygon([(xx, ry - r), (xx + r, ry), (xx, ry + r), (xx - r, ry)], fill=GOLD + (215,))
    top = th + pad // 2
    extra = max(0, h - top - content.height - pad)
    put(base, content, pad, top + extra // 2)
    return base
LADDER = [1.6, 1.5, 1.45, 1.35, 1.25, 1.15, 1.06, 1.0, 0.94, 0.88, 0.82, 0.76, 0.7, 0.64, 0.58]

def _cs(D: CharacterBuild, spec, w, acc, k, s, lim):
    pad = int(18 * k)
    return [c for c in [('Top Teams' if fn is s_teams and not D.editorial_teams else t, g, fn(D, w - 2 * pad, s * k, acc, lim)) for t, g, fn in spec] if c[2] is not None]

def _tot(cs, k, gap):
    pad, th = (int(18 * k), int(46 * k))
    return sum(c[2].height + th + pad // 2 + pad for c in cs) + gap * (len(cs) - 1)

def build_col(D: CharacterBuild, spec, w, h, acc, k, gap, s, lim):
    pad, th = (int(18 * k), int(46 * k))
    cs = _cs(D, spec, w, acc, k, s, lim)
    tot = _tot(cs, k, gap)
    if not cs:
        return Image.new('RGBA', (w, h), (0, 0, 0, 0))
    ex = max(0, h - tot) // len(cs)
    col = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    y = 0
    for t, g, c in cs:
        ph = c.height + th + pad // 2 + pad + ex
        put(col, panel(t, g, c, w, ph, acc, k), 0, y)
        y += ph + gap
    return col

def bgimg(W, H, col, cx, cy, art):
    y = np.linspace(0, 1, H)[:, None, None]
    base = (np.array([8, 10, 22]) * (1 - y) + np.array([19, 12, 38]) * y) * np.ones((1, W, 1))
    xx = np.linspace(0, 1, W)[None, :]
    yy = np.linspace(0, 1, H)[:, None]
    r = np.sqrt(((xx - cx) * W / H) ** 2 + (yy - cy) ** 2)
    base = base + (np.clip(1 - r * 1.4, 0, 1) ** 2)[..., None] * np.array(col) * 0.28
    im = Image.fromarray(np.clip(base, 0, 255).astype('uint8')).convert('RGBA')
    if art is not None:
        a = art.copy()
        sc = max(W / a.width, H / a.height) * 1.1
        a = a.resize((int(a.width * sc), int(a.height * sc)), LZ)
        a = a.filter(ImageFilter.GaussianBlur(26))
        a.putalpha(a.split()[3].point(lambda v: int(v * 0.22)))
        put(im, a, int(cx * W - a.width / 2), int(cy * H - a.height / 2))
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for rr in (0.3, 0.44):
        rx = int(rr * W)
        ry = int(rr * W * 0.55)
        d.ellipse([cx * W - rx, cy * H - ry, cx * W + rx, cy * H + ry], outline=GOLD + (22,), width=2)
    for k in range(-H, W, 46):
        d.line([(k, H), (k + H, 0)], fill=(255, 255, 255, 5), width=1)
    im.alpha_composite(ov)
    return im

def hero(D: CharacterBuild, w, h, fx=0.5, fy=0.5, fade=('l', 'r', 'b'), *, lift=0.2):
    a = _ASSET_STORE.get().image(D.character.drawcard, required=True)
    a = a.crop((int(0.1 * a.width), int(0.03 * a.height), int(0.96 * a.width), int(0.99 * a.height)))
    sc = max(w / a.width, h / a.height)
    a = a.resize((int(a.width * sc) + 1, int(a.height * sc) + 1), LZ)
    x = int((a.width - w) * fx)
    y = int((a.height - h) * fy) + round(h * lift)
    a = a.crop((x, y, x + w, y + h))
    m = np.ones((h, w), 'float32')
    fw, fh = (int(w * 0.18), int(h * 0.22))
    for e in fade:
        if e == 'l':
            m[:, :fw] *= np.linspace(0, 1, fw)[None, :]
        if e == 'r':
            m[:, -fw:] *= np.linspace(1, 0, fw)[None, :]
        if e == 'b':
            m[-fh:, :] *= np.linspace(1, 0, fh)[:, None]
        if e == 't':
            m[:fh, :] *= np.linspace(0, 1, fh)[:, None]
    a.putalpha(ImageChops.multiply(a.split()[3], Image.fromarray((m * 255).astype('uint8'))))
    return a

def frame(D: CharacterBuild, W, H, k, art_cx, *, title='Concise Build Guide'):
    acc = ELEM.get(D.character.element, (185, 130, 255))
    art = _ASSET_STORE.get().image(D.character.drawcard, required=True)
    cv = bgimg(W, H, acc, art_cx, 0.45, art)
    d = ImageDraw.Draw(cv)
    m = int(28 * k)
    t = T(f'HONKAI: STAR RAIL   |   {title}', 21 * k, GOLD)
    put(cv, t, m, int(14 * k))
    pv = f'Patch {D.nanoka.version}' if D.nanoka else ''
    t2 = T(pv, 21 * k, MUT)
    put(cv, t2, W - m - t2.width, int(14 * k))
    fy = H - int(46 * k)
    d.line([(m, fy), (W - m, fy)], fill=GOLD + (110,), width=2)
    footer_left = T(f'prydwen.gg   |   Updated {(D.source_meta.last_updated if D.source_meta and D.source_meta.last_updated else str(D.source.updated_on or 'Not stated'))}', 21 * k, MUT)
    put(cv, footer_left, m, fy + int(8 * k))
    r = T('© @March7thxbot', 21 * k, GOLD)
    put(cv, r, W - m - r.width, fy + int(8 * k))
    return (cv, acc, m, int(52 * k), fy - int(14 * k))
SLOT = {'Body': 'relic_body.webp', 'Feet': 'relic_feet.webp', 'Planar Sphere': 'relic_sphere.webp', 'Link Rope': 'relic_rope.webp'}

def vline(h, w=10, a=110):
    w = max(w, 10)
    im = Image.new('RGBA', (w, max(h, 14)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, r, H = (w // 2, 4, max(h, 14))
    d.line([(cx, r), (cx, H - r - 1)], fill=GOLD + (a,), width=2)
    for y in (r, H - r - 1):
        d.polygon([(cx, y - r), (cx + r, y), (cx, y + r), (cx - r, y)], fill=GOLD + (215,))
    return im

def subhead(txt, w, s):
    t = T(txt.upper(), 19 * s, GOLD)
    im = Image.new('RGBA', (w, t.height), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = 3
    y = t.height // 2
    put(im, t, (w - t.width) // 2, 0)
    for x0, x1 in ((r, (w - t.width) // 2 - 12), ((w + t.width) // 2 + 12, w - r - 1)):
        if x1 > x0 + 8:
            d.line([(x0, y), (x1, y)], fill=GOLD + (95,), width=2)
            for x in (x0, x1):
                d.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], fill=GOLD + (215,))
    return im

def asset(a: AssetRef | None, sz=None, trim=False):
    im = _ASSET_STORE.get().image(a)
    if im is None:
        return None
    if trim and im.getbbox():
        im = im.crop(im.getbbox())
    if sz:
        sc = sz / max(im.size) if not trim else sz / im.height
        im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), LZ)
    return im

def spread(gs, w, s, lh):
    mg, rows, cur, cw = (int(30 * s), [], [], 0)
    for g in gs:
        add = g.width + (mg if cur else 0)
        if cur and cw + add > w:
            rows.append(cur)
            cur, cw, add = ([], 0, g.width)
        cur.append(g)
        cw += add
    rows.append(cur)
    out = []
    sh = int(64 * s)
    for r in rows:
        gap = (w - sum(g.width for g in r)) / (len(r) + 1)
        im = Image.new('RGBA', (w, max(g.height for g in r)), (0, 0, 0, 0))
        x = gap
        for i, g in enumerate(r):
            put(im, g, int(x), 0)
            if i < len(r) - 1:
                put(im, vline(sh, 10), int(x + g.width + gap / 2 - 5), max(0, lh + 3 + int(30 * s * CHARACTER_ICON_SCALE) - sh // 2))
            x += g.width + gap
        out.append(im)
    return V(out, 6 * s, 'left', w)

def s_stats(D: CharacterBuild, w, s, acc, lim=3):
    M, st = (D.main_stats, D.substat_priority.steps)
    if not M and (not st):
        return None
    dw = int(26 * s)
    lw = int((w - dw) * 0.55)
    rw = w - dw - lw
    gx = int(8 * s)
    cw = (lw - gx) // 2
    cells = []
    for m in M:
        names = []
        for i, v in enumerate(m.values):
            names.append(T(v, 18 * s, TXT))
            if i < len(m.operators):
                names.append(op(m.operators[i], 21 * s))
        cells.append(V([ico(SLOT.get(m.slot, ''), 38 * s, None, trim=True), flow(names, cw, int(4 * s), int(2 * s), 'center')], 4, 'center', cw))
    left = V([T('MAIN STATS', 19 * s, GOLD), flow(cells, lw, gx, int(10 * s))], 8, 'center', lw)
    ops = D.substat_priority.operators
    groups = [[st[0]]] if st else []
    for i, x in enumerate(st[1:]):
        if i < len(ops) and ops[i] == '=':
            groups[-1].append(x)
        else:
            groups.append([x])
    rows = []
    for gi, g in enumerate(groups, 1):
        it = [T(f'{gi}.', 19 * s, GOLD)]
        for j, x in enumerate(g):
            if j:
                it.append(op('=', 22 * s))
            it.append(Hs([stat_ico(x.label, 24 * s, None), T(x.label, 19 * s, TXT)], 5))
        rows.append(flow(it, rw, int(6 * s), int(3 * s)))
    right = V([T('SUB-STATS', 19 * s, GOLD), V(rows, 7 * s)], 8, 'left', rw)
    note = (D.substat_priority.notes or [''])[0]
    top = Hs([left, vline(max(left.height, right.height), dw), right], 0, 'top')
    return V([top, wrapt(note, 15 * s, MUT, w, 3) if note and s >= 0.85 else None], 8 * s)

def s_goalsbonus(D: CharacterBuild, w, s, acc, lim=3):
    G, B = (D.stat_targets, D.trace_bonuses)
    if not G and (not B):
        return None
    if not B:
        return s_goals(D, w, s, acc, lim)
    dw = int(26 * s)
    lw = int((w - dw) * 0.75)
    rw = w - dw - lw
    gx = int(8 * s)
    cw = (lw - gx * 2) // 3
    cells = [V([Hs([stat_ico(g.stat, 24 * s, None), T(g.stat.upper(), max(14, 16 * s), MUT)], 5), wrapt(g.target, 25 * s, TXT, cw - 4, max(1, len(g.target.split())))], 2, 'left', cw) for g in G]
    left = V([subhead('Stat Goals', lw, s), flow(cells, lw, gx, int(8 * s))], 8, 'center', lw)
    rows = [Hs([stat_ico(b.stat, 26 * s, None), V([T(b.value, 22 * s, TXT), T(b.stat, max(13, 15 * s), MUT)], 0)], 7) for b in B]
    right = V([subhead('Trace Bonus', rw, s), V(rows, 6 * s, 'left')], 8, 'center', rw)
    return Hs([left, vline(max(left.height, right.height), dw), right], 0, 'top')

def material_icon(reference: AssetRef | None, size, acc):
    gradient = np.linspace(0, 1, size)[:, None, None]
    colors = np.array((32, 43, 63)) * (1 - gradient) + np.array((67, 92, 119)) * gradient
    image = Image.fromarray(np.broadcast_to(colors, (size, size, 3)).astype('uint8')).convert('RGBA')
    cut = max(5, size // 11)
    draw = ImageDraw.Draw(image)
    draw.polygon([(0, 0), (size - 1, 0), (0, size - 1)], fill=(57, 75, 98, 255))
    icon = asset(reference)
    if icon is not None:
        bounds = icon.getbbox()
        if bounds:
            icon = icon.crop(bounds)
        icon.thumbnail((int(size * .9), int(size * .9)), LZ)
    else:
        icon = gly('cogs', size * .58, TXT)
    put(image, icon, (size - icon.width) // 2, (size - icon.height) // 2)
    image.putalpha(cham(size, size, cut))
    border = Image.new('RGBA', image.size, (137, 168, 194, 230))
    border.putalpha(cham(size, size, cut, outline=max(1, size // 48)))
    put(image, border, 0, 0)
    ImageDraw.Draw(image).line([(cut, size - 3), (size - cut - 2, size - 3)], fill=tuple(acc) + (220,), width=max(2, size // 30))
    return image

def material_quantity(quantity, text):
    if quantity is None:
        return f'x{text}'
    for divisor, suffix in ((1_000_000, 'M'), (1_000, 'K')):
        if quantity >= divisor:
            return f'x{quantity / divisor:.1f}'.rstrip('0').rstrip('.') + suffix
    return f'x{quantity:,}'

def s_mats(D: CharacterBuild, w, s, acc, lim=3):
    materials = combined_materials(D)
    if not materials:
        return None
    cols = min(5, len(materials))
    gx = int(10 * s)
    cw = (w - gx * (cols - 1)) // cols
    size = max(12, min(int(102 * s), cw - int(6 * s)))
    cells = []
    for material in materials:
        icon = material_icon(material.icon, size, acc)
        quantity = material_quantity(material.quantity, material.quantity_text)
        label = wrapt(quantity, max(18, 22 * s), TXT, cw, 2, 'center')
        label.thumbnail((cw, label.height), LZ)
        cells.append(V([icon, label], max(3, int(4 * s)), 'center', cw))
    return flow(cells, w, gx, int(10 * s), 'center')

def fit_cols(D: CharacterBuild, specs, ws, h, acc, k, gap, thr=0.55):
    for lim in (3, 2, 1):
        ss = [next((x for x in LADDER if _tot(_cs(D, sp, w, acc, k, x, lim), k, gap) <= h), None) for sp, w in zip(specs, ws, strict=False)]
        if all(scale is not None and scale >= thr for scale in ss):
            return [build_col(D, sp, w, h, acc, k, gap, min(ss), lim) for sp, w in zip(specs, ws, strict=False)]
    raise ValueError('Guide sections do not fit the available card height')
SPEC_L = [('Light Cones', 'lightcone', s_lc), ('Teams', TITLE_ICONS['teams'], s_teams), ('Synergies', 'character', s_syn)]
SPEC_R = [('Relics & Planar', TITLE_ICONS['relics'], s_relics), ('Relic Stats', TITLE_ICONS['relics'], s_stats), ('Stat Goals & Trace Bonus', 'embers', s_goalsbonus), ('Ascension & Trace Materials', TITLE_ICONS['key'], s_mats)]

def _render_guide(D: CharacterBuild, H=1200):
    W, k, gap = (1920, 1.0, 12)
    cv, acc, m, top, bot = frame(D, W, H, k, 0.5)
    h = bot - top
    wl, wc = (640, 500)
    wr = W - 2 * m - wl - wc - 40
    cx = m + wl + 20
    put(cv, hero(D, wc, h, 0.5, 0.5, ('l', 'r', 'b')), cx, top)
    info = s_info(D, wc, 0.92, acc)
    iy = bot - info.height - 6
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(ov).ellipse([cx - 60, iy - 90, cx + wc + 60, bot + 90], fill=(7, 8, 20, 225))
    cv.alpha_composite(ov.filter(ImageFilter.GaussianBlur(55)))
    put(cv, info, cx, iy)
    L, R_ = fit_cols(D, [SPEC_L, SPEC_R], [wl, wr], h, acc, k, gap)
    put(cv, L, m, top)
    put(cv, R_, W - m - wr, top)
    return cv


def render_guide(build: CharacterBuild, H: int = 1200, *, assets: AssetStore | None = None) -> Image.Image:
    """Render a typed Prydwen build with the approved guide geometry."""
    if not isinstance(build, CharacterBuild):
        raise TypeError('build must be a prydwen CharacterBuild model')
    if isinstance(H, bool) or not isinstance(H, int) or H < 1080:
        raise ValueError('height must be an integer of at least 1080 pixels')
    token = _ASSET_STORE.set(assets or AssetStore())
    try:
        return _render_guide(build, H)
    finally:
        _ASSET_STORE.reset(token)


layout_A = render_guide

