from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    ComboBox,
    FluentIcon,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    SwitchButton,
    TransparentToolButton,
)

from app.agents.schemas.models import (
    BoundingBox,
    DocumentCategory,
    DocumentRecord,
    MemoryRule,
    RAGAnswer,
)
from app.ui.theme import pill_style


class KnowledgeView(QWidget):
    """Agentic Hybrid RAG Q&A with clickable PDF citations + Long-Term Business Memory Manager."""

    ask_requested = Signal(str, object)  # question, optional doc_id
    citation_clicked = Signal(str, int, object)  # doc_id, page, bbox
    memory_added = Signal(str, str, str)  # title, category_value, rule_text
    memory_toggled = Signal(str, bool)
    memory_deleted = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("VeriDocView")

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(14)

        title = QLabel("Kho Tri thức & Bộ nhớ Nghiệp vụ")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Tra cứu Agentic RAG đa tài liệu kèm trích dẫn gốc click-to-highlight, kết hợp Trí nhớ dài hạn của tổ chức"
        )
        sub.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(sub)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(10)

        # LEFT: Agentic RAG Q&A
        left_card = QFrame()
        left_card.setObjectName("CalmCard")
        ll = QVBoxLayout(left_card)
        ll.setContentsMargins(16, 14, 16, 14)
        ll.setSpacing(12)

        lsec = QLabel("HỎI ĐÁP TRI THỨC CÓ TRÍCH DẪN (HYBRID BM25 + DENSE RAG)")
        lsec.setObjectName("SectionLabel")
        ll.addWidget(lsec)

        ask_row = QHBoxLayout()
        ask_row.setSpacing(8)
        self.cmb_scope = ComboBox()
        self.cmb_scope.setFixedWidth(210)
        self.cmb_scope.addItem("Toàn bộ kho tài liệu", userData=None)

        self.inp_query = LineEdit()
        self.inp_query.setPlaceholderText("Ví dụ: Hóa đơn HD-2026-0042 chênh bao nhiêu so với PO? Điều khoản phạt của hợp đồng là gì?")
        self.inp_query.returnPressed.connect(self._on_ask)

        self.btn_ask = PrimaryPushButton(FluentIcon.SEARCH, "Tra cứu")
        self.btn_ask.clicked.connect(self._on_ask)

        ask_row.addWidget(self.cmb_scope)
        ask_row.addWidget(self.inp_query, 1)
        ask_row.addWidget(self.btn_ask)
        ll.addLayout(ask_row)

        # Quick prompt pills
        chips = QHBoxLayout()
        chips.setSpacing(6)
        quick_prompts = [
            "Tổng tiền và thuế VAT của hóa đơn là bao nhiêu?",
            "Hợp đồng có điều khoản phạt chậm tiến độ và NDA không?",
            "Chính sách đổi trả hoàn tiền quy định bao nhiêu ngày?",
        ]
        for qp in quick_prompts:
            b = PushButton(qp)
            b.setStyleSheet("font-size: 11px; padding: 4px 10px;")
            b.clicked.connect(lambda _c=False, q=qp: self._run_quick(q))
            chips.addWidget(b)
        chips.addStretch(1)
        ll.addLayout(chips)

        # Answer Area
        self.ans_scroll = QScrollArea()
        self.ans_scroll.setWidgetResizable(True)
        self.ans_container = QWidget()
        self.ans_layout = QVBoxLayout(self.ans_container)
        self.ans_layout.setContentsMargins(2, 4, 6, 10)
        self.ans_layout.setSpacing(10)
        empty = QLabel("Nhập câu hỏi phía trên để Agent phân rã truy vấn, truy xuất bằng chứng và tổng hợp kèm nguồn trích dẫn.")
        empty.setObjectName("PageSubtitle")
        empty.setWordWrap(True)
        self.ans_layout.addWidget(empty)
        self.ans_layout.addStretch(1)
        self.ans_scroll.setWidget(self.ans_container)
        ll.addWidget(self.ans_scroll, 1)

        splitter.addWidget(left_card)

        # RIGHT: Long-Term Business Memory
        right_card = QFrame()
        right_card.setObjectName("CalmCard")
        rl = QVBoxLayout(right_card)
        rl.setContentsMargins(16, 14, 16, 14)
        rl.setSpacing(12)

        rsec = QLabel("BỘ NHỚ DÀI HẠN & QUY TẮC NGHIỆP VỤ (AGENT MEMORY)")
        rsec.setObjectName("SectionLabel")
        rl.addWidget(rsec)

        # Add memory inline card
        add_box = QFrame()
        add_box.setObjectName("SubtleCard")
        al = QVBoxLayout(add_box)
        al.setContentsMargins(12, 10, 12, 10)
        al.setSpacing(8)
        self.mem_title = LineEdit()
        self.mem_title.setPlaceholderText("Tên quy tắc nhớ mới (VD: Kiểm tra hạn thanh toán <= 30 ngày)")
        row_cat = QHBoxLayout()
        self.mem_cat = ComboBox()
        for cat in DocumentCategory:
            self.mem_cat.addItem(cat.display_vi, userData=cat.value)
        self.btn_add_mem = PrimaryPushButton(FluentIcon.ADD, "Lưu quy tắc")
        self.btn_add_mem.clicked.connect(self._on_add_memory)
        row_cat.addWidget(self.mem_cat, 1)
        row_cat.addWidget(self.btn_add_mem)

        self.mem_text = LineEdit()
        self.mem_text.setPlaceholderText("Mô tả quy tắc để Agent áp dụng khi xác minh và trả lời...")

        al.addWidget(self.mem_title)
        al.addWidget(self.mem_text)
        al.addLayout(row_cat)
        rl.addWidget(add_box)

        self.mem_scroll = QScrollArea()
        self.mem_scroll.setWidgetResizable(True)
        self.mem_container = QWidget()
        self.mem_layout = QVBoxLayout(self.mem_container)
        self.mem_layout.setContentsMargins(2, 2, 6, 8)
        self.mem_layout.setSpacing(8)
        self.mem_scroll.setWidget(self.mem_container)
        rl.addWidget(self.mem_scroll, 1)

        splitter.addWidget(right_card)
        splitter.setSizes([660, 440])
        root.addWidget(splitter, 1)

    def set_documents(self, docs: list[DocumentRecord]) -> None:
        current = self.cmb_scope.currentData() if self.cmb_scope.count() else None
        self.cmb_scope.clear()
        self.cmb_scope.addItem("Toàn bộ kho tài liệu", userData=None)
        for d in docs:
            self.cmb_scope.addItem(d.filename, userData=d.id)
        if current:
            idx = self.cmb_scope.findData(current)
            if idx >= 0:
                self.cmb_scope.setCurrentIndex(idx)

    def set_memory_rules(self, rules: list[MemoryRule]) -> None:
        self._clear(self.mem_layout)
        for rule in rules:
            card = QFrame()
            card.setObjectName("SubtleCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 10)
            cl.setSpacing(5)

            top = QHBoxLayout()
            t = QLabel(rule.title)
            t.setStyleSheet("font-weight: 600; font-size: 12px;")
            t.setWordWrap(True)
            top.addWidget(t, 1)

            sw = SwitchButton()
            sw.setChecked(rule.active)
            sw.setOnText("")
            sw.setOffText("")
            sw.checkedChanged.connect(lambda checked, rid=rule.id: self.memory_toggled.emit(rid, checked))
            top.addWidget(sw)

            btn_del = TransparentToolButton(FluentIcon.DELETE)
            btn_del.setToolTip("Xóa quy tắc")
            btn_del.clicked.connect(lambda _c=False, rid=rule.id: self.memory_deleted.emit(rid))
            top.addWidget(btn_del)
            cl.addLayout(top)

            body = QLabel(rule.rule_text)
            body.setObjectName("PageSubtitle")
            body.setWordWrap(True)
            cl.addWidget(body)

            foot = QHBoxLayout()
            c_pill = QLabel(rule.category.display_vi)
            c_pill.setStyleSheet(pill_style("neutral"))
            h_lbl = QLabel(f"Đã dùng {rule.hit_count} lần · {rule.rule_type}")
            h_lbl.setObjectName("MonoMeta")
            foot.addWidget(c_pill)
            foot.addStretch(1)
            foot.addWidget(h_lbl)
            cl.addLayout(foot)

            self.mem_layout.addWidget(card)
        self.mem_layout.addStretch(1)

    def show_answer(self, answer: RAGAnswer) -> None:
        self._clear(self.ans_layout)

        ans_card = QFrame()
        ans_card.setObjectName("SubtleCard")
        al = QVBoxLayout(ans_card)
        al.setContentsMargins(14, 12, 14, 12)
        al.setSpacing(8)

        hdr = QHBoxLayout()
        q_lbl = QLabel(f"Kết quả tra cứu ({answer.duration_ms}ms)")
        q_lbl.setStyleSheet("font-weight: 600; font-size: 13px;")
        conf = QLabel(f"Độ khớp {int(answer.confidence * 100)}%")
        conf.setStyleSheet(pill_style("info"))
        hdr.addWidget(q_lbl, 1)
        hdr.addWidget(conf)
        al.addLayout(hdr)

        body = QLabel(answer.answer)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setStyleSheet("font-size: 13px; line-height: 1.5;")
        al.addWidget(body)

        if answer.sub_queries and len(answer.sub_queries) > 1:
            sq = QLabel("Phân rã truy vấn (ReAct): " + "  |  ".join(answer.sub_queries))
            sq.setObjectName("MonoMeta")
            sq.setWordWrap(True)
            al.addWidget(sq)

        if answer.memory_applied:
            mem = QLabel("Áp dụng bộ nhớ: " + " · ".join(answer.memory_applied))
            mem.setStyleSheet(pill_style("verified"))
            mem.setWordWrap(True)
            al.addWidget(mem)

        self.ans_layout.addWidget(ans_card)

        if answer.citations:
            csec = QLabel("NGUỒN TRÍCH DẪN (BẤM ĐỂ MỞ & TÔ SÁNG TRÊN TÀI LIỆU GỐC)")
            csec.setObjectName("SectionLabel")
            self.ans_layout.addWidget(csec)

            for idx, cit in enumerate(answer.citations, start=1):
                cc = QFrame()
                cc.setObjectName("SubtleCard")
                ccl = QHBoxLayout(cc)
                ccl.setContentsMargins(12, 10, 12, 10)
                ccl.setSpacing(10)

                info = QVBoxLayout()
                info.setSpacing(3)
                head = QLabel(f"[{idx}] {cit.filename} · Trang {cit.page}")
                head.setStyleSheet("font-weight: 600; font-size: 12px;")
                qt = QLabel(f"\"{cit.quote}\"")
                qt.setObjectName("PageSubtitle")
                qt.setWordWrap(True)
                info.addWidget(head)
                info.addWidget(qt)
                ccl.addLayout(info, 1)

                btn_go = PushButton(FluentIcon.LINK, "Soi nguồn")
                btn_go.clicked.connect(
                    lambda _c=False, d=cit.doc_id, p=cit.page, b=cit.bbox: self.citation_clicked.emit(d, p, b)
                )
                ccl.addWidget(btn_go)
                self.ans_layout.addWidget(cc)

        self.ans_layout.addStretch(1)

    def _run_quick(self, q: str) -> None:
        self.inp_query.setText(q)
        self._on_ask()

    def _on_ask(self) -> None:
        q = self.inp_query.text().strip()
        if q:
            self.ask_requested.emit(q, self.cmb_scope.currentData())

    def _on_add_memory(self) -> None:
        t = self.mem_title.text().strip()
        txt = self.mem_text.text().strip()
        cat = self.mem_cat.currentData() or DocumentCategory.GENERAL.value
        if t and txt:
            self.memory_added.emit(t, cat, txt)
            self.mem_title.clear()
            self.mem_text.clear()

    @staticmethod
    def _clear(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
