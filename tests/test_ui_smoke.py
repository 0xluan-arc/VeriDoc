from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from app.ui.main_window import VeriDocMainWindow


def test_windows_fluent_ui_smoke():
    app = QApplication.instance() or QApplication(sys.argv)
    win = VeriDocMainWindow()
    assert win.windowTitle().startswith("VeriDoc")
    assert win.inbox_view is not None
    assert win.workspace_view is not None
    assert win.reconcile_view is not None
    assert win.knowledge_view is not None
    assert win.actions_view is not None
    assert win.audit_eval_view is not None
    assert win.settings_view is not None
    win.close()
    app.processEvents()
