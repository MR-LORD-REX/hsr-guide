"""Standalone metadata contracts for the four character card kinds."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CardKind = Literal["guide", "materials", "analytics", "detailed"]
CARD_KINDS: tuple[CardKind, ...] = ("guide", "materials", "analytics", "detailed")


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
    model_config = ConfigDict(extra="forbid")

    identifier: str
    name: str
    slug: str
    official_id: int | None = None
    images: dict[CardKind, BuildCardImage] = Field(default_factory=dict)


class BuildMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_version: str = "1.0.0"
    updated_at: datetime
    characters: list[BuildCharacter] = Field(default_factory=list)

