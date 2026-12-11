from pathlib import Path

PETS_DIR = Path(__file__).resolve().parents[2] / "pets"
DEFAULT_PET = "robot"
_META, _SHEET = "pet_request.json", "spritesheet-extended.png"
_EXTRA_META, _EXTRA_SHEET = "extra_request.json", "spritesheet-extra.png"


def bundled() -> list[str]:
    return sorted(d.name for d in PETS_DIR.iterdir() if (d / _META).is_file() and (d / _SHEET).is_file()) \
        if PETS_DIR.is_dir() else []


def paths(pet_id: str) -> tuple[Path, Path, Path | None, Path | None]:
    d = PETS_DIR / pet_id
    extra_meta, extra_sheet = d / _EXTRA_META, d / _EXTRA_SHEET
    both = extra_meta.is_file() and extra_sheet.is_file()
    return d / _META, d / _SHEET, extra_meta if both else None, extra_sheet if both else None
