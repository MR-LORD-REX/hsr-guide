"""Render a single build into the archive."""

import asyncio
from pathlib import Path

from hsr_guide import HSR_Guide


async def main() -> None:
    guide = HSR_Guide(Path(__file__).resolve().parents[2])
    print(await guide.render_build_card("bronya"))


if __name__ == "__main__":
    asyncio.run(main())
