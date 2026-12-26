"""Render the original MOC/PF/AS tier-list UI from typed Prydwen rankings."""

import argparse
import asyncio
from pathlib import Path

from hsr_guide import HSR_Guide

from . import ARCHIVE_ROOT


async def render(args: argparse.Namespace) -> None:
    guide = HSR_Guide(args.root, repository=args.repository)
    modes = ("MOC", "PF", "AS") if args.mode == "ALL" else (args.mode,)
    for index, mode in enumerate(modes):
        print(await guide.tierlist(mode, refresh=args.refresh and index == 0, cached_data=args.cached_data))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", type=str.upper, choices=("MOC", "PF", "AS", "ALL"), default="ALL")
    parser.add_argument("--root", type=Path, default=ARCHIVE_ROOT)
    parser.add_argument("--cached-data", action="store_true", help="Reuse source data; artwork is fetched at runtime")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--repository")
    asyncio.run(render(parser.parse_args()))


if __name__ == "__main__":
    main()

