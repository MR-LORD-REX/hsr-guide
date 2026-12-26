"""Publish a static Star Rail archive from typed source and image metadata."""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
from pathlib import Path
from urllib.parse import quote, urlparse

from hsr_guide.data import PACKAGE_ASSETS, ReferenceData, atomic_bytes, load_model
from hsr_guide.model import BuildCardImage, BuildMetadata, TierListImage, TierListMetadata

from . import ARCHIVE_ROOT

REPOSITORY = "https://github.com/MR-LORD-REX/hsr-guide"
SDK_ALIASES = Path(__file__).resolve().parents[2] / "src" / "hsr_guides" / "assets" / "aliases.json"
MODE_NAMES = {"MOC": "Memory of Chaos", "PF": "Pure Fiction", "AS": "Apocalyptic Shadow"}


def site_url() -> str:
    value = os.getenv("SITE_URL", "").strip() or "https://mr-lord-rex.github.io/hsr-guide/"
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.query or parsed.fragment:
        raise ValueError("SITE_URL must be an absolute HTTP(S) URL without a query or fragment")
    return value.rstrip("/") + "/"


def write_text(path: Path, text: str) -> None:
    atomic_bytes(path, text.encode("utf-8"))


def raw_card_url(image: BuildCardImage | TierListImage) -> str:
    if image.raw_git_url:
        return image.raw_git_url
    repository = REPOSITORY.removeprefix("https://github.com/")
    return f"https://raw.githubusercontent.com/{repository}/main/{quote(image.path, safe='/')}"


def page(title: str, description: str, content: str, canonical: str) -> str:
    escape = html.escape
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · HSR Guide</title><meta name="description" content="{escape(description, quote=True)}">
<meta name="theme-color" content="#10121e"><link rel="canonical" href="{escape(canonical, quote=True)}">
<link rel="icon" href="../../favicon.svg"><link rel="stylesheet" href="../../styles.css">
<script src="../../downloads.js" defer></script></head>
<body class="detail-page"><a class="back-link" href="../../index.html">← Return to the archive</a>
<main class="detail-content"><p class="eyebrow">ASTRAL ARCHIVE / HSR GUIDE</p><h1>{escape(title)}</h1>
<p class="lede">{escape(description)}</p>{content}</main>
<footer>Independent fan project. Game artwork © HoYoverse. Build data from Prydwen.</footer></body></html>'''


def build_gallery(root: Path, stage: Path | None = None) -> dict:
    root = root.resolve()
    docs = root / "docs"
    if stage is not None:
        stage = stage.resolve()
        if stage == root or stage == docs or root.is_relative_to(stage):
            raise ValueError("Stage must be a separate output directory")
    shutil.copytree(root / "site", docs, dirs_exist_ok=True)
    for directory in ("fonts", "elements", "paths"):
        shutil.copytree(PACKAGE_ASSETS / directory, docs / "assets" / directory, dirs_exist_ok=True)
    metadata = load_model(root / "outputs/builds/metadata.json", BuildMetadata)
    reference = ReferenceData(root)
    characters = []
    urls = [site_url()]
    for record in sorted(metadata.characters, key=lambda item: item.name.casefold()):
        if "guide" not in record.images:
            continue
        build = reference.build(record.slug)
        character = build.character
        image = record.images["guide"]
        source = root / image.path
        if not source.is_file():
            raise FileNotFoundError(source)
        destination = raw_card_url(image)
        cards = {}
        for kind, card in record.images.items():
            if not (root / card.path).is_file():
                raise FileNotFoundError(root / card.path)
            cards[kind] = {
                "image": raw_card_url(card), "width": card.width, "height": card.height,
                "updated_at": card.rendered_at.isoformat(),
            }
        portrait = character.icon or character.round_icon or character.drawcard
        entry = {
            "name": record.name, "slug": record.slug, "rarity": character.rarity,
            "element": character.element, "path": character.path,
            "portrait": str(portrait.source_url) if portrait else None,
            "splash": str(character.drawcard.source_url) if character.drawcard else None,
            "image": destination, "page": f"characters/{record.slug}/",
            "source": str(character.source_url), "updated_at": image.rendered_at.isoformat(),
            "source_updated": str(character.last_updated or build.source.updated_on or "") or None,
            "width": image.width, "height": image.height, "cards": cards,
        }
        characters.append(entry)
        description = f"{character.rarity or '★'}-star {character.element or ''} / {character.path or ''}. Light cones, relics, stat goals and teams in one concise guide."
        content = f'''<div class="detail-actions"><a class="button primary" href="{html.escape(destination, quote=True)}" download="{record.slug}-guide.png">Download guide ↓</a>
