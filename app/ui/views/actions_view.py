from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import FluentIcon, PrimaryPushButton, PushButton

from app.agents.schemas.models import ActionProposal
from app.mcp_bridge.tools import get_mcp_tool_definitions
from app.ui.theme import pill_style, status_label_vi


class ActionsView(QWidget):
    """Controlled Human-in-the-Loop MCP Approval Gate & Registered Tool Catalog."""

    approve_action = Signal(str)
    reject_action = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("VeriDocView")

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(14)

        title = QLabel("Cổng kiểm duyệt Hành động MCP")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Human-in-the-Loop Approval Gate — Xem trước chính xác mọi tác động ra hệ thống ngoài trước khi cho phép Agent thực thi"
        )
        sub.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(sub)

        # Registered MCP Tools compact banner
        tools_card = QFrame()
        tools_card.setObjectName("CalmCard")
        tl = QVBoxLayout(tools_card)
        tl.setContentsMargins(16, 12, 16, 12)
        tl.setSpacing(8)
        tsec = QLabel("CÔNG CỤ CHUẨN MODEL CONTEXT PROTOCOL (MCP) ĐÃ ĐĂNG KÝ")
        tsec.setObjectName("SectionLabel")
        tl.addWidget(tsec)

        row = QHBoxLayout()
        row.setSpacing(8)
        for tool in get_mcp_tool_definitions():
            pill = QLabel(f"{tool.name}")
            pill.setToolTip(tool.description or "")
            pill.setStyleSheet(pill_style("info"))
            row.addWidget(pill)
        row.addStretch(1)
        tl.addLayout(row)
        root.addWidget(tools_card)

        # Proposals List
        list_card = QFrame()
        list_card.setObjectName("CalmCard")
        ll = QVBoxLayout(list_card)
        ll.setContentsMargins(16, 14, 16, 14)
        ll.setSpacing(10)

        psec = QLabel("HÀNG ĐỢI ĐỀ XUẤT CHỜ DUYỆT & LỊCH SỬ THỰC THI")
        psec.setObjectName("SectionLabel")
        ll.addWidget(psec)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.container = QWidget()
        self.cards_layout = QVBoxLayout(self.container)
        self.cards_layout.setContentsMargins(2, 2, 6, 8)
        self.cards_layout.setSpacing(10)
        self.scroll.setWidget(self.container)
        ll.addWidget(self.scroll, 1)

        root.addWidget(list_card, 1)

    def set_proposals(self, proposals: list[ActionProposal]) -> None:
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not proposals:
            empty = QLabel(
                "Chưa có đề xuất hành động MCP nào. Hãy mở một tài liệu trong Bàn xác minh → tab 'Hành động MCP' để tạo đề xuất."
            )
            empty.setObjectName("PageSubtitle")
            empty.setWordWrap(True)
            self.cards_layout.addWidget(empty)
            self.cards_layout.addStretch(1)
            return

        for prop in proposals:
            card = QFrame()
            card.setObjectName("SubtleCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 12)
            cl.setSpacing(8)

            top = QHBoxLayout()
            t = QLabel(prop.title)
            t.setStyleSheet("font-weight: 600; font-size: 13px;")
            top.addWidget(t, 1)

            tool_lbl = QLabel(f"{prop.server_name} · {prop.tool_name}")
            tool_lbl.setObjectName("MonoMeta")
            top.addWidget(tool_lbl)

            risk_pill = QLabel(status_label_vi(prop.risk_level))
            risk_pill.setStyleSheet(pill_style(prop.risk_level))
            top.addWidget(risk_pill)

            st_pill = QLabel(status_label_vi(prop.status))
            st_pill.setStyleSheet(pill_style(prop.status))
            top.addWidget(st_pill)
            cl.addLayout(top)

            desc = QLabel(prop.description)
            desc.setObjectName("PageSubtitle")
            desc.setWordWrap(True)
            cl.addWidget(desc)

            # Action preview block
            prev_text = "\n".join(f"• {line}" for line in prop.preview_lines)
            prev_lbl = QLabel(prev_text)
            prev_lbl.setObjectName("MonoMeta")
            prev_lbl.setWordWrap(True)
            prev_lbl.setStyleSheet(
                "font-family: 'Cascadia Code', 'Consolas', monospace; font-size: 11px; "
                "padding: 8px 10px; border-radius: 8px; background-color: rgba(37, 99, 235, 0.05);"
            )
            cl.addWidget(prev_lbl)

            if prop.result_summary:
                res = QLabel(f"Kết quả: {prop.result_summary}")
                res.setWordWrap(True)
                res.setStyleSheet("font-size: 12px; font-weight: 500;")
                cl.addWidget(res)

            if prop.status == "pending_approval":
                btn_row = QHBoxLayout()
                btn_row.addStretch(1)
                btn_rej = PushButton(FluentIcon.CLOSE, "Từ chối")
                btn_rej.clicked.connect(lambda _c=False, pid=prop.id: self.reject_action.emit(pid))
                btn_ok = PrimaryPushButton(FluentIcon.ACCEPT, "Phê duyệt & Thực thi")
                btn_ok.clicked.connect(lambda _c=False, pid=prop.id: self.approve_action.emit(pid))
                btn_row.addWidget(btn_rej)
                btn_row.addWidget(btn_ok)
                cl.addLayout(btn_row)

            self.cards_layout.addWidget(card)

        self.cards_layout.addStretch(1)
