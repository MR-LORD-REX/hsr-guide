"""Pure typed-model renderers; data and image fetching remain outside drawing."""

from __future__ import annotations

from PIL import Image
from prydwen.games.star_rail.models.builds import CharacterBuild
from prydwen.games.star_rail.models.tiers import ModeTierList

from .analytics_surface import render_analytics
from .data import AssetStore
from .surface import render_guide
from .teams_surface import render_teams
from .tier_surface import TierSurface


class BuildCardRenderer:
    """Render card one using the approved concise-guide UI."""

    def __init__(self, assets: AssetStore) -> None:
        self.assets = assets

    def render(self, build: CharacterBuild, *, height: int = 1200) -> Image.Image:
        return render_guide(build, H=height, assets=self.assets).convert("RGB")


class AnalyticsCardRenderer:
    """Render observed equipment, main-stat, and Eidolon usage from source models."""

    def __init__(self, assets: AssetStore) -> None:
        self.assets = assets

    def render(self, build: CharacterBuild, *, height: int = 1080) -> Image.Image:
        return render_analytics(build, height=height, assets=self.assets).convert("RGB")


class TeamsCardRenderer:
    """Render endgame team columns with the supplied teams-card UI."""

    def __init__(self, assets: AssetStore) -> None:
        self.assets = assets

    def render(self, build: CharacterBuild, *, height: int = 1080) -> Image.Image:
        return render_teams(build, height=height, assets=self.assets).convert("RGB")


class TierListCardRenderer:
    """Render prepared rankings with the original hsr_cards tier-list UI."""

    def __init__(self, assets: AssetStore) -> None:
        self.assets = assets

    def render(self, data: ModeTierList) -> Image.Image:
        if not isinstance(data, ModeTierList):
            raise TypeError("data must be a prydwen ModeTierList model")
        if len(data.roles) != 4:
            raise ValueError("The HSR tier-list renderer requires four role headers")
        if not data.tiers:
            raise ValueError("The tier list contains no tiers")
        images = {
            character.icon_url: self.assets.image(character.icon)
            for tier in data.tiers for role in tier.roles for character in role.characters
        }
        return TierSurface().render(data, images)

