from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    FluentIcon,
    IndeterminateProgressBar,
    PrimaryPushButton,
    PushButton,
    SearchLineEdit,
)

from app.agents.schemas.models import DocumentRecord
from app.document.parser import DocumentParser
from app.ui.theme import pill_style, status_label_vi


class _DropZoneFrame(QFrame):
    files_dropped = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(92)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(16)

        text_box = QVBoxLayout()
        text_box.setSpacing(3)
        t1 = QLabel("Kéo thả tài liệu vào đây hoặc chọn từ máy tính")
        t1.setStyleSheet("font-size: 14px; font-weight: 600;")
        t2 = QLabel("Hỗ trợ PDF, DOCX, XLSX, PNG/JPG · Tự động phân loại, trích xuất, kiểm tra 2 lớp và lập chỉ mục tri thức")
        t2.setObjectName("PageSubtitle")
        text_box.addWidget(t1)
        text_box.addWidget(t2)
        lay.addLayout(text_box, 1)

        self.btn_pick = PrimaryPushButton(FluentIcon.ADD, "Nạp tài liệu")
        self.btn_samples = PushButton(FluentIcon.DOCUMENT, "Nạp bộ mẫu 3 ngành")
        lay.addWidget(self.btn_samples)
        lay.addWidget(self.btn_pick)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths: list[str] = []
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.is_file() and p.suffix.lower() in DocumentParser.SUPPORTED_EXTENSIONS:
                paths.append(str(p))
        if paths:
            self.files_dropped.emit(paths)


