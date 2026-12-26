"""Fetch one tier list and print its placements."""

import asyncio

from hsr_guides import Client


async def main() -> None:
    async with Client() as hsr:
        tier = await hsr.fetch_tier_list("MOC")
        print(tier.metadata.mode, tier.image.raw_git_url)
        for placement in tier.metadata.placements[:10]:
            print(placement.tier, placement.role, placement.name)


if __name__ == "__main__":
    asyncio.run(main())
