import json
import sys
from pathlib import Path

import pytest

from petorch import pets
from petorch.atlas import load_atlas

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "skills" / "make-pet" / "scripts"))

import validate  # noqa: E402

FILES = ["pet_request.json", "extra_request.json", "spritesheet-extended.png", "spritesheet-extra.png", "preview.png"]


def test_both_pets_are_bundled():
    assert pets.bundled() == ["pineapple", "robot"]


@pytest.mark.parametrize("pet_id", ["pineapple", "robot"])
def test_bundled_pet_is_complete_and_valid(pet_id):
    assert all((pets.PETS_DIR / pet_id / f).is_file() for f in FILES)
    meta, sheet, extra_meta, extra_sheet = pets.paths(pet_id)
    assert extra_meta and extra_sheet
    load_atlas(meta, sheet)
    assert validate.check(meta, sheet) == []
    assert validate.check(extra_meta, extra_sheet) == []


@pytest.mark.parametrize("pet_id", ["pineapple", "robot"])
def test_request_has_no_private_paths(pet_id):
    for name in ("pet_request.json", "extra_request.json"):
        text = (pets.PETS_DIR / pet_id / name).read_text("utf-8")
        assert not any(bad in text for bad in ("D:\\", "C:\\", "assets", "layout-guides", ".jpg"))
        assert json.loads(text)["atlas"]["cell_width"] == 192


def test_no_private_reference_in_pets_or_skills():
    needle = "kuma" + "mon"  # split so this file does not name it either
    hits = [p for folder in (ROOT / "pets", ROOT / "skills") for p in folder.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
            and (needle.encode() in p.read_bytes().lower() or needle in p.name.lower())]
    assert hits == []
