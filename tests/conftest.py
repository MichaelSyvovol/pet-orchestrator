from pathlib import Path

import pytest

from petorch.atlas import Atlas, Row

_ROWS = [("idle", 6), ("running-right", 8), ("running-left", 8), ("waving", 4), ("jumping", 5),
         ("failed", 8), ("waiting", 6), ("running", 6), ("review", 6), ("look-row-9", 8),
         ("look-row-10", 8)]


@pytest.fixture
def fixtures() -> Path:
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def base_atlas(fixtures) -> Atlas:
    rows = {s: Row(s, i, n) for i, (s, n) in enumerate(_ROWS)}
    return Atlas(fixtures / "pet_request.json", 8, 192, 208, rows)


@pytest.fixture
def extra_atlas_with_sleep(fixtures) -> Atlas:
    return Atlas(fixtures / "pet_request.json", 8, 192, 208, {"sleep": Row("sleep", 0, 4)})