class _StatCard(QFrame):
    def __init__(self, label: str, value: str = "0") -> None:
        super().__init__()
        self.setObjectName("CalmCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        self.lbl_title = QLabel(label)
        self.lbl_title.setObjectName("StatLabel")
        self.lbl_value = QLabel(value)
        self.lbl_value.setObjectName("StatValue")
        lay.addWidget(self.lbl_title)
        lay.addWidget(self.lbl_value)

    def set_value(self, value: str) -> None:
        self.lbl_value.setText(value)


class InboxView(QWidget):
    """Calm, scannable Document Inbox with KPI overview, drag-and-drop ingest, and instant search."""

    document_selected = Signal(str)
    ingest_files_requested = Signal(list)
    load_samples_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("VeriDocView")
        self._docs: list[DocumentRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(16)

        # Header
        hdr = QHBoxLayout()
        h_left = QVBoxLayout()
        h_left.setSpacing(3)
        title = QLabel("Hộp tài liệu")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Trung tâm tiếp nhận, phân loại và theo dõi trạng thái xác minh có kiểm soát")
        subtitle.setObjectName("PageSubtitle")
        h_left.addWidget(title)
        h_left.addWidget(subtitle)
        hdr.addLayout(h_left, 1)

        self.model_badge = QLabel("Gemini · Local Fallback")
        self.model_badge.setStyleSheet(pill_style("info"))
        hdr.addWidget(self.model_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(hdr)

        # Subtle progress bar when processing
        self.progress = IndeterminateProgressBar(self)
        self.progress.setFixedHeight(3)
        self.progress.hide()
        root.addWidget(self.progress)

        # KPI Strip
        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.card_total = _StatCard("Tổng tài liệu", "0")
        self.card_approved = _StatCard("Đã xác minh / Duyệt", "0")
        self.card_review = _StatCard("Cần kiểm duyệt", "0")
        self.card_conf = _StatCard("Độ tin cậy trung bình", "—")
        for c in (self.card_total, self.card_approved, self.card_review, self.card_conf):
            stats_row.addWidget(c, 1)
        root.addLayout(stats_row)

        # Drop Zone
        self.drop_zone = _DropZoneFrame()
        self.drop_zone.btn_pick.clicked.connect(self._choose_files)
        self.drop_zone.btn_samples.clicked.connect(self.load_samples_requested.emit)
        self.drop_zone.files_dropped.connect(self.ingest_files_requested.emit)
        root.addWidget(self.drop_zone)

        # Table Container Card
        table_card = QFrame()
        table_card.setObjectName("CalmCard")
        tc_lay = QVBoxLayout(table_card)
        tc_lay.setContentsMargins(16, 14, 16, 14)
        tc_lay.setSpacing(12)

        t_bar = QHBoxLayout()
        sec = QLabel("DANH SÁCH HỒ SƠ ĐÃ NẠP")
        sec.setObjectName("SectionLabel")
        t_bar.addWidget(sec, 1)
        self.search_box = SearchLineEdit()
        self.search_box.setPlaceholderText("Tìm theo tên tệp, loại tài liệu, số chứng từ...")
        self.search_box.setFixedWidth(300)
        self.search_box.textChanged.connect(self._render_table)
        t_bar.addWidget(self.search_box)
        tc_lay.addLayout(t_bar)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Tên tài liệu", "Phân loại", "Độ tin cậy", "Vấn đề", "Trạng thái", "Cập nhật"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.setStyleSheet(
            "QTableWidget { border: none; background: transparent; }"
            "QHeaderView::section { background: transparent; border: none; border-bottom: 1px solid #E6E9EF; "
            "padding: 8px 6px; font-weight: 600; font-size: 12px; color: #5C6475; }"
            "QTableWidget::item { padding: 10px 6px; border-bottom: 1px solid #F1F3F7; }"
            "QTableWidget::item:selected { background-color: #EFF6FF; color: #14171F; }"
        )
        hdr_view = self.table.horizontalHeader()
        hdr_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        col_widths = {1: 155, 2: 88, 3: 155, 4: 130, 5: 155}
        for col, width in col_widths.items():
            hdr_view.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        self.table.cellClicked.connect(self._on_row_clicked)
        tc_lay.addWidget(self.table, 1)

        root.addWidget(table_card, 1)

    def set_model_label(self, label: str) -> None:
        self.model_badge.setText(label)

    def set_busy(self, busy: bool) -> None:
        if busy:
            self.progress.show()
            self.progress.start()
        else:
            self.progress.stop()
            self.progress.hide()

    def set_documents(self, docs: list[DocumentRecord]) -> None:
        self._docs = docs
        total = len(docs)
        approved = sum(1 for d in docs if d.status in ("approved", "verified"))
        review = sum(1 for d in docs if d.status == "needs_review")
        avg_c = f"{int((sum(d.overall_confidence for d in docs) / total) * 100)}%" if total else "—"

        self.card_total.set_value(str(total))
        self.card_approved.set_value(str(approved))
        self.card_review.set_value(str(review))
        self.card_conf.set_value(avg_c)
        self._render_table()

    def _render_table(self) -> None:
        q = self.search_box.text().strip().lower()
        filtered = [
            d for d in self._docs
            if not q or q in d.filename.lower() or q in d.category.display_vi.lower() or q in d.summary.lower()
        ]
        self.table.setRowCount(len(filtered))
        for row, doc in enumerate(filtered):
            self.table.setRowHeight(row, 48)
            name_item = QTableWidgetItem(doc.filename)
            name_item.setData(Qt.ItemDataRole.UserRole, doc.id)
            self.table.setItem(row, 0, name_item)

            cat_lbl = QLabel(doc.category.display_vi)
            cat_lbl.setStyleSheet(pill_style("neutral"))
            self._set_cell_widget_centered(row, 1, cat_lbl)

            conf_item = QTableWidgetItem(f"{int(doc.overall_confidence * 100)}%")
            conf_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 2, conf_item)

            errs = len(doc.unresolved_errors())
            warns = len(doc.unresolved_warnings())
            if errs:
                iss_lbl = QLabel(f"{errs} lỗi · {warns} cảnh báo")
                iss_lbl.setStyleSheet(pill_style("error"))
            elif warns:
                iss_lbl = QLabel(f"{warns} cảnh báo")
                iss_lbl.setStyleSheet(pill_style("warning"))
            else:
                iss_lbl = QLabel("Sạch lỗi")
                iss_lbl.setStyleSheet(pill_style("verified"))
            self._set_cell_widget_centered(row, 3, iss_lbl)

            st_lbl = QLabel(status_label_vi(doc.status))
            st_lbl.setStyleSheet(pill_style(doc.status))
            self._set_cell_widget_centered(row, 4, st_lbl)

            upd_item = QTableWidgetItem(doc.updated_at)
            upd_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 5, upd_item)

    def _set_cell_widget_centered(self, row: int, col: int, widget: QWidget) -> None:
        wrap = QWidget()
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(6, 0, 6, 0)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(widget)
        self.table.setCellWidget(row, col, wrap)

    def _on_row_clicked(self, row: int, _col: int) -> None:
        item = self.table.item(row, 0)
        if item:
            doc_id = item.data(Qt.ItemDataRole.UserRole)
            if doc_id:
                self.document_selected.emit(doc_id)

    def _choose_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Chọn tài liệu cần xác minh",
            "",
            "Tài liệu (*.pdf *.docx *.xlsx *.txt *.png *.jpg *.jpeg)",
        )
        if files:
            self.ingest_files_requested.emit(files)
