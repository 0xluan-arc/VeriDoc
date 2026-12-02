from __future__ import annotations

from PySide6.QtGui import QColor
from qfluentwidgets import Theme, setTheme, setThemeColor


class Palette:
    """Calm Precision design tokens inspired by Linear, Craft, Notion & Windows 11 Fluent."""

    ACCENT = "#2563EB"
    ACCENT_SOFT = "#EFF6FF"
    ACCENT_BORDER = "#BFDBFE"

    # Light mode surfaces (default)
    BG_LIGHT = "#F6F7F9"
    SURFACE_LIGHT = "#FFFFFF"
    SURFACE_SUBTLE_LIGHT = "#F9FAFB"
    BORDER_LIGHT = "#E6E9EF"
    TEXT_PRIMARY_LIGHT = "#14171F"
    TEXT_SECONDARY_LIGHT = "#5C6475"
    TEXT_MUTED_LIGHT = "#8891A4"

    # Dark mode surfaces
    BG_DARK = "#111318"
    SURFACE_DARK = "#181C24"
    SURFACE_SUBTLE_DARK = "#1E232E"
    BORDER_DARK = "#272D3B"
    TEXT_PRIMARY_DARK = "#F1F5F9"
    TEXT_SECONDARY_DARK = "#9BA4B5"
    TEXT_MUTED_DARK = "#6B7488"

    # Semantic pastel tones
    OK_BG = "#ECFDF5"
    OK_FG = "#047857"
    OK_BD = "#A7F3D0"

    WARN_BG = "#FFFBEB"
    WARN_FG = "#B45309"
    WARN_BD = "#FDE68A"

    ERR_BG = "#FEF2F2"
    ERR_FG = "#B91C1C"
    ERR_BD = "#FECACA"

    INFO_BG = "#EFF6FF"
    INFO_FG = "#1D4ED8"
    INFO_BD = "#BFDBFE"

    NEUTRAL_BG = "#F1F5F9"
    NEUTRAL_FG = "#475569"
    NEUTRAL_BD = "#E2E8F0"


def apply_app_theme(mode: str = "light", accent: str = Palette.ACCENT) -> None:
    setTheme(Theme.DARK if mode == "dark" else Theme.LIGHT)
    setThemeColor(QColor(accent))


def build_global_qss(is_dark: bool) -> str:
    bg = Palette.BG_DARK if is_dark else Palette.BG_LIGHT
    surface = Palette.SURFACE_DARK if is_dark else Palette.SURFACE_LIGHT
    subtle = Palette.SURFACE_SUBTLE_DARK if is_dark else Palette.SURFACE_SUBTLE_LIGHT
    border = Palette.BORDER_DARK if is_dark else Palette.BORDER_LIGHT
    txt = Palette.TEXT_PRIMARY_DARK if is_dark else Palette.TEXT_PRIMARY_LIGHT
    sub = Palette.TEXT_SECONDARY_DARK if is_dark else Palette.TEXT_SECONDARY_LIGHT
    muted = Palette.TEXT_MUTED_DARK if is_dark else Palette.TEXT_MUTED_LIGHT

    return f"""
    QWidget#VeriDocView {{
        background-color: {bg};
        color: {txt};
        font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QFrame#CalmCard {{
        background-color: {surface};
        border: 1px solid {border};
        border-radius: 12px;
    }}
    QFrame#SubtleCard {{
        background-color: {subtle};
        border: 1px solid {border};
        border-radius: 10px;
    }}
    QFrame#DropZone {{
        background-color: {surface};
        border: 1.5px dashed {border};
        border-radius: 14px;
    }}
    QFrame#DropZone:hover {{
        border-color: {Palette.ACCENT};
        background-color: {subtle};
    }}
    QLabel#PageTitle {{
        font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif;
        font-size: 22px;
        font-weight: 600;
        color: {txt};
    }}
    QLabel#PageSubtitle {{
        font-size: 13px;
        color: {sub};
    }}
    QLabel#SectionLabel {{
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.6px;
        color: {muted};
    }}
    QLabel#StatValue {{
        font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif;
        font-size: 24px;
        font-weight: 600;
        color: {txt};
    }}
    QLabel#StatLabel {{
        font-size: 12px;
        color: {sub};
    }}
    QLabel#MonoMeta {{
        font-family: "Cascadia Code", "Consolas", monospace;
        font-size: 11px;
        color: {sub};
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}
    QSplitter::handle {{
        background-color: {border};
        width: 1px;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 4px 1px 4px 1px;
    }}
    QScrollBar::handle:vertical {{
        background: {border};
        min-height: 28px;
        border-radius: 3px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 7px;
        margin: 1px 4px 1px 4px;
    }}
    QScrollBar::handle:horizontal {{
        background: {border};
        min-width: 28px;
        border-radius: 3px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    """


