from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    ComboBox,
    DoubleSpinBox,
    FluentIcon,
    LineEdit,
    PasswordLineEdit,
    PrimaryPushButton,
    SpinBox,
    SwitchButton,
)

from app.config import AppSettings


class SettingsView(QWidget):
    """Clean Settings view for Multi-Provider LLM config, Agent Guardrails, and Fluent Theme."""

    settings_saved = Signal(object)  # AppSettings

    def __init__(self, settings: AppSettings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("VeriDocView")
        self._settings = settings

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(14)

        hdr = QHBoxLayout()
        hl = QVBoxLayout()
        hl.setSpacing(3)
        title = QLabel("Cài đặt Hệ thống & Nền tảng Agent")
        title.setObjectName("PageTitle")
        sub = QLabel("Cấu hình nhà cung cấp Model AI (Gemini / OpenAI / Claude / Ollama), ngưỡng kiểm soát và giao diện")
        sub.setObjectName("PageSubtitle")
        hl.addWidget(title)
        hl.addWidget(sub)
        hdr.addLayout(hl, 1)

        self.btn_save = PrimaryPushButton(FluentIcon.SAVE, "Lưu cấu hình")
        self.btn_save.clicked.connect(self._on_save)
        hdr.addWidget(self.btn_save)
        root.addLayout(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 8, 16)
        bl.setSpacing(14)

        # Card 1: LLM Provider
        c1 = QFrame()
        c1.setObjectName("CalmCard")
        f1 = QFormLayout(c1)
        f1.setContentsMargins(20, 18, 20, 18)
        f1.setSpacing(12)

        sec1 = QLabel("NHÀ CUNG CẤP MODEL AI (BYOK + LOCAL OLLAMA)")
        sec1.setObjectName("SectionLabel")
        f1.addRow(sec1)

        self.cmb_provider = ComboBox()
        providers = [
            ("Gemini API (Khuyến nghị)", "gemini"),
            ("OpenAI API", "openai"),
            ("Anthropic Claude API", "anthropic"),
            ("Ollama Local (Chạy offline trên máy)", "ollama"),
            ("Local Deterministic Engine (Không cần API)", "local_rule"),
        ]
        for label, val in providers:
            self.cmb_provider.addItem(label, userData=val)
        f1.addRow("Provider mặc định:", self.cmb_provider)

        self.inp_gemini_key = PasswordLineEdit()
        self.inp_gemini_key.setPlaceholderText("Dán Gemini API Key (để trống sẽ tự dùng Local Fallback)")
        self.inp_gemini_model = LineEdit()
        f1.addRow("Gemini API Key:", self.inp_gemini_key)
        f1.addRow("Gemini Model:", self.inp_gemini_model)

        self.inp_openai_key = PasswordLineEdit()
        self.inp_openai_model = LineEdit()
        f1.addRow("OpenAI API Key:", self.inp_openai_key)
        f1.addRow("OpenAI Model:", self.inp_openai_model)

        self.inp_claude_key = PasswordLineEdit()
        self.inp_claude_model = LineEdit()
        f1.addRow("Claude API Key:", self.inp_claude_key)
        f1.addRow("Claude Model:", self.inp_claude_model)

        self.inp_ollama_url = LineEdit()
        self.inp_ollama_model = LineEdit()
        f1.addRow("Ollama Base URL:", self.inp_ollama_url)
        f1.addRow("Ollama Model:", self.inp_ollama_model)
        bl.addWidget(c1)

        # Card 2: Agent Control & Guardrails
        c2 = QFrame()
        c2.setObjectName("CalmCard")
        f2 = QFormLayout(c2)
        f2.setContentsMargins(20, 18, 20, 18)
        f2.setSpacing(12)

        sec2 = QLabel("KIỂM SOÁT AGENT & GIAO DIỆN")
        sec2.setObjectName("SectionLabel")
        f2.addRow(sec2)

        self.cmb_theme = ComboBox()
        self.cmb_theme.addItem("Sáng dịu (Calm Light · Khuyến nghị)", userData="light")
        self.cmb_theme.addItem("Tối êm mắt (Slate Dark)", userData="dark")
        f2.addRow("Chế độ giao diện:", self.cmb_theme)

        self.spin_thresh = DoubleSpinBox()
        self.spin_thresh.setRange(0.5, 1.0)
        self.spin_thresh.setSingleStep(0.05)
        f2.addRow("Ngưỡng độ tin cậy tự đánh dấu Đạt:", self.spin_thresh)

        self.spin_reflexion = SpinBox()
        self.spin_reflexion.setRange(0, 3)
        f2.addRow("Số vòng tự phản biện (Reflexion):", self.spin_reflexion)

        self.sw_memory = SwitchButton()
        self.sw_memory.setOnText("Bật")
        self.sw_memory.setOffText("Tắt")
        f2.addRow("Áp dụng Bộ nhớ dài hạn:", self.sw_memory)

        self.sw_approval = SwitchButton()
        self.sw_approval.setOnText("Bắt buộc duyệt")
        self.sw_approval.setOffText("Tự do")
        f2.addRow("Cổng phê duyệt cho Hành động MCP:", self.sw_approval)

        bl.addWidget(c2)
        bl.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        self.load_settings(settings)

    def load_settings(self, s: AppSettings) -> None:
        self._settings = s
        idx = self.cmb_provider.findData(s.provider)
        if idx >= 0:
            self.cmb_provider.setCurrentIndex(idx)
        self.inp_gemini_key.setText(s.gemini_api_key)
        self.inp_gemini_model.setText(s.gemini_model)
        self.inp_openai_key.setText(s.openai_api_key)
        self.inp_openai_model.setText(s.openai_model)
        self.inp_claude_key.setText(s.anthropic_api_key)
        self.inp_claude_model.setText(s.anthropic_model)
        self.inp_ollama_url.setText(s.ollama_base_url)
        self.inp_ollama_model.setText(s.ollama_model)

        t_idx = self.cmb_theme.findData(s.theme_mode)
        if t_idx >= 0:
            self.cmb_theme.setCurrentIndex(t_idx)
        self.spin_thresh.setValue(s.auto_approve_threshold)
        self.spin_reflexion.setValue(s.max_reflexion_rounds)
        self.sw_memory.setChecked(s.enable_long_term_memory)
        self.sw_approval.setChecked(s.require_approval_for_actions)

    def _on_save(self) -> None:
        updated = AppSettings(
            provider=self.cmb_provider.currentData() or "gemini",
            gemini_api_key=self.inp_gemini_key.text().strip(),
            gemini_model=self.inp_gemini_model.text().strip() or "gemini-2.5-flash",
            openai_api_key=self.inp_openai_key.text().strip(),
            openai_model=self.inp_openai_model.text().strip() or "gpt-4o-mini",
            anthropic_api_key=self.inp_claude_key.text().strip(),
            anthropic_model=self.inp_claude_model.text().strip() or "claude-3-5-sonnet-latest",
            ollama_base_url=self.inp_ollama_url.text().strip() or "http://localhost:11434",
            ollama_model=self.inp_ollama_model.text().strip() or "qwen2.5:7b",
            theme_mode=self.cmb_theme.currentData() or "light",
            auto_approve_threshold=float(self.spin_thresh.value()),
            max_reflexion_rounds=int(self.spin_reflexion.value()),
            enable_long_term_memory=self.sw_memory.isChecked(),
            require_approval_for_actions=self.sw_approval.isChecked(),
        )
        self.settings_saved.emit(updated)
