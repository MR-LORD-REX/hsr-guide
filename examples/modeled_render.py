"""Render directly from the data library's modeled object."""

import asyncio

from prydwen import Prydwen

from hsr_guide import AssetStore, BuildCardRenderer


async def main() -> None:
    async with Prydwen.StarRail() as source:
        build = await source.character_build("acheron", detailed=False)
    assets = AssetStore()
    await assets.prepare(build)
    image = BuildCardRenderer(assets).render(build)
    image.save("guide.png")


if __name__ == "__main__":
    asyncio.run(main())

