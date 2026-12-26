"""Small typed guide and tier fixtures independent of live source caches."""

from datetime import UTC, datetime
from pathlib import PurePosixPath

import pytest
from PIL import Image
from prydwen.core.models import SourceInfo
from prydwen.games.star_rail.models.builds import (
    CharacterBuild,
    LightConeRecommendation,
    RelicRecommendation,
    RelicWeightGroup,
    TeamMode,
    TeamVariant,
)
from prydwen.games.star_rail.models.common import AssetRef, CharacterIdentity, CharacterStats
from prydwen.games.star_rail.models.sections import (
    CharacterAnalytics,
    EidolonUsage,
    EquipmentUsage,
    EquipmentUsagePart,
    GuideEntity,
    MaterialGroup,
    MaterialRequirement,
    ObservedValue,
    SlotUsage,
    StatUsage,
)
from prydwen.games.star_rail.models.tiers import (
    ModeTierList,
    RoleHeader,
    Tier,
    TierCharacter,
    TierGroup,
    TierRole,
)

from hsr_guide import AssetStore, ImageCache
from hsr_guide.data import render_assets


def asset(url_path: str) -> AssetRef:
    return AssetRef(
        ref="prydwen:cdn.prydwen.gg/" + url_path,
        provider="prydwen", relative_path="prydwen/cdn.prydwen.gg/" + url_path,
        local_name=PurePosixPath(url_path).name, source_url="https://cdn.prydwen.gg/" + url_path,
    )


@pytest.fixture
def materials_build(build) -> CharacterBuild:
    groups = [
        ("Ascension Materials", [("Credit", 308000), ("Component", 15), ("Valve", 15), ("Ascension", 65), ("Engine", 15)]),
        ("Trace Materials", [("Credit", 3000000), ("Tracks", 8), ("Spirit", 18), ("Essence", 69), ("Incinerator", 139), ("Boss", 12), ("Component", 41), ("Valve", 56), ("Engine", 58)]),
    ]
    materials = [MaterialGroup(title=title, materials=[
        MaterialRequirement(name=name, quantity=quantity, quantity_text=f"{quantity:,}", icon=build.character.drawcard)
        for name, quantity in entries
    ]) for title, entries in groups]
    return build.model_copy(update={"profile": build.profile.model_copy(update={"materials": materials})})


@pytest.fixture
def build() -> CharacterBuild:
    source = SourceInfo(
        url="https://www.prydwen.gg/star-rail/characters/acheron",
        fetched_at=datetime(2026, 12, 5, tzinfo=UTC), updated_on="2026-11-28", content_sha256="a" * 64,
    )
    return CharacterBuild(
        source=source, generated_at=source.fetched_at,
        character=CharacterIdentity(
            name="Acheron", slug="acheron", element="Lightning", path="Nihility", rarity=5,
            source_url=source.url, nanoka_id=1308, drawcard=asset("characters/acheron.webp"),
        ),
        stats=CharacterStats(hp=1125, atk=698, defence=436, speed=101),
        light_cones=[LightConeRecommendation(
            name="Along the Passing Shore", rarity=5, superimposition=1, score_text="100%", weight="best",
            asset=asset("light-cones/shore.webp"),
        )],
        relic_sets=[RelicWeightGroup(
            heading="Best", slot=slot, weight="best", recommendations=[RelicRecommendation(
                name=name, pieces=pieces, slot=slot, score_text="100%", weight="best", asset=asset(url),
            )],
        ) for slot, name, pieces, url in (
            ("cavern", "Pioneer Diver of Dead Waters", 4, "relics/pioneer.webp"),
            ("planar", "Izumo Gensei and Takama Divine Realm", 2, "relics/izumo.webp"),
        )],
    )


@pytest.fixture
def analytics_build(build: CharacterBuild) -> CharacterBuild:
    modes = []
    for key, label in reversed((("moc", "MoC"), ("pf", "PF"), ("as", "AS"), ("anomaly", "Anomaly"))):
        modes.append(TeamMode(mode=key, label=label, variants=[
            TeamVariant(
                rank=20, characters=["Unused Team"],
                character_assets=[asset(f"teams/{key}/unused.webp")],
            ),
            TeamVariant(
                rank=2, characters=[f"{label} Damage", "Second Damage", "Team Support", "Team Sustain"],
                character_assets=[asset(f"teams/{key}/selected-{index}.webp") for index in range(4)],
            ),
            TeamVariant(
                characters=["Unranked Team"],
                character_assets=[asset(f"teams/{key}/unranked.webp")],
            ),
        ]))
    return build.model_copy(update={"teams": modes})


@pytest.fixture
def usage_build(build: CharacterBuild) -> CharacterBuild:
    def equipment(key, count):
        return [EquipmentUsage(items=[EquipmentUsagePart(
            item=GuideEntity(name=f"{key} option {index}", icon=asset(f"usage/{key}-{index}.webp")), pieces=4,
        )], usage=ObservedValue(display=f"{90 - index * 10}%", value=90 - index * 10, unit="percent"))
                for index in range(count)]

    analytics = CharacterAnalytics(
        available=True, sample_size=12345,
        light_cones=equipment("cone", 8), relic_sets=equipment("relic", 6), planar_sets=equipment("planar", 6),
        main_stats=[SlotUsage(slot=slot, icon=asset(f"usage/slot-{index}.webp"), stats=[
            StatUsage(stat=name, icon=asset(f"usage/stat-{stat_index}.webp"),
                      usage=ObservedValue(display=f"{90 - stat_index * 40}%", value=90 - stat_index * 40))
            for stat_index, name in enumerate(("CRIT DMG", "CRIT Rate", "ATK%"))
        ]) for index, slot in enumerate(("Body", "Feet", "Planar Sphere", "Link Rope"))],
        eidolons=[EidolonUsage(level=level, icon=asset(f"usage/eidolon-{level}.webp"),
                              usage=ObservedValue(display=f"{70 - level * 10}%", value=70 - level * 10))
                  for level in range(7)],
    )
    return build.model_copy(update={"analytics": analytics})


@pytest.fixture
def tiers(build: CharacterBuild) -> ModeTierList:
    headers = [RoleHeader(key=key, name=name) for key, name in (
        ("dps", "DPS"), ("debuffer", "Debuffer"), ("support", "Support"), ("sustain", "Sustain"),
    )]
    character = TierCharacter(
        name=build.character.name, slug=build.character.slug, element="Lightning", path="Nihility", rarity=5,
        source_url=build.character.source_url, nanoka_id=1308, icon=build.character.drawcard,
        eidolon="E2", tags=["Buff", "SP-Unfriendly"], marks=["new", "up", "watchlist"],
    )
    return ModeTierList(
        source=build.source, mode="MOC", mode_key="moc", updated="November 28, 2026", roles=headers,
        groups=[TierGroup(key="apex", name="Apex", tiers=[
            Tier(name="T0", key="t0", roles=[TierRole(
                key=header.key, name=header.name, characters=[character] if header.key in {"dps", "support"} else [],
            ) for header in headers]),
            Tier(name="T1", key="t1", roles=[TierRole(key=header.key, name=header.name) for header in headers]),
        ])],
    )


@pytest.fixture
def assets(tmp_path, build: CharacterBuild) -> AssetStore:
    store = AssetStore(tmp_path, cache=ImageCache())
    for reference in render_assets(build):
        store.cache.put(store.key(reference), Image.new("RGBA", (300, 600), (110, 65, 160, 255)))
    return store

