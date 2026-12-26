"""Result models returned by HSR Guides SDK calls."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from .model.builds import BuildCardImage, BuildCharacter, BuildMetadata
from .model.tierlists import (
    GameMode,
    TierListEntry,
    TierListImage,
    TierListIndex,
    TierListMetadata,
)

CardKind = Literal["guide", "analytics", "teams"]


@dataclass(frozen=True, slots=True)
class CardURL:
    """A published card image's URL and metadata."""

    character: str
    kind: CardKind
    path: str
    url: str | None
    width: int
    height: int
    sha256: str
    rendered_at: datetime


@dataclass(frozen=True, slots=True)
class CharacterGuide:
    """A character's validated metadata plus published card URLs."""

    character: BuildCharacter
    cards: dict[CardKind, BuildCardImage]
    urls: dict[CardKind, CardURL]

    def card(self, kind: CardKind) -> BuildCardImage:
        """Return the published metadata for one card kind."""
        return self.cards[kind]

    def url(self, kind: CardKind) -> str | None:
        """Return one card's raw GitHub image URL."""
        return self.cards[kind].raw_git_url


@dataclass(frozen=True, slots=True)
class TierListGuide:
    """A game mode's published tier-list image and validated metadata."""

    mode: GameMode
    entry: TierListEntry
    metadata: TierListMetadata
    image: TierListImage


__all__ = [
    "BuildCardImage", "BuildCharacter", "BuildMetadata", "CardKind", "CardURL",
    "CharacterGuide", "GameMode", "TierListEntry", "TierListGuide", "TierListImage",
    "TierListIndex", "TierListMetadata",
]