def pill_style(kind: str) -> str:
    styles = {
        "verified": (Palette.OK_BG, Palette.OK_FG, Palette.OK_BD),
        "approved": (Palette.OK_BG, Palette.OK_FG, Palette.OK_BD),
        "matched": (Palette.OK_BG, Palette.OK_FG, Palette.OK_BD),
        "executed": (Palette.OK_BG, Palette.OK_FG, Palette.OK_BD),
        "human_approved": (Palette.OK_BG, Palette.OK_FG, Palette.OK_BD),
        "human_edited": (Palette.INFO_BG, Palette.INFO_FG, Palette.INFO_BD),
        "warning": (Palette.WARN_BG, Palette.WARN_FG, Palette.WARN_BD),
        "needs_review": (Palette.WARN_BG, Palette.WARN_FG, Palette.WARN_BD),
        "pending_approval": (Palette.WARN_BG, Palette.WARN_FG, Palette.WARN_BD),
        "medium": (Palette.WARN_BG, Palette.WARN_FG, Palette.WARN_BD),
        "failed": (Palette.ERR_BG, Palette.ERR_FG, Palette.ERR_BD),
        "error": (Palette.ERR_BG, Palette.ERR_FG, Palette.ERR_BD),
        "conflict": (Palette.ERR_BG, Palette.ERR_FG, Palette.ERR_BD),
        "rejected": (Palette.ERR_BG, Palette.ERR_FG, Palette.ERR_BD),
        "policy_violation": (Palette.ERR_BG, Palette.ERR_FG, Palette.ERR_BD),
        "high": (Palette.ERR_BG, Palette.ERR_FG, Palette.ERR_BD),
        "info": (Palette.INFO_BG, Palette.INFO_FG, Palette.INFO_BD),
        "low": (Palette.OK_BG, Palette.OK_FG, Palette.OK_BD),
    }
    bg, fg, bd = styles.get(kind, (Palette.NEUTRAL_BG, Palette.NEUTRAL_FG, Palette.NEUTRAL_BD))
    return (
        f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
        "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 600;"
    )


def status_label_vi(status: str) -> str:
    mapping = {
        "new": "Mới nạp",
        "processing": "Đang xử lý",
        "needs_review": "Cần rà soát",
        "verified": "Đã xác minh",
        "approved": "Đã phê duyệt",
        "rejected": "Từ chối",
        "human_approved": "Đã duyệt",
        "human_edited": "Đã hiệu chỉnh",
        "warning": "Cảnh báo",
        "failed": "Lỗi xác minh",
        "pending": "Chưa có dữ liệu",
        "matched": "Khớp chuẩn",
        "mismatch": "Sai lệch",
        "missing": "Thiếu dữ liệu",
        "policy_violation": "Vi phạm chính sách",
        "conflict": "Có xung đột",
        "pending_approval": "Chờ phê duyệt",
        "executed": "Đã thực thi",
        "low": "Rủi ro thấp",
        "medium": "Rủi ro vừa",
        "high": "Rủi ro cao",
    }
    return mapping.get(status, status)
