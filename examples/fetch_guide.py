"""Fetch one character's published guide cards with the HSR Guides SDK."""

import asyncio

from hsr_guides import Client


async def main() -> None:
    async with Client() as hsr:
        guide = await hsr.fetch_guide("acheron")
        print(guide.character.name, guide.character.official_id)
        for kind, card in guide.urls.items():
            print(kind, card.url, f"{card.width}x{card.height}")


if __name__ == "__main__":
    asyncio.run(main())
