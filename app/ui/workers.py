from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QThread, Signal


class AgentTaskWorker(QThread):
    """Runs AI agent / document processing tasks off the Qt UI thread to keep 60fps smoothness."""

    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            result = self._fn(*self._args, **self._kwargs)
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))
