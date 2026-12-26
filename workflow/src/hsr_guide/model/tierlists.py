"""Copyable Pydantic contracts for the tier-list index and per-mode metadata."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

GameMode = Literal["MOC", "PF", "AS"]


class TierListImage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    raw_git_url: str | None = None
    blob_url: str | None = None
    sha256: str
    source_sha256: str
    rendered_at: datetime
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class TierListEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: GameMode
    name: str
    metadata_path: str
    metadata_raw_git_url: str | None = None
    metadata_blob_url: str | None = None
    image: TierListImage


class TierListIndex(BaseModel):
    """The discovery document at outputs/tierlist/metadata.json."""

    model_config = ConfigDict(extra="forbid")

    model_version: str = "1.0.0"
    updated_at: datetime
    tierlists: list[TierListEntry] = Field(default_factory=list)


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
    """One mode's image, source revision, and role-specific placements."""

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
    image: TierListImage

