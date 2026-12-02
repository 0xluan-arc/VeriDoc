from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CheckBox,
    FluentIcon,
    LineEdit,
    Pivot,
    PrimaryPushButton,
    PushButton,
    TransparentToolButton,
)

from app.agents.schemas.models import BoundingBox, DocumentRecord, ExtractedField
from app.ui.components.doc_canvas import DocumentCanvas
from app.ui.theme import pill_style, status_label_vi


class _FieldRowCard(QFrame):
    """Editable extracted field card with confidence indicator, verification pill, and source highlight."""

    highlight_clicked = Signal(int, object, str)
    save_edit_requested = Signal(str, str, bool)

    def __init__(self, field: ExtractedField) -> None:
        super().__init__()
        self.setObjectName("SubtleCard")
        self._field = field

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        top = QHBoxLayout()
        lbl_text = field.label + (" *" if field.required else "")
        lbl = QLabel(lbl_text)
        lbl.setStyleSheet("font-weight: 600; font-size: 12px;")
        top.addWidget(lbl, 1)

        conf_lbl = QLabel(f"{int(field.confidence * 100)}%")
        conf_lbl.setObjectName("MonoMeta")
        top.addWidget(conf_lbl)

        st = QLabel(status_label_vi(field.verification_status))
        st.setStyleSheet(pill_style(field.verification_status))
        top.addWidget(st)
        lay.addLayout(top)

        edit_row = QHBoxLayout()
        edit_row.setSpacing(6)
        self.input_val = LineEdit()
        self.input_val.setMinimumWidth(120)
        self.input_val.setText(str(field.value or ""))
        self.input_val.setPlaceholderText("Chưa trích xuất được — nhập thủ công...")
        edit_row.addWidget(self.input_val, 1)

        self.btn_locate = TransparentToolButton(FluentIcon.SEARCH)
        self.btn_locate.setFixedSize(32, 32)
        self.btn_locate.setToolTip(f"Soi nguồn trên trang {field.page}")
        self.btn_locate.clicked.connect(
            lambda: self.highlight_clicked.emit(field.page, field.bbox, field.source_quote)
        )
        edit_row.addWidget(self.btn_locate)

        self.btn_save = PushButton("Lưu")
        self.btn_save.setFixedWidth(54)
        self.btn_save.clicked.connect(self._save)
        edit_row.addWidget(self.btn_save)
        lay.addLayout(edit_row)

        foot = QHBoxLayout()
        note_txt = field.verification_note or (
            f"Trang {field.page}: \"{field.source_quote[:75]}\"" if field.source_quote else "Chưa có trích dẫn nguồn"
        )
        note = QLabel(note_txt)
        note.setObjectName("PageSubtitle")
        note.setWordWrap(True)
        foot.addWidget(note, 1)

        self.chk_mem = CheckBox("Lưu mẫu nhớ")
        self.chk_mem.setToolTip("Lưu quy tắc chỉnh sửa này vào Bộ nhớ dài hạn của Agent")
        foot.addWidget(self.chk_mem)
        lay.addLayout(foot)

    def _save(self) -> None:
        self.save_edit_requested.emit(
            self._field.key,
            self.input_val.text().strip(),
            self.chk_mem.isChecked(),
        )


