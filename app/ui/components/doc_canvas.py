from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import FluentIcon, ToolButton, TransparentToolButton

from app.agents.schemas.models import BoundingBox, DocumentRecord
from app.document.parser import DocumentParser


class _PageImageLabel(QLabel):
    """Draws rendered PDF page with a crisp translucent source-grounding highlight box."""

    def __init__(self) -> None:
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._base_pixmap: Optional[QPixmap] = None
        self._highlight_bbox: Optional[BoundingBox] = None
        self._page_w_pt: float = 595.0
        self._page_h_pt: float = 842.0

    def set_page_pixmap(
        self,
        pixmap: QPixmap,
        page_w_pt: float,
        page_h_pt: float,
        highlight_bbox: Optional[BoundingBox] = None,
    ) -> None:
        self._base_pixmap = pixmap
        self._page_w_pt = max(1.0, page_w_pt)
        self._page_h_pt = max(1.0, page_h_pt)
        self._highlight_bbox = highlight_bbox
        self._redraw()

    def set_highlight(self, bbox: Optional[BoundingBox]) -> None:
        self._highlight_bbox = bbox
        self._redraw()

    def _redraw(self) -> None:
        if self._base_pixmap is None:
            return
        canvas = QPixmap(self._base_pixmap)
        if self._highlight_bbox is not None:
            b = self._highlight_bbox
            sx = canvas.width() / max(1.0, b.page_width or self._page_w_pt)
            sy = canvas.height() / max(1.0, b.page_height or self._page_h_pt)
            rect = QRectF(
                max(0.0, b.x0 * sx - 4),
                max(0.0, b.y0 * sy - 3),
                max(18.0, (b.x1 - b.x0) * sx + 8),
                max(16.0, (b.y1 - b.y0) * sy + 6),
            )
            painter = QPainter(canvas)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QColor(37, 99, 235, 48))
            painter.setPen(QPen(QColor(37, 99, 235, 220), 2.0))
            painter.drawRoundedRect(rect, 5, 5)
            painter.end()
        self.setPixmap(canvas)


