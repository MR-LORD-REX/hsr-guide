"""Published discovery documents and models copied into consumer projects."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from hsr_guide import HSR_Guide, TierListIndex, TierListMetadata
from hsr_guide.data import load_model, save_model


def publish_tier(guide, tiers, mode):
    path = guide.root / "outputs" / "tierlist" / mode.lower() / "tierlist.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 12)).save(path)
    guide._publish_tier_metadata(tiers.model_copy(update={"mode": mode}), path, mode)
    return path


def test_tier_index_discovers_available_modes_and_replaces_entries(tmp_path, tiers):
    guide = HSR_Guide(tmp_path, repository="owner/repository", branch="release candidate")
    for mode in ("AS", "MOC", "PF", "MOC"):
        publish_tier(guide, tiers, mode)
    index = load_model(tmp_path / "outputs/tierlist/metadata.json", TierListIndex)
    assert index.model_version == "1.0.0"
    assert [entry.mode for entry in index.tierlists] == ["MOC", "PF", "AS"]
    assert [entry.name for entry in index.tierlists] == ["Memory of Chaos", "Pure Fiction", "Apocalyptic Shadow"]
    assert index.updated_at.tzinfo is not None
    for entry in index.tierlists:
        relative = f"outputs/tierlist/{entry.mode.lower()}/metadata.json"
        assert entry.metadata_path == relative
        assert entry.metadata_raw_git_url == f"https://raw.githubusercontent.com/owner/repository/release%20candidate/{relative}"
        assert entry.metadata_blob_url == f"https://github.com/owner/repository/blob/release%20candidate/{relative}"
        metadata = load_model(tmp_path / relative, TierListMetadata)
        assert entry.image == metadata.image
        assert entry.image.raw_git_url.endswith(f"/{entry.mode.lower()}/tierlist.png")
        assert (entry.image.width, entry.image.height) == (8, 12)
        assert "placements" not in entry.model_dump()


def test_tier_index_rebuild_skips_missing_artifacts_and_supports_local_metadata(tmp_path, tiers, monkeypatch):
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    guide = HSR_Guide(tmp_path)
    empty = guide.publish_tierlist_index()
    assert load_model(empty, TierListIndex).tierlists == []
    image = publish_tier(guide, tiers, "MOC")
    entry = load_model(empty, TierListIndex).tierlists[0]
    assert entry.metadata_raw_git_url is None and entry.metadata_blob_url is None
    assert entry.image.raw_git_url is None
    image.unlink()
    guide.publish_tierlist_index()
    assert load_model(empty, TierListIndex).tierlists == []
    image = publish_tier(guide, tiers, "MOC")
    image.with_name("metadata.json").unlink()
    guide.publish_tierlist_index()
    assert load_model(empty, TierListIndex).tierlists == []


@pytest.mark.parametrize("mismatch", ["mode", "image"])
def test_tier_index_rejects_misplaced_records_without_replacing_valid_index(tmp_path, tiers, mismatch):
    guide = HSR_Guide(tmp_path, repository="owner/repository")
    image = publish_tier(guide, tiers, "MOC")
    index = tmp_path / "outputs/tierlist/metadata.json"
    before = index.read_bytes()
    metadata = load_model(image.with_name("metadata.json"), TierListMetadata)
    if mismatch == "mode":
        metadata.mode = "PF"
    else:
        metadata.image.path = "outputs/tierlist/pf/tierlist.png"
    save_model(image.with_name("metadata.json"), metadata)
    with pytest.raises(ValueError, match="mode directory"):
        guide.publish_tierlist_index()
    assert index.read_bytes() == before


def test_copied_models_validate_every_published_metadata_file_without_renderer_dependencies(tmp_path):
    project = Path(__file__).resolve().parents[2]
    for filename in ("builds.py", "tierlists.py"):
        shutil.copyfile(project / "workflow/src/hsr_guide/model" / filename, tmp_path / filename)
    script = r"""
import json
import re
import runpy
import sys
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

models, project = map(Path, sys.argv[1:])
builds = runpy.run_path(str(models / "builds.py"))
tiers = runpy.run_path(str(models / "tierlists.py"))
index = builds["BuildMetadata"].model_validate_json((project / "outputs/builds/metadata.json").read_bytes())
for character in index.characters:
    record = builds["BuildCharacter"].model_validate_json(
        (project / "outputs/builds" / character.slug / "metadata.json").read_bytes()
    )
    assert record == character
catalog = tiers["TierListIndex"].model_validate_json((project / "outputs/tierlist/metadata.json").read_bytes())
assert catalog.tierlists
for entry in catalog.tierlists:
    metadata = tiers["TierListMetadata"].model_validate_json((project / entry.metadata_path).read_bytes())
    assert metadata.mode == entry.mode
    assert metadata.image == entry.image
    assert (project / entry.image.path).is_file()
    assert entry.metadata_raw_git_url
    assert entry.image.raw_git_url
sys.path.insert(0, str(models))
requested = []
def fetch(url, timeout):
    assert timeout == 30
    base = "https://raw.githubusercontent.com/MR-LORD-REX/hsr-guide/main/"
    assert url.startswith(base)
    requested.append(url.removeprefix(base))
    return BytesIO((project / requested[-1]).read_bytes())
examples = re.findall(r"```python\n(.*?)```", (project / "workflow/README.md").read_text(encoding="utf-8"), re.S)
assert len(examples) == 3
with patch("urllib.request.urlopen", fetch), redirect_stdout(StringIO()):
    for example in examples:
        exec(compile(example, "README.md", "exec"), {})
assert requested == [
    "outputs/builds/metadata.json", "outputs/builds/acheron/metadata.json",
    "outputs/tierlist/metadata.json", "outputs/tierlist/moc/metadata.json",
]
assert not any(name.split(".")[0] in {"hsr_guide", "prydwen", "PIL", "aiohttp", "numpy"} for name in sys.modules)
print(json.dumps({"characters": len(index.characters), "tierlists": len(catalog.tierlists)}))
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", script, str(tmp_path), str(project)],
        cwd=tmp_path, check=True, capture_output=True, text=True,
    )
    counts = json.loads(result.stdout)
    assert counts["characters"] > 0 and counts["tierlists"] == 3