class WorkspaceView(QWidget):
    """Document-First Split Workbench: Interactive PDF Viewer <-> Structured Extraction, Verification, Agent Trace & MCP."""

    field_edited = Signal(str, str, str, bool)  # doc_id, key, value, save_mem
    approve_requested = Signal(str)
    reject_requested = Signal(str)
    reprocess_requested = Signal(str)
    propose_mcp_requested = Signal(str, str)  # doc_id, action_kind

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("VeriDocView")
        self._doc: Optional[DocumentRecord] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 18)
        root.setSpacing(12)

        # Sticky Controlled Action Header
        top_bar = QFrame()
        top_bar.setObjectName("CalmCard")
        tb_lay = QHBoxLayout(top_bar)
        tb_lay.setContentsMargins(16, 10, 16, 10)
        tb_lay.setSpacing(10)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(2)
        self.doc_title = QLabel("Bàn xác minh tài liệu")
        self.doc_title.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.doc_meta = QLabel("Chọn một tài liệu từ Hộp tài liệu để bắt đầu kiểm duyệt")
        self.doc_meta.setObjectName("PageSubtitle")
        meta_col.addWidget(self.doc_title)
        meta_col.addWidget(self.doc_meta)
        tb_lay.addLayout(meta_col, 1)

        self.status_pill = QLabel("Chờ chọn")
        self.status_pill.setStyleSheet(pill_style("neutral"))
        tb_lay.addWidget(self.status_pill)

        self.btn_reprocess = PushButton(FluentIcon.SYNC, "Chạy lại Agent")
        self.btn_reprocess.clicked.connect(self._on_reprocess)
        self.btn_reject = PushButton(FluentIcon.CLOSE, "Từ chối")
        self.btn_reject.clicked.connect(self._on_reject)
        self.btn_approve = PrimaryPushButton(FluentIcon.ACCEPT, "Phê duyệt tài liệu")
        self.btn_approve.clicked.connect(self._on_approve)

        for b in (self.btn_reprocess, self.btn_reject, self.btn_approve):
            tb_lay.addWidget(b)
        root.addWidget(top_bar)

        # Split-pane Workbench
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)

        # Left: Document Canvas
        self.canvas = DocumentCanvas()
        splitter.addWidget(self.canvas)

        # Right: Clean Tabbed Inspector
        right_card = QFrame()
        right_card.setObjectName("CalmCard")
        r_lay = QVBoxLayout(right_card)
        r_lay.setContentsMargins(14, 10, 14, 14)
        r_lay.setSpacing(10)

        self.pivot = Pivot()
        self.stack = QStackedWidget()

        # Tab 1: Fields & Issues
        self.fields_scroll = QScrollArea()
        self.fields_scroll.setWidgetResizable(True)
        self.fields_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.fields_container = QWidget()
        self.fields_layout = QVBoxLayout(self.fields_container)
        self.fields_layout.setContentsMargins(2, 4, 10, 12)
        self.fields_layout.setSpacing(10)
        self.fields_scroll.setWidget(self.fields_container)

        # Tab 2: Agent Trace (Observability)
        self.trace_scroll = QScrollArea()
        self.trace_scroll.setWidgetResizable(True)
        self.trace_container = QWidget()
        self.trace_layout = QVBoxLayout(self.trace_container)
        self.trace_layout.setContentsMargins(2, 4, 6, 12)
        self.trace_layout.setSpacing(10)
        self.trace_scroll.setWidget(self.trace_container)

        # Tab 3: Controlled MCP Actions
        self.mcp_widget = self._build_mcp_tab()

        self.stack.addWidget(self.fields_scroll)
        self.stack.addWidget(self.trace_scroll)
        self.stack.addWidget(self.mcp_widget)

        self.pivot.addItem("fields", "Trích xuất · Xác minh", lambda: self.stack.setCurrentIndex(0))
        self.pivot.addItem("trace", "Dấu vết Agent", lambda: self.stack.setCurrentIndex(1))
        self.pivot.addItem("mcp", "Hành động MCP", lambda: self.stack.setCurrentIndex(2))
        self.pivot.setCurrentItem("fields")

        r_lay.addWidget(self.pivot)
        r_lay.addWidget(self.stack, 1)

        splitter.addWidget(right_card)
        splitter.setSizes([610, 620])
        root.addWidget(splitter, 1)

    def _build_mcp_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 8, 4, 8)
        lay.setSpacing(12)

        intro = QLabel(
            "Mọi thao tác ghi hoặc gửi dữ liệu ra ngoài qua Model Context Protocol (MCP) đều được tạo dưới dạng "
            "Đề xuất chờ duyệt tại Cổng kiểm soát — Agent không bao giờ tự thực thi khi chưa có xác nhận."
        )
        intro.setObjectName("PageSubtitle")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        actions = [
            (
                "excel",
                "Xuất bảng Excel chuẩn hóa (.xlsx)",
                "Tạo file Excel gồm toàn bộ trường dữ liệu, điểm tin cậy, trích dẫn nguồn và danh sách vấn đề xác minh.",
                FluentIcon.DOCUMENT,
            ),
            (
                "organize",
                "Lưu trữ & Đổi tên tệp chuẩn hóa",
                "Sao chép tài liệu vào thư mục phân loại Windows theo định dạng Ngày_Loại_SốChứngTừ.",
                FluentIcon.FOLDER,
            ),
            (
                "email",
                "Soạn nháp Email phản hồi (.eml)",
                "Tự động soạn nội dung thông báo sai lệch hoặc xác nhận đạt chuẩn (chỉ lưu bản nháp, không tự gửi).",
                FluentIcon.MAIL,
            ),
            (
                "json",
                "Xuất gói JSON tích hợp ERP / Webhook",
                "Đóng gói dữ liệu đã xác minh kèm mã băm tài liệu và dấu vết phê duyệt để đồng bộ hệ thống ngoài.",
                FluentIcon.SHARE,
            ),
        ]

        for kind, title, desc, icon in actions:
            card = QFrame()
            card.setObjectName("SubtleCard")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 12)
            txt_col = QVBoxLayout()
            txt_col.setSpacing(3)
            t = QLabel(title)
            t.setStyleSheet("font-weight: 600; font-size: 13px;")
            d = QLabel(desc)
            d.setObjectName("PageSubtitle")
            d.setWordWrap(True)
            txt_col.addWidget(t)
            txt_col.addWidget(d)
            cl.addLayout(txt_col, 1)

            btn = PushButton(icon, "Tạo đề xuất")
            btn.clicked.connect(lambda _checked=False, k=kind: self._propose_mcp(k))
            cl.addWidget(btn)
            lay.addWidget(card)

        lay.addStretch(1)
        return w

    def load_document(
        self, doc: DocumentRecord, highlight_page: Optional[int] = None, highlight_bbox: Optional[BoundingBox] = None
    ) -> None:
        self._doc = doc
        self.doc_title.setText(doc.filename)
        self.doc_meta.setText(
            f"{doc.category.display_vi} ({doc.category.domain_pack}) · "
            f"Độ tin cậy {int(doc.overall_confidence * 100)}% · "
            f"{len(doc.unresolved_errors())} lỗi · {len(doc.unresolved_warnings())} cảnh báo"
        )
        self.status_pill.setText(status_label_vi(doc.status))
        self.status_pill.setStyleSheet(pill_style(doc.status))

        self.canvas.load_document(doc)
        if highlight_page is not None:
            self.canvas.highlight_source(highlight_page, highlight_bbox)

        self._render_fields_and_issues(doc)
        self._render_traces(doc)

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _render_fields_and_issues(self, doc: DocumentRecord) -> None:
        self._clear_layout(self.fields_layout)

        # Verification Issues summary first (high priority for controlled review)
        if doc.issues:
            sec_i = QLabel("KẾT QUẢ KIỂM TRA & CẢNH BÁO XÁC MINH")
            sec_i.setObjectName("SectionLabel")
            self.fields_layout.addWidget(sec_i)

            for iss in doc.issues:
                card = QFrame()
                card.setObjectName("SubtleCard")
                cl = QVBoxLayout(card)
                cl.setContentsMargins(12, 10, 12, 10)
                cl.setSpacing(4)

                row = QHBoxLayout()
                t = QLabel(iss.title)
                t.setStyleSheet("font-weight: 600; font-size: 12px;")
                t.setWordWrap(True)
                row.addWidget(t, 1)

                badge = QLabel(f"{iss.layer.upper()} · {iss.severity.upper()}")
                badge.setStyleSheet(pill_style(iss.severity))
                row.addWidget(badge)
                cl.addLayout(row)

                det = QLabel(iss.detail)
                det.setObjectName("PageSubtitle")
                det.setWordWrap(True)
                cl.addWidget(det)

                if iss.suggested_fix:
                    fix = QLabel(f"Gợi ý: {iss.suggested_fix}")
                    fix.setStyleSheet("font-size: 12px; color: #1D4ED8;")
                    fix.setWordWrap(True)
                    cl.addWidget(fix)

                self.fields_layout.addWidget(card)

        sec_f = QLabel("DỮ LIỆU TRÍCH XUẤT CÓ CẤU TRÚC (BẤM KÍNH LÚP ĐỂ SOI NGUỒN)")
        sec_f.setObjectName("SectionLabel")
        self.fields_layout.addWidget(sec_f)

        for field in doc.fields:
            fcard = _FieldRowCard(field)
            fcard.highlight_clicked.connect(self.canvas.highlight_source)
            fcard.save_edit_requested.connect(
                lambda key, val, save_mem, d_id=doc.id: self.field_edited.emit(d_id, key, val, save_mem)
            )
            self.fields_layout.addWidget(fcard)

        self.fields_layout.addStretch(1)

    def _render_traces(self, doc: DocumentRecord) -> None:
        self._clear_layout(self.trace_layout)
        sec = QLabel("QUY TRÌNH THỰC THI MULTI-AGENT (OBSERVABILITY)")
        sec.setObjectName("SectionLabel")
        self.trace_layout.addWidget(sec)

        for idx, step in enumerate(doc.traces, start=1):
            card = QFrame()
            card.setObjectName("SubtleCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 10)
            cl.setSpacing(4)

            top = QHBoxLayout()
            title = QLabel(f"{idx}. {step.step_name}")
            title.setStyleSheet("font-weight: 600; font-size: 13px;")
            top.addWidget(title, 1)

            meta = QLabel(f"{step.agent} · {step.duration_ms}ms")
            meta.setObjectName("MonoMeta")
            top.addWidget(meta)

            pill = QLabel(step.status)
            pill.setStyleSheet(pill_style("verified" if step.status == "completed" else "warning"))
            top.addWidget(pill)
            cl.addLayout(top)

            s_lbl = QLabel(step.summary)
            s_lbl.setWordWrap(True)
            cl.addWidget(s_lbl)

            if step.reasoning:
                r_lbl = QLabel(step.reasoning)
                r_lbl.setObjectName("PageSubtitle")
                r_lbl.setWordWrap(True)
                cl.addWidget(r_lbl)

            if step.tokens_in or step.tokens_out:
                tok = QLabel(f"Tokens: in={step.tokens_in} · out={step.tokens_out}")
                tok.setObjectName("MonoMeta")
                cl.addWidget(tok)

            self.trace_layout.addWidget(card)

        self.trace_layout.addStretch(1)

    def _on_approve(self) -> None:
        if self._doc:
            self.approve_requested.emit(self._doc.id)

    def _on_reject(self) -> None:
        if self._doc:
            self.reject_requested.emit(self._doc.id)

    def _on_reprocess(self) -> None:
        if self._doc:
            self.reprocess_requested.emit(self._doc.id)

    def _propose_mcp(self, kind: str) -> None:
        if self._doc:
            self.propose_mcp_requested.emit(self._doc.id, kind)
