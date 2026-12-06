"""Standalone consumer metadata preserving role-specific tier placements."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .builds import BuildCardImage

GameMode = Literal["MOC", "PF", "AS"]


class TierListPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group: str
    tier: str
    role: str
    identifier: str
    name: str
    official_id: int | None = None
    eidolon: str = ""
    tags: list[str] = Field(default_factory=list)
    marks: list[str] = Field(default_factory=list)


class TierListMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_version: str = "1.0.0"
    updated_at: datetime
    mode: GameMode
    source_url: str
    source_fetched_at: datetime
    source_updated: str | None = None
    source_sha256: str
    roles: list[str]
    tiers: list[str]
    placements: list[TierListPlacement] = Field(default_factory=list)
    image: BuildCardImage

