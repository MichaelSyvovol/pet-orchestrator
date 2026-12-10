import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QWidget

from petorch.ui.drop import DropFilter, DropRefused, drop_cwd


def _dirs(tmp_path):
    root, blocked = tmp_path / "work", tmp_path / "blocked"
    (root / "proj").mkdir(parents=True)
    (blocked / "secret").mkdir(parents=True)
    (tmp_path / "other").mkdir()
    return root, blocked


def test_folder_and_file(tmp_path):
    root, blocked = _dirs(tmp_path)
    f = root / "proj" / "a.txt"
    f.write_text("x")
    assert drop_cwd(root / "proj", root, blocked) == Path(os.path.realpath(root / "proj"))
    assert drop_cwd(f, root, blocked) == Path(os.path.realpath(root / "proj"))


def test_refusals(tmp_path):
    root, blocked = _dirs(tmp_path)
    for p in (root, tmp_path / "other", root / "proj" / ".." / ".." / "other", root / "missing"):
        with pytest.raises(DropRefused):
            drop_cwd(p, root, blocked)
    with pytest.raises(DropRefused, match="off limits"):
        drop_cwd(blocked / "secret", root, blocked)


@pytest.mark.skipif(sys.platform != "win32", reason="mklink /J is Windows only")
def test_junction_into_blocked_refused(tmp_path):
    root, blocked = _dirs(tmp_path)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "link"), str(blocked / "secret")], check=True, capture_output=True)
    with pytest.raises(DropRefused, match="off limits"):
        drop_cwd(root / "link", root, blocked)


def test_blocked_prefix_refused_without_touching_disk(tmp_path):
    def boom(p):
        raise AssertionError("touched the filesystem")

    with pytest.raises(DropRefused, match="off limits"):
        drop_cwd(Path(r"C:\WORK\a"), tmp_path, Path(r"C:\work"), realpath=boom)


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_drop_filter(app, tmp_path):
    w, got = QWidget(), []
    f = DropFilter(w)
    f.dropped.connect(got.append)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(tmp_path))])
    enter = QDragEnterEvent(QPoint(1, 1), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(w, enter)
    QApplication.sendEvent(w, QDropEvent(QPointF(1, 1), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    assert w.acceptDrops() and enter.isAccepted() and got == [tmp_path]
    web = QMimeData()
    web.setUrls([QUrl("https://example.com/x")])
    e2 = QDragEnterEvent(QPoint(1, 1), Qt.CopyAction, web, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(w, e2)
    assert not e2.isAccepted()
    QApplication.sendEvent(w, QDropEvent(QPointF(1, 1), Qt.CopyAction, web, Qt.LeftButton, Qt.NoModifier))
    assert got == [tmp_path]
