"""Render every guide, analytics, and teams card with bounded concurrency."""

import argparse
import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path

from hsr_guide import CARD_KINDS, BuildRenderError, HSR_Guide
from hsr_guide.data import atomic_bytes

from . import ARCHIVE_ROOT


async def render(args: argparse.Namespace) -> None:
    import json

    guide = HSR_Guide(args.root, repository=args.repository, concurrency=args.concurrency)
    errors = []
    try:
        paths = await guide.render_all_builds(
            height=args.height, teams_height=getattr(args, "teams_height", 1080),
            analytics_height=getattr(args, "analytics_height", 1080), refresh=args.refresh,
            cards=tuple(getattr(args, "cards", CARD_KINDS)),
        )
    except BuildRenderError as exc:
        paths = exc.rendered_paths
        errors = exc.errors
        if not args.allow_errors:
            raise
    report = {
        "updated_at": datetime.now(UTC).isoformat(),
        "rendered": [path.relative_to(guide.root).as_posix() for path in paths],
        "skipped": [{"name": name, "reason": error} for name, error in errors
                    if error.startswith("BuildDataUnavailable:")],
        "failed": [{"name": name, "reason": error} for name, error in errors
                   if not error.startswith("BuildDataUnavailable:")],
    }
    atomic_bytes(guide.root / "outputs" / "render-report.json", (json.dumps(report, indent=2) + "\n").encode())
    guides = sum(path.parent.name == "guide" for path in paths)
    analytics = sum(path.parent.name == "analytics" for path in paths)
    teams = sum(path.parent.name == "teams" for path in paths)
    print(f"Rendered {guides} guides, {analytics} analytics and {teams} teams cards; "
          f"skipped {len(report['skipped'])}; failed {len(report['failed'])}")
    if not paths:
        raise RuntimeError("No character cards were rendered; see outputs/render-report.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ARCHIVE_ROOT)
    parser.add_argument("--height", type=int, default=1200)
    parser.add_argument("--teams-height", type=int, default=1080)
    parser.add_argument("--analytics-height", type=int, default=1080)
    parser.add_argument("--cards", nargs="+", choices=CARD_KINDS, default=list(CARD_KINDS))
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--repository")
    parser.add_argument("--allow-errors", action="store_true", help="Publish successful cards and report failures")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(render(args))


if __name__ == "__main__":
    main()

