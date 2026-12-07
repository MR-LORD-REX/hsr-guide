"""Publication contracts, path safety and the three-day checkpoint."""

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from hsr_guide import BuildCardImage, HSR_Guide
from hsr_guide.data import atomic_bytes, save_model
from tools.build_gallery import build_gallery, raw_card_url, site_url
from tools.refresh import is_due


async def test_site_uses_raw_urls_for_guides_tiers_and_downloads(tmp_path, build, tiers, assets, monkeypatch):
    monkeypatch.delenv("SITE_URL", raising=False)
    project = Path(__file__).resolve().parents[1]
    shutil.copytree(project / "site", tmp_path / "site")
    shutil.copytree(project / "src/hsr_guide/assets", tmp_path / "src/hsr_guide/assets")
    guide = HSR_Guide(tmp_path, assets=assets, repository="owner/repository")
    card = await guide.render_build_card(build)
    save_model(tmp_path / "data/tierlists/moc.json", tiers)
    await guide.tierlist("MOC", cached_data=True)
    stage = tmp_path / "_site"
    catalog = build_gallery(tmp_path, stage)
    character = catalog["characters"][0]
    assert character["name"] == build.character.name
    assert card.is_file()
    assert character["image"] == "https://raw.githubusercontent.com/owner/repository/main/outputs/builds/acheron/guide/guide.png"
    assert not (stage / "cards").exists()
    character_page = (stage / character["page"] / "index.html").read_text(encoding="utf-8")
    assert f'src="{character["image"]}"' in character_page
    assert f'href="{character["image"]}" download=' in character_page
    assert 'src="../../downloads.js"' in character_page
    tier = catalog["tier_lists"][0]
    assert tier["image"] == "https://raw.githubusercontent.com/owner/repository/main/outputs/tierlist/moc/tierlist.png"
    tier_page = (stage / tier["page"] / "index.html").read_text(encoding="utf-8")
    assert f'src="{tier["image"]}"' in tier_page
    assert f'href="{tier["image"]}" download=' in tier_page
    assert (stage / "downloads.js").is_file()
    assert character["splash"] == str(build.character.drawcard.source_url)
    assert (stage / character["page"] / "index.html").is_file()
    assert "<!-- CHARACTER_LINKS -->" not in (stage / "index.html").read_text(encoding="utf-8")
    assert "characters/acheron/" in (stage / "sitemap.xml").read_text(encoding="utf-8")
    assert not list((stage / "assets").rglob("*acheron*"))
    with pytest.raises(ValueError, match="separate"):
        build_gallery(tmp_path, tmp_path)


def test_raw_card_url_falls_back_to_repository_path_with_url_encoding():
    image = BuildCardImage(
        path="outputs/builds/name with spaces/guide/guide.png", sha256="a" * 64,
        source_sha256="b" * 64, rendered_at=datetime(2026, 12, 6, tzinfo=UTC), width=1920, height=1200,
    )
    assert raw_card_url(image) == "https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/outputs/builds/name%20with%20spaces/guide/guide.png"


async def test_all_cards_have_raw_previews_downloads_and_modal_choices(tmp_path, analytics_build, assets, monkeypatch):
    project = Path(__file__).resolve().parents[1]
    shutil.copytree(project / "site", tmp_path / "site")
    shutil.copytree(project / "src/hsr_guide/assets", tmp_path / "src/hsr_guide/assets")
    guide = HSR_Guide(tmp_path, assets=assets, repository="owner/repository")
    monkeypatch.setattr(assets, "prepare", AsyncMock())
    await guide.render_build_card(analytics_build)
    await guide.teams(analytics_build)
    await guide.analytics(analytics_build)
    character = build_gallery(tmp_path)["characters"][0]
    assert set(character["cards"]) == {"guide", "analytics", "teams"}
    teams = character["cards"]["teams"]
    assert teams["image"] == "https://raw.githubusercontent.com/owner/repository/main/outputs/builds/acheron/teams/teams.png"
    assert (teams["width"], teams["height"]) == (1920, 1080)
    page = (tmp_path / "docs" / character["page"] / "index.html").read_text(encoding="utf-8")
    assert f'src="{teams["image"]}"' in page
    assert f'href="{teams["image"]}" download="acheron-teams.png"' in page
    analytics = character["cards"]["analytics"]
    assert analytics["image"] == "https://raw.githubusercontent.com/owner/repository/main/outputs/builds/acheron/analytics/analytics.png"
    assert (analytics["width"], analytics["height"]) == (1920, 1080)
    assert f'src="{analytics["image"]}"' in page
    assert f'href="{analytics["image"]}" download="acheron-analytics.png"' in page
    assert 'id="analytics-card"' in page and "in development" not in page
    assert 'id="dialog-card-tabs"' in (tmp_path / "docs/index.html").read_text(encoding="utf-8")
    assert "detailed cards" not in page and "01 / 04" not in page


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
