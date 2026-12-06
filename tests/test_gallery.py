"""Publication contracts, path safety and the three-day checkpoint."""

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from hsr_guide import HSR_Guide
from hsr_guide.data import atomic_bytes
from tools.build_gallery import build_gallery, site_url
from tools.refresh import is_due


async def test_site_contains_indexable_pages_and_self_contained_cards(tmp_path, build, tiers, assets, monkeypatch):
    monkeypatch.delenv("SITE_URL", raising=False)
    project = Path(__file__).resolve().parents[1]
    shutil.copytree(project / "site", tmp_path / "site")
    shutil.copytree(project / "src/hsr_guide/assets", tmp_path / "src/hsr_guide/assets")
    guide = HSR_Guide(tmp_path, assets=assets)
    card = await guide.render_build_card(build)
    stage = tmp_path / "_site"
    catalog = build_gallery(tmp_path, stage)
    character = catalog["characters"][0]
    assert character["name"] == build.character.name
    assert (stage / character["image"]).read_bytes() == card.read_bytes()
    assert character["splash"] == str(build.character.drawcard.source_url)
    assert (stage / character["page"] / "index.html").is_file()
    assert "<!-- CHARACTER_LINKS -->" not in (stage / "index.html").read_text(encoding="utf-8")
    assert "characters/acheron/" in (stage / "sitemap.xml").read_text(encoding="utf-8")
    assert not list((stage / "assets").rglob("*acheron*"))
    with pytest.raises(ValueError, match="separate"):
        build_gallery(tmp_path, tmp_path)


def test_three_day_checkpoint_works_across_month_boundaries(tmp_path):
    now = datetime(2027, 1, 1, 3, tzinfo=UTC)
    assert is_due(tmp_path, now=now)
    path = tmp_path / "outputs/refresh-state.json"
    atomic_bytes(path, b'{"last_success_at":"2026-12-30T03:00:00+00:00"}')
    assert not is_due(tmp_path, now=now)
    assert is_due(tmp_path, now=now + timedelta(days=1))
    atomic_bytes(path, b'{"last_success_at":"invalid"}')
    assert is_due(tmp_path, now=now)


def test_site_url_rejects_query_strings(monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://example.com/hsr/?query=1")
    with pytest.raises(ValueError, match="SITE_URL"):
        site_url()