class DocumentCanvas(QFrame):
    """Interactive PDF / Document Viewer with zoom, page navigation, and bounding-box source highlight."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("CalmCard")
        self._doc: Optional[DocumentRecord] = None
        self._page: int = 1
        self._zoom: float = 1.35
        self._highlight: Optional[BoundingBox] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 14)
        layout.setSpacing(10)

        # Clean minimal toolbar
        bar = QHBoxLayout()
        bar.setSpacing(6)

        self.title_lbl = QLabel("Chưa chọn tài liệu")
        self.title_lbl.setStyleSheet("font-weight: 600; font-size: 13px;")
        bar.addWidget(self.title_lbl, 1)

        self.btn_prev = TransparentToolButton(FluentIcon.CARE_LEFT_SOLID)
        self.btn_prev.setToolTip("Trang trước")
        self.btn_prev.clicked.connect(self._prev_page)

        self.page_lbl = QLabel("1 / 1")
        self.page_lbl.setObjectName("MonoMeta")

        self.btn_next = TransparentToolButton(FluentIcon.CARE_RIGHT_SOLID)
        self.btn_next.setToolTip("Trang sau")
        self.btn_next.clicked.connect(self._next_page)

        self.btn_zoom_out = TransparentToolButton(FluentIcon.ZOOM_OUT)
        self.btn_zoom_out.setToolTip("Thu nhỏ")
        self.btn_zoom_out.clicked.connect(self._zoom_out)

        self.zoom_lbl = QLabel("135%")
        self.zoom_lbl.setObjectName("MonoMeta")

        self.btn_zoom_in = TransparentToolButton(FluentIcon.ZOOM_IN)
        self.btn_zoom_in.setToolTip("Phóng to")
        self.btn_zoom_in.clicked.connect(self._zoom_in)

        for w in (self.btn_prev, self.page_lbl, self.btn_next, self.btn_zoom_out, self.zoom_lbl, self.btn_zoom_in):
            bar.addWidget(w)

        layout.addLayout(bar)

        # Scrollable PDF canvas
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.page_widget = _PageImageLabel()
        self.page_widget.setText("Chọn một tài liệu từ Hộp tài liệu để xem và kiểm duyệt.")
        self.scroll.setWidget(self.page_widget)
        layout.addWidget(self.scroll, 1)

        # Clean fallback reader for DOCX / XLSX / TXT
        self.text_viewer = QTextBrowser()
        self.text_viewer.setStyleSheet(
            "QTextBrowser { border: none; padding: 12px; font-size: 13px; line-height: 1.6; }"
        )
        self.text_viewer.hide()
        layout.addWidget(self.text_viewer, 1)

    def load_document(self, doc: DocumentRecord) -> None:
        self._doc = doc
        self._page = 1
        self._highlight = None
        self.title_lbl.setText(f"{doc.filename}  ·  {doc.category.display_vi}")
        self._render_current()

    def highlight_source(self, page: int, bbox: Optional[BoundingBox], quote: str = "") -> None:
        if not self._doc:
            return
        self._page = max(1, min(page, self._doc.page_count))
        self._highlight = bbox
        self._render_current()
        if self._doc.file_type != "pdf" and quote:
            self._highlight_text_fallback(quote)

    def _render_current(self) -> None:
        if not self._doc:
            return
        self.page_lbl.setText(f"{self._page} / {self._doc.page_count}")
        self.zoom_lbl.setText(f"{int(self._zoom * 100)}%")

        path = Path(self._doc.file_path)
        if self._doc.file_type == "pdf" and path.exists():
            self.text_viewer.hide()
            self.scroll.show()
            try:
                png_bytes, pw, ph = DocumentParser.render_pdf_page_png(path, self._page, self._zoom)
                img = QImage.fromData(png_bytes)
                pix = QPixmap.fromImage(img)
                active_bbox = self._highlight if (self._highlight and self._highlight.page == self._page) else None
                self.page_widget.set_page_pixmap(pix, pw, ph, active_bbox)
                return
            except Exception as exc:
                self.page_widget.setText(f"Không thể hiển thị PDF: {exc}")
                return

        if self._doc.file_type in ("png", "jpg", "jpeg") and path.exists():
            self.text_viewer.hide()
            self.scroll.show()
            pix = QPixmap(str(path))
            scaled = pix.scaledToWidth(int(540 * self._zoom), Qt.TransformationMode.SmoothTransformation)
            self.page_widget.set_page_pixmap(scaled, float(pix.width()), float(pix.height()), None)
            return

        # Text / DOCX / XLSX clean editorial view
        self.scroll.hide()
        self.text_viewer.show()
        self._render_text_html(self._doc.raw_text)

    def _render_text_html(self, text: str, highlight_quote: str = "") -> None:
        import html

        safe = html.escape(text)
        if highlight_quote.strip():
            esc_q = html.escape(highlight_quote.strip())
            safe = safe.replace(
                esc_q,
                f'<span style="background-color:#DBEAFE; color:#1E40AF; padding:1px 3px; border-radius:4px;">{esc_q}</span>',
            )
        self.text_viewer.setHtml(
            f'<div style="font-family: Segoe UI Variable Text, Segoe UI, sans-serif; '
            f'font-size: 13px; line-height: 1.65; white-space: pre-wrap;">{safe}</div>'
        )

    def _highlight_text_fallback(self, quote: str) -> None:
        if self._doc:
            self._render_text_html(self._doc.raw_text, highlight_quote=quote)

    def _prev_page(self) -> None:
        if self._doc and self._page > 1:
            self._page -= 1
            self._render_current()

    def _next_page(self) -> None:
        if self._doc and self._page < self._doc.page_count:
            self._page += 1
            self._render_current()

    def _zoom_in(self) -> None:
        self._zoom = min(2.2, round(self._zoom + 0.15, 2))
        self._render_current()

    def _zoom_out(self) -> None:
        self._zoom = max(0.75, round(self._zoom - 0.15, 2))
        self._render_current()
