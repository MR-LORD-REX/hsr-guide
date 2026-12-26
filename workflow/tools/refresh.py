"""Refresh every implemented card and record a successful three-day checkpoint."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

from . import ARCHIVE_ROOT


def is_due(root: Path, *, now: datetime | None = None) -> bool:
    path = root / "outputs/refresh-state.json"
    if not path.exists():
        return True
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        previous = datetime.fromisoformat(state["last_success_at"])
        if previous.tzinfo is None:
            return True
        current = now or datetime.now(UTC)
        return (current.astimezone(UTC).date() - previous.astimezone(UTC).date()).days >= 3
    except (KeyError, TypeError, ValueError):
        return True


async def refresh(args: argparse.Namespace) -> None:
    from hsr_guide import HSR_Guide
    from hsr_guide.data import atomic_bytes

    from .render_all_builds import render
    from .verify_build_cards import verify

    await render(args)
    guide = HSR_Guide(args.root, repository=args.repository)
    for index, mode in enumerate(("MOC", "PF", "AS")):
        print(await guide.tierlist(mode, refresh=index == 0))
    print(f"Verified {verify(args.root)} character cards")
    report = json.loads((args.root / "outputs/render-report.json").read_text(encoding="utf-8"))
    if report["failed"]:
        raise RuntimeError("Card failures remain; see outputs/render-report.json. The refresh checkpoint was not advanced.")
    atomic_bytes(args.root / "outputs/refresh-state.json", (json.dumps({
        "last_success_at": datetime.now(UTC).isoformat(), "interval_days": 3,
    }, indent=2) + "\n").encode())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ARCHIVE_ROOT)
    parser.add_argument("--repository")
    parser.add_argument("--height", type=int, default=1200)
    parser.add_argument("--teams-height", type=int, default=1080)
    parser.add_argument("--analytics-height", type=int, default=1080)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--force", action="store_true", help="Ignore the three-day checkpoint")
    parser.add_argument("--check-due", action="store_true", help="Only report whether a refresh is due")
    parser.add_argument("--scheduled", action="store_true", help="Skip refreshes before the checkpoint is due")
    args = parser.parse_args()
    due = args.force or is_due(args.root)
    if args.check_due:
        value = f"due={str(due).lower()}\n"
        print(value, end="")
        if output := os.getenv("GITHUB_OUTPUT"):
            with Path(output).open("a", encoding="utf-8") as handle:
                handle.write(value)
        return
    if args.scheduled and not due:
        print("The next refresh is not due yet.")
        return
    args.refresh = True
    args.allow_errors = True
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(refresh(args))


if __name__ == "__main__":
    main()
