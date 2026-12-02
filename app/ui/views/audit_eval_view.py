from __future__ import annotations

import json
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import FluentIcon, PrimaryPushButton

from app.agents.schemas.models import AuditEntry, EvalRunReport
from app.ui.theme import pill_style


class _EvalKPI(QFrame):
    def __init__(self, label: str, val: str = "—") -> None:
        super().__init__()
        self.setObjectName("CalmCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(3)
        l1 = QLabel(label)
        l1.setObjectName("StatLabel")
        self.val_lbl = QLabel(val)
        self.val_lbl.setObjectName("StatValue")
        lay.addWidget(l1)
        lay.addWidget(self.val_lbl)

    def set_val(self, val: str) -> None:
        self.val_lbl.setText(val)


class AuditEvalView(QWidget):
    """Built-in Agent Evals & Quality Monitor + Immutable Audit Trail."""

    run_eval_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("VeriDocView")

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(16)

        hdr = QHBoxLayout()
        hl = QVBoxLayout()
        hl.setSpacing(3)
        title = QLabel("Đánh giá Agent (Evals) & Nhật ký Kiểm toán")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Theo dõi độ chính xác, tỷ lệ người dùng hiệu chỉnh, bộ kiểm thử Golden Guardrails và nhật ký thao tác bất biến"
        )
        sub.setObjectName("PageSubtitle")
        hl.addWidget(title)
        hl.addWidget(sub)
        hdr.addLayout(hl, 1)

        self.btn_eval = PrimaryPushButton(FluentIcon.PLAY, "Chạy đánh giá (Eval Run)")
        self.btn_eval.clicked.connect(self.run_eval_requested.emit)
        hdr.addWidget(self.btn_eval)
        root.addLayout(hdr)

        # Eval Metrics Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.k_conf = _EvalKPI("Độ tin cậy TB")
        self.k_det = _EvalKPI("Đạt Deterministic")
        self.k_edit = _EvalKPI("Tỷ lệ sửa tay")
        self.k_lat = _EvalKPI("Độ trễ TB")
        self.k_golden = _EvalKPI("Golden Guardrails")
        for k in (self.k_conf, self.k_det, self.k_edit, self.k_lat, self.k_golden):
            kpi_row.addWidget(k, 1)
        root.addLayout(kpi_row)

        self.golden_banner = QFrame()
        self.golden_banner.setObjectName("CalmCard")
        gl = QHBoxLayout(self.golden_banner)
        gl.setContentsMargins(16, 10, 16, 10)
        self.lbl_golden_notes = QLabel("Bấm 'Chạy đánh giá' để kiểm chứng toàn bộ quy tắc chống ảo giác và đo hiệu năng hiện tại.")
        self.lbl_golden_notes.setObjectName("MonoMeta")
        self.lbl_golden_notes.setWordWrap(True)
        gl.addWidget(self.lbl_golden_notes, 1)
        root.addWidget(self.golden_banner)

        # Immutable Audit Log Table
        aud_card = QFrame()
        aud_card.setObjectName("CalmCard")
        al = QVBoxLayout(aud_card)
        al.setContentsMargins(16, 14, 16, 14)
        al.setSpacing(10)

        asec = QLabel("NHẬT KÝ KIỂM TOÁN BẤT BIẾN (IMMUTABLE AUDIT TRAIL)")
        asec.setObjectName("SectionLabel")
        al.addWidget(asec)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Thời gian", "Chủ thể", "Hành động", "Đối tượng", "Chi tiết"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setStyleSheet(
            "QTableWidget { border: none; background: transparent; }"
            "QHeaderView::section { background: transparent; border: none; border-bottom: 1px solid #E6E9EF; "
            "padding: 8px 6px; font-weight: 600; font-size: 12px; color: #5C6475; }"
            "QTableWidget::item { padding: 8px 6px; border-bottom: 1px solid #F1F3F7; }"
        )
        hv = self.table.horizontalHeader()
        for col in range(4):
            hv.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        hv.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        al.addWidget(self.table, 1)

        root.addWidget(aud_card, 1)

    def set_eval_report(self, report: Optional[EvalRunReport]) -> None:
        if not report:
            return
        self.k_conf.set_val(f"{int(report.avg_confidence * 100)}%")
        self.k_det.set_val(f"{int(report.deterministic_pass_rate * 100)}%")
        self.k_edit.set_val(f"{report.human_edit_rate * 100:.1f}%")
        self.k_lat.set_val(f"{report.avg_latency_ms:.0f}ms")
        self.k_golden.set_val(f"{report.golden_checks_passed}/{report.golden_checks_total}")
        self.lbl_golden_notes.setText(
            f"[{report.timestamp}] Tokens đã dùng: {report.total_tokens:,} · {report.notes}"
        )

    def set_audit_logs(self, logs: list[AuditEntry]) -> None:
        self.table.setRowCount(len(logs))
        for r, entry in enumerate(logs):
            self.table.setRowHeight(r, 38)
            self.table.setItem(r, 0, QTableWidgetItem(entry.timestamp))
            self.table.setItem(r, 1, QTableWidgetItem(entry.actor))
            self.table.setItem(r, 2, QTableWidgetItem(entry.action))
            self.table.setItem(r, 3, QTableWidgetItem(f"{entry.target_type}:{entry.target_id}"))
            self.table.setItem(r, 4, QTableWidgetItem(json.dumps(entry.details, ensure_ascii=False)))
