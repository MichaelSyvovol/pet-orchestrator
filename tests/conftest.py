import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from petorch.atlas import AnimationSet, Atlas, Row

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


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def animations(tmp_path) -> AnimationSet:
    names = ["idle", "running", "running-left", "running-right", "waving", "jumping"]
    img = QImage(8 * 192, len(names) * 208, QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    for i in range(len(names)):
        for x in range(8 * 192):
            for y in (i * 208 + 10, i * 208 + 11):
                img.setPixelColor(x, y, QColor(200, 50, 50, 255))
    sheet = tmp_path / "sheet.png"
    img.save(str(sheet))
    rows = {n: Row(n, i, 6) for i, n in enumerate(names)}
    return AnimationSet(Atlas(sheet, 8, 192, 208, rows))
