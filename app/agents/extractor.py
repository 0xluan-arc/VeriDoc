from __future__ import annotations

import re
import time
from typing import Any

from app.agents.llm_gateway import LLMGateway
from app.agents.schemas.models import (
    AgentTraceStep,
    DocumentCategory,
    ExtractedField,
)
from app.agents.schemas.registry import FieldSpec, get_schema_for_category
from app.document.parser import DocumentParser, ParsedDocument


class DocumentRouterAndExtractor:
    """Routes document to domain schema and extracts structured fields with visual grounding."""

    CATEGORY_KEYWORDS: list[tuple[DocumentCategory, list[str]]] = [
        (DocumentCategory.INVOICE, ["hóa đơn", "hoa don", "invoice", "gtgt", "vat", "mẫu số", "ký hiệu hóa đơn"]),
        (DocumentCategory.PURCHASE_ORDER, ["đơn đặt hàng", "purchase order", "mã po", "po-", "phiếu đặt hàng"]),
        (DocumentCategory.DELIVERY_NOTE, ["biên bản giao nhận", "phiếu giao hàng", "delivery note", "bàn giao hàng"]),
        (DocumentCategory.ADDENDUM, ["phụ lục hợp đồng", "phụ lục số", "addendum"]),
        (DocumentCategory.INTERNAL_POLICY, ["chính sách nội bộ", "quy định nội bộ", "quy chế phê duyệt", "internal policy", "hạn mức phê duyệt"]),
        (DocumentCategory.SERVICE_POLICY, ["chính sách dịch vụ", "chính sách đổi trả", "chính sách hoàn tiền", "service policy", "quy định cskh"]),
        (DocumentCategory.CONTRACT, ["hợp đồng", "contract", "bên a", "bên b", "điều khoản thanh toán"]),
        (DocumentCategory.COMPLAINT, ["đơn khiếu nại", "khiếu nại", "complaint", "yêu cầu bồi hoàn", "yêu cầu hoàn tiền"]),
        (DocumentCategory.CUSTOMER_CASE, ["hồ sơ khách hàng", "phiếu yêu cầu hỗ trợ", "customer case", "ticket"]),
    ]

    def __init__(self, llm: LLMGateway) -> None:
        self.llm = llm

    def route(self, parsed: ParsedDocument) -> tuple[DocumentCategory, AgentTraceStep]:
        t0 = time.perf_counter()
        lower_text = f"{parsed.filename}\n{parsed.full_text[:4000]}".lower()

        best_cat = DocumentCategory.GENERAL
        best_score = 0
        matched_terms: list[str] = []

        for cat, keywords in self.CATEGORY_KEYWORDS:
            hits = [kw for kw in keywords if kw in lower_text]
            score = len(hits)
            # Prioritize specific phrases
            if cat == DocumentCategory.ADDENDUM and "phụ lục" in lower_text:
                score += 2
            if cat == DocumentCategory.SERVICE_POLICY and ("đổi trả" in lower_text or "hoàn tiền" in lower_text) and "chính sách" in lower_text:
                score += 2
            if cat == DocumentCategory.INTERNAL_POLICY and ("quy định" in lower_text or "chính sách" in lower_text) and "phê duyệt" in lower_text:
                score += 2
            if score > best_score:
                best_score = score
                best_cat = cat
                matched_terms = hits

        tok_in, tok_out = 0, 0
        if best_score == 0 and self.llm.settings.has_live_llm():
            cats = [c.value for c in DocumentCategory]
            resp = self.llm.complete(
                "Phân loại tài liệu vào đúng 1 category trong danh sách và trả về JSON {\"category\": \"...\", \"reason\": \"...\"}.",
                f"Danh sách category: {cats}\n\nNội dung:\n{parsed.full_text[:3000]}",
                expect_json=True,
            )
            tok_in, tok_out = resp.tokens_in, resp.tokens_out
            if resp.parsed_json and resp.parsed_json.get("category") in cats:
                best_cat = DocumentCategory(resp.parsed_json["category"])

        trace = AgentTraceStep(
            step_name="Route · Phân loại tài liệu & Chọn Schema",
            agent="RouterAgent",
            status="completed",
            duration_ms=int((time.perf_counter() - t0) * 1000),
            tokens_in=tok_in,
            tokens_out=tok_out,
            summary=f"Phân loại: {best_cat.display_vi} ({best_cat.domain_pack})",
            reasoning=f"Khớp tín hiệu từ khóa: {', '.join(matched_terms[:4]) if matched_terms else 'phân tích ngữ nghĩa'}.",
        )
        return best_cat, trace

    def extract(
        self, parsed: ParsedDocument, category: DocumentCategory
    ) -> tuple[list[ExtractedField], str, AgentTraceStep]:
        t0 = time.perf_counter()
        specs = get_schema_for_category(category)

        llm_fields: dict[str, dict[str, Any]] = {}
        summary = ""
        tok_in, tok_out = 0, 0
        provider_used = "local_rule"

        if self.llm.settings.has_live_llm():
            schema_desc = "\n".join(
                f'- "{s.key}" ({s.label}, type={s.field_type}, required={s.required}): {s.description}'
                for s in specs
            )
            sys_prompt = (
                "Bạn là Extractor Agent của hệ thống xác minh tài liệu VeriDoc. "
                "Trích xuất chính xác dữ liệu từ văn bản gốc theo schema, không suy đoán hay tự sửa sai số liệu của tài liệu gốc. "
                "Trả về JSON theo cấu trúc:\n"
                '{"summary": "tóm tắt 1-2 câu bằng tiếng Việt", '
                '"fields": {"<key>": {"value": "...", "confidence": 0.95, "source_quote": "trích đoạn ngắn chính xác từ tài liệu", "page": 1}}}'
            )
            user_prompt = (
                f"Loại tài liệu: {category.display_vi}\n"
                f"Schema cần trích xuất:\n{schema_desc}\n\n"
                f"Văn bản tài liệu:\n{parsed.full_text[:10000]}"
            )
            resp = self.llm.complete(sys_prompt, user_prompt, expect_json=True, temperature=0.05)
            tok_in, tok_out = resp.tokens_in, resp.tokens_out
            provider_used = resp.provider_used
            if not resp.is_fallback and resp.parsed_json:
                summary = str(resp.parsed_json.get("summary", "")).strip()
                raw_fields = resp.parsed_json.get("fields", {})
                if isinstance(raw_fields, dict):
                    llm_fields = raw_fields

        # Local deterministic extraction (used as fallback or to fill missing fields)
        local_map = self._extract_local_fields(parsed, specs)

        results: list[ExtractedField] = []
        grounded_count = 0
        for spec in specs:
            llm_item = llm_fields.get(spec.key) if isinstance(llm_fields.get(spec.key), dict) else None
            local_item = local_map.get(spec.key)

            if llm_item and str(llm_item.get("value", "")).strip() != "":
                val = llm_item.get("value")
                conf = float(llm_item.get("confidence", 0.9))
                quote = str(llm_item.get("source_quote", str(val)))
                page = int(llm_item.get("page", 1) or 1)
            elif local_item:
                val = local_item["value"]
                conf = float(local_item["confidence"])
                quote = str(local_item["source_quote"])
                page = int(local_item.get("page", 1))
            else:
                val = ""
                conf = 0.0
                quote = ""
                page = 1

            bbox = None
            if quote or str(val).strip():
                bbox = DocumentParser.locate_quote_bbox(
                    parsed.file_path, quote or str(val), preferred_page=page
                )
                if bbox is None and str(val).strip():
                    bbox = DocumentParser.locate_quote_bbox(
                        parsed.file_path, str(val), preferred_page=page
                    )
                if bbox is not None:
                    page = bbox.page
                    grounded_count += 1

            results.append(
                ExtractedField(
                    key=spec.key,
                    label=spec.label,
                    value=val,
                    field_type=spec.field_type,
                    confidence=round(max(0.0, min(1.0, conf)), 2),
                    source_quote=quote[:180],
                    page=page,
                    bbox=bbox,
                    required=spec.required,
                )
            )

        if not summary:
            non_empty = [f"{f.label}: {f.value}" for f in results if str(f.value).strip()][:3]
            summary = f"{category.display_vi} — " + (" · ".join(non_empty) if non_empty else parsed.filename)

        filled = sum(1 for f in results if str(f.value).strip())
        trace = AgentTraceStep(
            step_name="Extract · Bóc tách Schema & Neo tọa độ nguồn",
            agent="ExtractorAgent",
            status="completed",
            duration_ms=int((time.perf_counter() - t0) * 1000),
            tokens_in=tok_in,
            tokens_out=tok_out,
            summary=f"Đã trích xuất {filled}/{len(results)} trường ({grounded_count} trường neo được tọa độ PDF) qua {provider_used}.",
            reasoning="Áp dụng Pydantic schema chuyên biệt cho nhóm tài liệu kết hợp định vị source-quote bbox trên trang gốc.",
        )
        return results, summary, trace

    def _extract_local_fields(
        self, parsed: ParsedDocument, specs: list[FieldSpec]
    ) -> dict[str, dict[str, Any]]:
        """Rich local pattern extractor supporting Vietnamese & English business documents."""
        patterns: dict[str, list[str]] = {
            "document_number": [
                r"(?:số hóa đơn|số hđ|số chứng từ|số hợp đồng|số đơn đặt hàng|số po|số biên bản|mã quy định|mã chính sách|số phụ lục|invoice no\.?|po no\.?|contract no\.?)\s*[:#\-]\s*([^\n|]+)",
                r"(?:số|mã văn bản)\s*[:#]\s*([A-Z0-9\-/_]{3,32})",
            ],
            "case_number": [
                r"(?:mã hồ sơ|mã khiếu nại|mã yêu cầu|ticket|case id)\s*[:#\-]\s*([^\n|]+)",
            ],
            "issue_date": [
                r"(?:ngày lập|ngày xuất|ngày ký|ngày đặt hàng|ngày giao nhận|ngày tiếp nhận|ngày khiếu nại|ngày ban hành|issue date|date)\s*[:\-]\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{2}-\d{2})",
            ],
            "effective_date": [
                r"(?:ngày hiệu lực|có hiệu lực từ|ngày áp dụng|effective date)\s*[:\-]\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{2}-\d{2})",
            ],
            "expiry_date": [
                r"(?:ngày hết hạn|hiệu lực đến|ngày kết thúc|expiry date)\s*[:\-]\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{2}-\d{2})",
            ],
            "delivery_date": [
                r"(?:ngày giao dự kiến|hạn giao hàng|delivery date)\s*[:\-]\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{2}-\d{2})",
            ],
            "payment_due_date": [
                r"(?:hạn thanh toán|ngày đến hạn|due date)\s*[:\-]\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{2}-\d{2})",
            ],
            "po_reference": [
                r"(?:tham chiếu po|số đơn đặt hàng|mã po|po reference)\s*[:#\-]\s*([A-Z0-9\-/_]+)",
                r"(?:theo\s+po)\s+([A-Z0-9\-/_]{4,32})",
            ],
            "parent_contract": [
                r"(?:hợp đồng gốc|kèm theo hợp đồng số|parent contract)\s*[:#\-]\s*([^\n|]+)",
            ],
            "order_reference": [
                r"(?:mã đơn hàng|mã giao dịch|số hóa đơn|order ref)\s*[:#\-]\s*([A-Z0-9\-/_]+)",
            ],
            "seller_name": [
                r"(?:bên bán|đơn vị bán hàng|nhà cung cấp|bên giao hàng|seller|vendor)\s*[:\-]\s*([^\n|]+)",
            ],
            "seller_tax_id": [
                r"(?:mst bên bán|mã số thuế bên bán|mst nhà cung cấp|mst ncc|seller tax id)\s*[:\-]\s*([0-9\-]{8,15})",
                r"(?:mã số thuế|mst)\s*[:\-]\s*([0-9\-]{8,15})",
            ],
            "buyer_name": [
                r"(?:bên mua|đơn vị mua hàng|đơn vị đặt hàng|bên nhận hàng|buyer)\s*[:\-]\s*([^\n|]+)",
            ],
            "buyer_tax_id": [
                r"(?:mst bên mua|mã số thuế bên mua|buyer tax id)\s*[:\-]\s*([0-9\-]{8,15})",
            ],
            "party_a": [
                r"(?:bên a(?:\s*\([^)]*\))?)\s*[:\-]\s*([^\n|]+)",
            ],
            "party_b": [
                r"(?:bên b(?:\s*\([^)]*\))?)\s*[:\-]\s*([^\n|]+)",
            ],
            "customer_name": [
                r"(?:tên khách hàng|khách hàng|người khiếu nại|customer)\s*[:\-]\s*([^\n|]+)",
            ],
            "subtotal": [
                r"(?:tiền hàng chưa thuế|cộng tiền hàng|giá trị chưa thuế|tổng tiền trước thuế|subtotal)\s*[:\-]\s*([0-9.,]+\s*(?:vnd|vnđ|đ|usd|triệu)?)",
            ],
            "vat_rate": [
                r"(?:thuế suất(?:\s*vat|\s*gtgt)?|vat rate)\s*[:\-]\s*(\d{1,2})\s*%?",
            ],
            "vat_amount": [
                r"(?:tiền thuế gtgt|tiền thuế vat|thuế vat|vat amount)\s*[:\-]\s*([0-9.,]+\s*(?:vnd|vnđ|đ|usd)?)",
            ],
            "total_amount": [
                r"(?:tổng cộng tiền thanh toán|tổng tiền thanh toán|tổng giá trị po|tổng cộng|total amount)\s*[:\-]\s*([0-9.,]+\s*(?:vnd|vnđ|đ|usd)?)",
            ],
            "contract_value": [
                r"(?:giá trị hợp đồng|tổng giá trị hợp đồng|contract value)\s*[:\-]\s*([0-9.,]+\s*(?:vnd|vnđ|đ|usd|triệu|tỷ)?)",
            ],
            "adjusted_value": [
                r"(?:giá trị điều chỉnh|giá trị mới)\s*[:\-]\s*([0-9.,]+\s*(?:vnd|vnđ|đ|usd|triệu)?)",
            ],
            "claimed_amount": [
                r"(?:số tiền yêu cầu|giá trị yêu cầu bồi hoàn|số tiền hoàn trả|claimed amount)\s*[:\-]\s*([0-9.,]+\s*(?:vnd|vnđ|đ|usd|triệu)?)",
            ],
            "approval_threshold": [
                r"(?:hạn mức phê duyệt|ngưỡng phê duyệt)\s*[:\-]\s*([0-9.,]+\s*(?:vnd|vnđ|đ|triệu|tỷ)?)",
            ],
            "max_auto_refund": [
                r"(?:hạn mức hoàn tiền tự động|duyệt nhanh tối đa)\s*[:\-]\s*([0-9.,]+\s*(?:vnd|vnđ|đ|triệu)?)",
            ],
            "currency": [
                r"(?:đơn vị tiền tệ|tiền tệ|currency)\s*[:\-]\s*([A-Z]{3}|VNĐ|VND)",
            ],
            "total_quantity": [
                r"(?:tổng số lượng thực nhận|tổng số lượng|số lượng nhận)\s*[:\-]\s*(\d+)",
            ],
            "condition_status": [
                r"(?:tình trạng hàng hóa|chất lượng hàng)\s*[:\-]\s*([^\n|]+)",
            ],
            "receiver_signature": [
                r"(?:xác nhận bên nhận|người ký nhận|đại diện bên nhận)\s*[:\-]\s*([^\n|]+)",
            ],
            "approved_signer": [
                r"(?:người phê duyệt|duyệt bởi|approved by)\s*[:\-]\s*([^\n|]+)",
            ],
            "payment_terms": [
                r"(?:điều khoản thanh toán|tiến độ thanh toán)\s*[:\-]\s*([^\n]+)",
            ],
            "penalty_clause": [
                r"(?:điều khoản phạt(?:\s*vi phạm)?|phạt chậm tiến độ)\s*[:\-]\s*([^\n]+)",
            ],
            "confidentiality_clause": [
                r"(?:điều khoản bảo mật(?:\s*\(nda\))?|bảo mật thông tin)\s*[:\-]\s*([^\n]+)",
            ],
            "title": [
                r"(?:tên chính sách|tên quy định|tiêu đề)\s*[:\-]\s*([^\n]+)",
            ],
            "owner_department": [
                r"(?:bộ phận ban hành|đơn vị ban hành|phòng ban)\s*[:\-]\s*([^\n]+)",
            ],
            "mandatory_clauses": [
                r"(?:điều khoản bắt buộc)\s*[:\-]\s*([^\n]+)",
            ],
            "sla_days": [
                r"(?:thời hạn xử lý chuẩn|sla)\s*[:\-]\s*(\d+)",
            ],
            "request_type": [
                r"(?:loại yêu cầu)\s*[:\-]\s*([^\n]+)",
            ],
            "issue_summary": [
                r"(?:nội dung khiếu nại|lý do khiếu nại|mô tả sự cố)\s*[:\-]\s*([^\n]+)",
            ],
            "days_since_purchase": [
                r"(?:số ngày kể từ khi mua|số ngày sau giao hàng|thời gian sau nhận hàng)\s*[:\-]\s*(\d+)",
            ],
            "evidence_attached": [
                r"(?:chứng từ đính kèm|tài liệu đính kèm)\s*[:\-]\s*([^\n]+)",
            ],
            "urgency": [
                r"(?:mức độ ưu tiên|độ khẩn)\s*[:\-]\s*([^\n]+)",
            ],
            "refund_window_days": [
                r"(?:thời hạn đổi trả(?:/hoàn tiền)?|thời hạn hoàn tiền)\s*[:\-]\s*(\d+)",
            ],
            "required_evidence": [
                r"(?:chứng từ bắt buộc)\s*[:\-]\s*([^\n]+)",
            ],
            "change_summary": [
                r"(?:nội dung sửa đổi chính|nội dung điều chỉnh)\s*[:\-]\s*([^\n]+)",
            ],
            "organization": [
                r"(?:đơn vị phát hành|công ty|tổ chức)\s*[:\-]\s*([^\n]+)",
            ],
            "key_amount": [
                r"(?:tổng tiền|giá trị)\s*[:\-]\s*([0-9.,]+\s*(?:vnd|vnđ|đ|usd)?)",
            ],
        }

        extracted: dict[str, dict[str, Any]] = {}
        pages = parsed.pages if parsed.pages else []

        for spec in specs:
            regex_list = patterns.get(spec.key, [])
            found = None
            for page in pages:
                for pat in regex_list:
                    m = re.search(pat, page.text, flags=re.IGNORECASE)
                    if m:
                        val = m.group(1).strip().rstrip(".,;")
                        quote = m.group(0).strip()
                        found = {
                            "value": val,
                            "confidence": 0.91,
                            "source_quote": quote,
                            "page": page.page_number,
                        }
                        break
                if found:
                    break

            if not found and spec.key == "currency":
                if "vnd" in parsed.full_text.lower() or "vnđ" in parsed.full_text.lower():
                    found = {"value": "VND", "confidence": 0.94, "source_quote": "VND", "page": 1}
                elif "usd" in parsed.full_text.lower():
                    found = {"value": "USD", "confidence": 0.94, "source_quote": "USD", "page": 1}

            if not found and spec.key == "title" and pages:
                first_line = next((ln.strip() for ln in pages[0].text.splitlines() if len(ln.strip()) > 4), parsed.filename)
                found = {"value": first_line[:120], "confidence": 0.82, "source_quote": first_line[:120], "page": 1}

            if not found and spec.key == "key_summary" and pages:
                snippet = " ".join(pages[0].text.splitlines()[:3])[:200]
                found = {"value": snippet, "confidence": 0.80, "source_quote": snippet[:80], "page": 1}

            if found:
                extracted[spec.key] = found

        return extracted
