"""Render one guide, analytics, or teams card from live or cached source models."""

import argparse
import asyncio
from pathlib import Path

from hsr_guide import HSR_Guide

from . import ARCHIVE_ROOT


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("character", nargs="?", default="acheron")
    parser.add_argument("--root", type=Path, default=ARCHIVE_ROOT)
    parser.add_argument("--card", choices=("guide", "analytics", "teams"), default="guide")
    parser.add_argument("--height", type=int, help="Defaults to 1200 for guides and 1080 for analytics/teams")
    parser.add_argument("--cached-data", action="store_true", help="Reuse source data; artwork is fetched at runtime")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--repository")
    args = parser.parse_args()
    guide = HSR_Guide(args.root, repository=args.repository)
    path = asyncio.run(guide.render_build_card(
        args.character, card=args.card, height=args.height, cached_data=args.cached_data, refresh=args.refresh,
    ))
    print(path)


if __name__ == "__main__":
    main()

