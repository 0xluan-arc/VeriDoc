from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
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
from qfluentwidgets import ComboBox, FluentIcon, PlainTextEdit, PrimaryPushButton, PushButton

from app.agents.schemas.models import DocumentRecord, ReconciliationReport
from app.ui.theme import pill_style, status_label_vi


class ReconcileView(QWidget):
    """Cross-Document Diff (PO <-> Invoice <-> Delivery) & Policy Compliance Verification View."""

    reconcile_requested = Signal(str, str)
    draft_email_from_report = Signal(str, str)  # doc_id, body

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("VeriDocView")
        self._docs: list[DocumentRecord] = []
        self._current_report: Optional[ReconciliationReport] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(16)

        title = QLabel("Đối chiếu tài liệu & Kiểm tra Chính sách")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "So sánh chéo Hóa đơn ↔ Đơn đặt hàng (PO) ↔ Biên bản, hoặc đối chiếu Hợp đồng / Hồ sơ khiếu nại với Chính sách nội bộ"
        )
        sub.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(sub)

        # Selection Bar Card
        sel_card = QFrame()
        sel_card.setObjectName("CalmCard")
        sl = QHBoxLayout(sel_card)
        sl.setContentsMargins(16, 14, 16, 14)
        sl.setSpacing(12)

        self.cmb_left = ComboBox()
        self.cmb_left.setPlaceholderText("Chọn Tài liệu chính (VD: Hóa đơn / Hợp đồng / Khiếu nại)")
        self.cmb_right = ComboBox()
        self.cmb_right.setPlaceholderText("Chọn Tài liệu đối chiếu (VD: Đơn đặt hàng PO / Chính sách)")

        self.btn_run = PrimaryPushButton(FluentIcon.SYNC, "Chạy đối chiếu")
        self.btn_run.clicked.connect(self._on_run)

        sl.addWidget(QLabel("Tài liệu A:"))
        sl.addWidget(self.cmb_left, 1)
        sl.addWidget(QLabel("Đối chiếu với B:"))
        sl.addWidget(self.cmb_right, 1)
        sl.addWidget(self.btn_run)
        root.addWidget(sel_card)

        # Result Summary Strip
        self.summary_card = QFrame()
        self.summary_card.setObjectName("CalmCard")
        sum_lay = QHBoxLayout(self.summary_card)
        sum_lay.setContentsMargins(16, 12, 16, 12)
        self.lbl_summary = QLabel("Chọn hai tài liệu phía trên và bấm 'Chạy đối chiếu' để phân tích sai lệch.")
        self.lbl_summary.setWordWrap(True)
        self.lbl_score = QLabel("Chưa chạy")
        self.lbl_score.setStyleSheet(pill_style("neutral"))
        sum_lay.addWidget(self.lbl_summary, 1)
        sum_lay.addWidget(self.lbl_score)
        root.addWidget(self.summary_card)

        # Diff Table
        table_card = QFrame()
        table_card.setObjectName("CalmCard")
        tl = QVBoxLayout(table_card)
        tl.setContentsMargins(16, 14, 16, 14)
        tl.setSpacing(10)

        sec = QLabel("BẢNG SO SÁNH CHI TIẾT TỪNG TIÊU CHÍ")
        sec.setObjectName("SectionLabel")
        tl.addWidget(sec)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Tiêu chí", "Tài liệu A", "Tài liệu B / Chính sách", "Kết quả", "Giải trình"])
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
        hv.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hv.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hv.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hv.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hv.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        tl.addWidget(self.table, 1)
        root.addWidget(table_card, 1)

        # Recommended Response / Policy Ops Draft
        rec_card = QFrame()
        rec_card.setObjectName("CalmCard")
        rl = QVBoxLayout(rec_card)
        rl.setContentsMargins(16, 12, 16, 12)
        rl.setSpacing(8)

        rtop = QHBoxLayout()
        rsec = QLabel("ĐỀ XUẤT XỬ LÝ & DỰ THẢO PHẢN HỒI")
        rsec.setObjectName("SectionLabel")
        rtop.addWidget(rsec, 1)
        self.btn_to_mcp = PushButton(FluentIcon.MAIL, "Chuyển sang Đề xuất Email (MCP)")
        self.btn_to_mcp.clicked.connect(self._on_draft_email)
        rtop.addWidget(self.btn_to_mcp)
        rl.addLayout(rtop)

        self.txt_rec = PlainTextEdit()
        self.txt_rec.setFixedHeight(96)
        self.txt_rec.setPlaceholderText("Dự thảo phản hồi hoặc tóm tắt bằng chứng chuyển chuyên viên sẽ hiển thị tại đây...")
        rl.addWidget(self.txt_rec)
        root.addWidget(rec_card)

    def set_documents(self, docs: list[DocumentRecord]) -> None:
        self._docs = docs
        prev_l = self.cmb_left.currentData() if self.cmb_left.count() else None
        prev_r = self.cmb_right.currentData() if self.cmb_right.count() else None
        self.cmb_left.clear()
        self.cmb_right.clear()
        for d in docs:
            label = f"{d.filename}  ({d.category.display_vi})"
            self.cmb_left.addItem(label, userData=d.id)
            self.cmb_right.addItem(label, userData=d.id)

        if docs:
            if prev_l:
                idx = self.cmb_left.findData(prev_l)
                if idx >= 0:
                    self.cmb_left.setCurrentIndex(idx)
            if prev_r:
                idx = self.cmb_right.findData(prev_r)
                if idx >= 0:
                    self.cmb_right.setCurrentIndex(idx)
            elif len(docs) >= 2:
                self.cmb_right.setCurrentIndex(1)

    def show_report(self, report: ReconciliationReport) -> None:
        self._current_report = report
        mode_tag = "Đối chiếu Chính sách" if report.mode == "policy_compliance" else "Đối chiếu Đa tài liệu"
        self.lbl_summary.setText(f"[{mode_tag}] {report.summary}")
        self.lbl_score.setText(f"{status_label_vi(report.overall_status)} · Khớp {int(report.match_score * 100)}%")
        self.lbl_score.setStyleSheet(pill_style(report.overall_status))

        self.table.setRowCount(len(report.diffs))
        for r, diff in enumerate(report.diffs):
            self.table.setRowHeight(r, 46)
            self.table.setItem(r, 0, QTableWidgetItem(diff.label))
            self.table.setItem(r, 1, QTableWidgetItem(diff.left_value))
            self.table.setItem(r, 2, QTableWidgetItem(diff.right_value))

            pill = QLabel(status_label_vi(diff.match_status))
            pill.setStyleSheet(pill_style(diff.match_status))
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(4, 0, 4, 0)
            wl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            wl.addWidget(pill)
            self.table.setCellWidget(r, 3, wrap)

            self.table.setItem(r, 4, QTableWidgetItem(diff.explanation))

        self.txt_rec.setPlainText(report.recommended_response)

    def _on_run(self) -> None:
        l_id = self.cmb_left.currentData()
        r_id = self.cmb_right.currentData()
        if l_id and r_id and l_id != r_id:
            self.reconcile_requested.emit(l_id, r_id)

    def _on_draft_email(self) -> None:
        if self._current_report:
            self.draft_email_from_report.emit(
                self._current_report.left_doc_id,
                self.txt_rec.toPlainText().strip(),
            )
