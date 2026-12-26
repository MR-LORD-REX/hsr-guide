"""Copyable Pydantic contracts for the build index and per-character metadata."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CardKind = Literal["guide", "analytics", "teams"]
CARD_KINDS: tuple[CardKind, ...] = ("guide", "analytics", "teams")


class BuildCardImage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    raw_git_url: str | None = None
    blob_url: str | None = None
    sha256: str
    source_sha256: str
    rendered_at: datetime
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class BuildCharacter(BaseModel):
    """A build-index entry, also published as outputs/builds/<slug>/metadata.json."""

    model_config = ConfigDict(extra="forbid")

    identifier: str
    name: str
    slug: str
    official_id: int | None = None
    images: dict[CardKind, BuildCardImage] = Field(default_factory=dict)


class BuildMetadata(BaseModel):
    """The discovery document at outputs/builds/metadata.json."""

    model_config = ConfigDict(extra="forbid")

    model_version: str = "1.0.0"
    updated_at: datetime
    characters: list[BuildCharacter] = Field(default_factory=list)