<a class="button" href="{html.escape(str(character.source_url), quote=True)}" target="_blank" rel="noopener">Read Prydwen ↗</a></div>
<a href="{html.escape(destination, quote=True)}"><img class="full-card" src="{html.escape(destination, quote=True)}" alt="{html.escape(record.name, quote=True)} concise build guide" width="{image.width}" height="{image.height}"></a>
<p class="fine-print">Rendered {image.rendered_at.strftime('%d %b %Y')} · Guide card 01 / 03.</p>'''
        canonical = site_url() + entry["page"]
        for kind, label, card_description in (("analytics", "Analytics", "usage analytics"), ("teams", "Teams", "endgame teams")):
            if kind not in record.images:
                continue
            card = record.images[kind]
            card_url = html.escape(raw_card_url(card), quote=True)
            content += f'''<section id="{kind}-card"><h2>{label}</h2>
<div class="detail-actions"><a class="button primary" href="{card_url}" download="{record.slug}-{kind}.png">Download {kind}</a></div>
<a href="{card_url}"><img class="full-card" src="{card_url}" alt="{html.escape(record.name, quote=True)} {card_description}" loading="lazy" width="{card.width}" height="{card.height}"></a></section>'''
        write_text(docs / entry["page"] / "index.html", page(record.name, description, content, canonical))
        urls.append(canonical)
    tiers = []
    for mode, label in MODE_NAMES.items():
        path = root / f"outputs/tierlist/{mode.lower()}/metadata.json"
        if not path.exists():
            continue
        tier = load_model(path, TierListMetadata)
        if not (root / tier.image.path).is_file():
            raise FileNotFoundError(root / tier.image.path)
        destination = raw_card_url(tier.image)
        entry = {
            "mode": mode, "name": label, "image": destination,
            "page": f"tier-lists/{mode.lower()}/", "source": tier.source_url,
            "source_updated": tier.source_updated, "updated_at": tier.updated_at.isoformat(),
            "width": tier.image.width, "height": tier.image.height,
            "placements": len(tier.placements),
        }
        tiers.append(entry)
        content = f'''<div class="detail-actions"><a class="button primary" href="{html.escape(destination, quote=True)}" download="{mode.lower()}-tierlist.png">Download tier list ↓</a>
<a class="button" href="{html.escape(tier.source_url, quote=True)}" target="_blank" rel="noopener">Methodology on Prydwen ↗</a></div>
<img class="full-card" src="{html.escape(destination, quote=True)}" alt="{label} tier list" width="{tier.image.width}" height="{tier.image.height}">'''
        canonical = site_url() + entry["page"]
        write_text(docs / entry["page"] / "index.html", page(label, "Role-based Star Rail character rankings from Prydwen.", content, canonical))
        urls.append(canonical)
    catalog = {"updated_at": metadata.updated_at.isoformat(), "repository": REPOSITORY,
               "characters": characters, "tier_lists": tiers}
    write_text(docs / "catalog.json", json.dumps(catalog, indent=2, ensure_ascii=False) + "\n")
    links = "".join(f'<a href="{html.escape(item["page"], quote=True)}">{html.escape(item["name"])}</a>' for item in characters)
    index_path = docs / "index.html"
    index = index_path.read_text(encoding="utf-8").replace("<!-- CHARACTER_LINKS -->", links)
    index = index.replace("<!-- CANONICAL -->", f'<link rel="canonical" href="{html.escape(site_url(), quote=True)}">')
    write_text(index_path, index)
    write_text(docs / "sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{html.escape(url)}</loc></url>" for url in urls) + "</urlset>\n")
    write_text(docs / "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {site_url()}sitemap.xml\n")
    write_text(docs / ".nojekyll", "")
    aliases = SDK_ALIASES
    if aliases.is_file():
        write_text(root / "assets" / "aliases.json", aliases.read_text(encoding="utf-8"))
    if stage is not None:
        shutil.copytree(docs, stage, dirs_exist_ok=True)
    return catalog


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ARCHIVE_ROOT)
    parser.add_argument("--stage", type=Path, help="Assemble Pages files; card images use raw GitHub URLs")
    args = parser.parse_args()
    catalog = build_gallery(args.root, args.stage)
    counts = {kind: sum(kind in character["cards"] for character in catalog["characters"])
              for kind in ("guide", "analytics", "teams")}
    print(f"Published {counts['guide']} guides, {counts['analytics']} analytics, {counts['teams']} teams "
          f"and {len(catalog['tier_lists'])} tier lists")


if __name__ == "__main__":
    main()
