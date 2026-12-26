"""Verify published character images against the standalone metadata contract."""

import argparse
import hashlib
from pathlib import Path

from PIL import Image

from hsr_guide.data import load_model
from hsr_guide.model import BuildCharacter, BuildMetadata

from . import ARCHIVE_ROOT


def verify(root: Path) -> int:
    metadata = load_model(root / "outputs" / "builds" / "metadata.json", BuildMetadata)
    count = 0
    for character in metadata.characters:
        directory = root / "outputs" / "builds" / character.slug
        if load_model(directory / "metadata.json", BuildCharacter) != character:
            raise ValueError(f"Character and build metadata differ: {character.slug}")
        if any((directory / kind).exists() for kind in ("materials", "detailed")):
            raise ValueError(f"Obsolete card folders remain: {directory}")
        for kind, record in character.images.items():
            expected = f"outputs/builds/{character.slug}/{kind}/{kind}.png"
            if record.path != expected:
                raise ValueError(f"Unexpected image path: {record.path}")
            path = root / record.path
            if hashlib.sha256(path.read_bytes()).hexdigest() != record.sha256:
                raise ValueError(f"Image checksum differs: {path}")
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                if image.size != (record.width, record.height):
                    raise ValueError(f"Image dimensions differ: {path}")
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ARCHIVE_ROOT)
    args = parser.parse_args()
    print(f"Verified {verify(args.root)} card(s)")


if __name__ == "__main__":
    main()

