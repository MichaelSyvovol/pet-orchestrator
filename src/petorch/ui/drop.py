from pathlib import Path, PurePath, PureWindowsPath

from PySide6.QtCore import QEvent, QObject, Signal
from PySide6.QtWidgets import QWidget

from petorch.dispatch import MISSING, Refused, resolve_cwd


class DropRefused(ValueError):
    pass


def drop_cwd(path: Path, root: Path | None = None, blocked: PurePath | None = None, realpath=None) -> Path:
    if blocked is not None:
        blocked = PureWindowsPath(blocked)
    kw = {} if realpath is None else {"realpath": realpath}
    try:
        try:
            return resolve_cwd(str(path), root, blocked, **kw)
        except Refused as e:
            if str(e) == MISSING and path.is_file():
                return resolve_cwd(str(path.parent), root, blocked, **kw)
            raise
    except Refused as e:
        raise DropRefused(str(e)) from e


def _local_files(mime) -> list[str]:
    return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]


class DropFilter(QObject):
    dropped = Signal(Path)

    def __init__(self, target: QWidget):
        super().__init__(target)
        target.setAcceptDrops(True)
        target.installEventFilter(self)

    def eventFilter(self, obj, event):
        t = event.type()
        if t in (QEvent.DragEnter, QEvent.DragMove):
            if _local_files(event.mimeData()):
                event.acceptProposedAction()
                return True
        elif t == QEvent.Drop:
            files = _local_files(event.mimeData())
            if files:
                event.acceptProposedAction()
                self.dropped.emit(Path(files[0]))
                return True
        return False
