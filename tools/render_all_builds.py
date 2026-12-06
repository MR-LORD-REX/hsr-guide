"""Render every published concise guide with bounded concurrency."""

import argparse
import asyncio
from pathlib import Path

from hsr_guide import HSR_Guide


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--height", type=int, default=1200)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--repository")
    args = parser.parse_args()
    guide = HSR_Guide(args.root, repository=args.repository, concurrency=args.concurrency)
    for path in asyncio.run(guide.render_all_builds(height=args.height, refresh=args.refresh)):
        print(path)


if __name__ == "__main__":
    main()

