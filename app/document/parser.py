from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from app.agents.schemas.models import BoundingBox


@dataclass
class ParsedPage:
    page_number: int  # 1-indexed
    text: str
    width: float = 595.0
    height: float = 842.0


@dataclass
class ParsedDocument:
    file_path: str
    filename: str
    file_type: str
    file_hash: str
    page_count: int
    full_text: str
    pages: list[ParsedPage] = field(default_factory=list)


class DocumentParser:
    """Reads PDF, DOCX, XLSX, TXT/MD, and Image files with source-grounding support."""

    SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".txt", ".md", ".png", ".jpg", ".jpeg"}

    @staticmethod
    def compute_sha256(file_path: str | Path) -> str:
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    @classmethod
    def parse(cls, file_path: str | Path) -> ParsedDocument:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp: {path}")

        ext = path.suffix.lower()
        file_hash = cls.compute_sha256(path)

        if ext == ".pdf":
            return cls._parse_pdf(path, file_hash)
        if ext == ".docx":
            return cls._parse_docx(path, file_hash)
        if ext == ".xlsx":
            return cls._parse_xlsx(path, file_hash)
        if ext in (".txt", ".md"):
            return cls._parse_text(path, file_hash)
        if ext in (".png", ".jpg", ".jpeg"):
            return cls._parse_image(path, file_hash)
        raise ValueError(f"Định dạng tệp chưa được hỗ trợ: {ext}")

    @classmethod
    def _parse_pdf(cls, path: Path, file_hash: str) -> ParsedDocument:
        import pymupdf as fitz  # PyMuPDF

        pages: list[ParsedPage] = []
        with fitz.open(path) as doc:
            for idx, page in enumerate(doc, start=1):
                rect = page.rect
                raw = page.get_text("text").strip()
                text = raw.translate(str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2212": "-"}))
                pages.append(
                    ParsedPage(
                        page_number=idx,
                        text=text,
                        width=float(rect.width),
                        height=float(rect.height),
                    )
                )

        full_text = "\n\n".join(
            f"[Trang {p.page_number}]\n{p.text}" for p in pages if p.text
        )
        return ParsedDocument(
            file_path=str(path),
            filename=path.name,
            file_type="pdf",
            file_hash=file_hash,
            page_count=max(1, len(pages)),
            full_text=full_text,
            pages=pages,
        )

    @classmethod
    def _parse_docx(cls, path: Path, file_hash: str) -> ParsedDocument:
        from docx import Document as DocxDocument

        doc = DocxDocument(str(path))
        blocks: list[str] = []
        for para in doc.paragraphs:
            t = para.text.strip()
            if t:
                blocks.append(t)
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                if any(cells):
                    blocks.append(" | ".join(cells))

        full_text = "\n".join(blocks)
        page = ParsedPage(page_number=1, text=full_text)
        return ParsedDocument(
            file_path=str(path),
            filename=path.name,
            file_type="docx",
            file_hash=file_hash,
            page_count=1,
            full_text=full_text,
            pages=[page],
        )

    @classmethod
    def _parse_xlsx(cls, path: Path, file_hash: str) -> ParsedDocument:
        import openpyxl

        wb = openpyxl.load_workbook(str(path), data_only=True)
        pages: list[ParsedPage] = []
        for idx, sheet_name in enumerate(wb.sheetnames, start=1):
            ws = wb[sheet_name]
            lines = [f"Sheet: {sheet_name}"]
            for row in ws.iter_rows(values_only=True):
                vals = [str(v).strip() for v in row if v is not None and str(v).strip() != ""]
                if vals:
                    lines.append(" | ".join(vals))
            pages.append(ParsedPage(page_number=idx, text="\n".join(lines)))

        full_text = "\n\n".join(p.text for p in pages)
        return ParsedDocument(
            file_path=str(path),
            filename=path.name,
            file_type="xlsx",
            file_hash=file_hash,
            page_count=max(1, len(pages)),
            full_text=full_text,
            pages=pages,
        )

    @classmethod
    def _parse_text(cls, path: Path, file_hash: str) -> ParsedDocument:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        return ParsedDocument(
            file_path=str(path),
            filename=path.name,
            file_type=path.suffix.lstrip("."),
            file_hash=file_hash,
            page_count=1,
            full_text=text,
            pages=[ParsedPage(page_number=1, text=text)],
        )

    @classmethod
    def _parse_image(cls, path: Path, file_hash: str) -> ParsedDocument:
        from PIL import Image

        with Image.open(path) as img:
            w, h = img.size
        note = (
            f"[Tài liệu hình ảnh: {path.name} ({w}x{h}px)]\n"
            "Sử dụng Vision LLM (Gemini/OpenAI/Claude) hoặc OCR để bóc tách nội dung chi tiết."
        )
        return ParsedDocument(
            file_path=str(path),
            filename=path.name,
            file_type=path.suffix.lstrip("."),
            file_hash=file_hash,
            page_count=1,
            full_text=note,
            pages=[ParsedPage(page_number=1, text=note, width=float(w), height=float(h))],
        )

    @staticmethod
    def locate_quote_bbox(
        file_path: str | Path,
        quote: str,
        preferred_page: int = 1,
    ) -> Optional[BoundingBox]:
        """Find exact PDF bounding box for a quote or extracted value for visual grounding."""
        path = Path(file_path)
        if not path.exists() or path.suffix.lower() != ".pdf" or not quote or not quote.strip():
            return None

        import pymupdf as fitz

        candidates = [quote.strip()]
        if len(quote.strip()) > 48:
            candidates.append(quote.strip()[:48])
        tokens = [t for t in quote.strip().split() if len(t) >= 3]
        if len(tokens) >= 2:
            candidates.append(" ".join(tokens[:4]))

        try:
            with fitz.open(path) as doc:
                order = list(range(len(doc)))
                if 1 <= preferred_page <= len(doc):
                    idx = preferred_page - 1
                    order.remove(idx)
                    order.insert(0, idx)

                for page_idx in order:
                    page = doc[page_idx]
                    for q in candidates:
                        rects = page.search_for(q)
                        if rects:
                            r = rects[0]
                            pr = page.rect
                            return BoundingBox(
                                page=page_idx + 1,
                                x0=float(r.x0),
                                y0=float(r.y0),
                                x1=float(r.x1),
                                y1=float(r.y1),
                                page_width=float(pr.width),
                                page_height=float(pr.height),
                            )
        except Exception:
            return None
        return None

    @staticmethod
    def render_pdf_page_png(file_path: str | Path, page_number: int = 1, zoom: float = 1.6) -> tuple[bytes, float, float]:
        """Render a PDF page to crisp PNG bytes and return (png_bytes, page_width_pt, page_height_pt)."""
        import pymupdf as fitz

        with fitz.open(file_path) as doc:
            idx = max(0, min(page_number - 1, len(doc) - 1))
            page = doc[idx]
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            pr = page.rect
            return pix.tobytes("png"), float(pr.width), float(pr.height)
