from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Optional

from app.agents.llm_gateway import LLMGateway
from app.agents.schemas.models import (
    AgentTraceStep,
    DocumentCategory,
    DocumentRecord,
    ExtractedField,
    MemoryRule,
    VerificationIssue,
)


def parse_number(value: object) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().lower()
    if not s:
        return None

    multiplier = 1.0
    if "tỷ" in s or "ty" in s:
        multiplier = 1_000_000_000.0
    elif "triệu" in s or "trieu" in s:
        multiplier = 1_000_000.0

    # Extract numeric expression
    cleaned = re.sub(r"[^0-9.,\-]", "", s)
    if not cleaned:
        return None

    # Handle Vietnamese formatting like 125.000.000 or 125,000,000
    if cleaned.count(".") > 1 and "," not in cleaned:
        cleaned = cleaned.replace(".", "")
    elif cleaned.count(",") > 1 and "." not in cleaned:
        cleaned = cleaned.replace(",", "")
    elif "." in cleaned and "," not in cleaned:
        parts = cleaned.split(".")
        if len(parts) == 2 and len(parts[1]) == 3:
            cleaned = cleaned.replace(".", "")
    elif "," in cleaned and "." not in cleaned:
        parts = cleaned.split(",")
        if len(parts) == 2 and len(parts[1]) == 3:
            cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(",", ".")
    elif "." in cleaned and "," in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")

    try:
        return float(cleaned) * multiplier
    except ValueError:
        return None


def parse_date(value: object) -> Optional[datetime]:
    if not value:
        return None
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    m = re.search(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", s)
    if m:
        try:
            return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def format_vnd(amount: Optional[float]) -> str:
    if amount is None:
        return "N/A"
    return f"{amount:,.0f}".replace(",", ".") + " VND"


class VerificationAgent:
    """Two-layer verification engine: Layer 1 Deterministic Rules + Layer 2 Reflexion Critique."""

    def __init__(self, llm: LLMGateway) -> None:
        self.llm = llm

    def verify(
        self,
        doc: DocumentRecord,
        memory_rules: list[MemoryRule],
        max_reflexion_rounds: int = 2,
    ) -> tuple[list[VerificationIssue], list[AgentTraceStep]]:
        traces: list[AgentTraceStep] = []

        # Layer 1: Deterministic verification (zero hallucination)
        t0 = time.perf_counter()
        issues = self._run_deterministic_rules(doc, memory_rules)
        det_ms = int((time.perf_counter() - t0) * 1000)

        err_cnt = sum(1 for i in issues if i.severity == "error")
        warn_cnt = sum(1 for i in issues if i.severity == "warning")
        traces.append(
            AgentTraceStep(
                step_name="Layer 1 · Deterministic Rule Verification",
                agent="VerifierAgent",
                status="warning" if (err_cnt or warn_cnt) else "completed",
                duration_ms=det_ms,
                summary=f"Phát hiện {err_cnt} lỗi nghiêm trọng, {warn_cnt} cảnh báo qua kiểm tra toán học & định dạng.",
                reasoning="Kiểm tra trường bắt buộc, công thức cộng tổng/VAT, định dạng MST, thứ tự ngày và quy tắc bộ nhớ nghiệp vụ.",
            )
        )

        # Layer 2: Reflexion critique & bounded self-correction
        t1 = time.perf_counter()
        low_conf_fields = [f for f in doc.fields if f.value and f.confidence < 0.78]
        reflexion_notes: list[str] = []
        tok_in = 0
        tok_out = 0
        retried = False

        if (low_conf_fields or err_cnt > 0) and max_reflexion_rounds > 0:
            llm_issues, r_notes, t_in, t_out, did_retry = self._run_reflexion_pass(
                doc, issues, memory_rules
            )
            issues.extend(llm_issues)
            reflexion_notes.extend(r_notes)
            tok_in += t_in
            tok_out += t_out
            retried = did_retry
        else:
            reflexion_notes.append(
                "Tất cả trường có độ tin cậy cao và không có xung đột logic; bỏ qua vòng thử lại để tối ưu tốc độ."
            )

        self._apply_field_statuses(doc, issues)

        traces.append(
            AgentTraceStep(
                step_name="Layer 2 · Reflexion Self-Check",
                agent="ReflexionAgent",
                status="retried" if retried else "completed",
                duration_ms=int((time.perf_counter() - t1) * 1000),
                tokens_in=tok_in,
                tokens_out=tok_out,
                summary=" ".join(reflexion_notes)[:260],
                reasoning="Đánh giá lại các trường có độ tin cậy thấp hoặc mâu thuẫn bằng vòng tự phản biện có giới hạn.",
            )
        )

        return issues, traces

    def _run_deterministic_rules(
        self, doc: DocumentRecord, memory_rules: list[MemoryRule]
    ) -> list[VerificationIssue]:
        issues: list[VerificationIssue] = []
        fmap = doc.field_map()

        # 1. Required fields check
        for f in doc.fields:
            if f.required and (f.value is None or str(f.value).strip() == ""):
                issues.append(
                    VerificationIssue(
                        rule_id="DET_REQ_FIELD",
                        severity="error",
                        layer="deterministic",
                        field_key=f.key,
                        title=f"Thiếu trường bắt buộc: {f.label}",
                        detail=f"Không tìm thấy dữ liệu hợp lệ cho trường '{f.label}' trong tài liệu.",
                        suggested_fix="Kiểm tra tài liệu gốc và nhập thủ công trước khi phê duyệt.",
                    )
                )

        # 2. Vietnamese Tax ID validation
        for tax_key in ("seller_tax_id", "buyer_tax_id"):
            if tax_key in fmap and str(fmap[tax_key].value).strip():
                raw_mst = str(fmap[tax_key].value).strip()
                if not re.fullmatch(r"\d{10}(-\d{3})?", raw_mst):
                    issues.append(
                        VerificationIssue(
                            rule_id="DET_TAX_ID_FORMAT",
                            severity="warning",
                            layer="deterministic",
                            field_key=tax_key,
                            title=f"Định dạng mã số thuế chưa chuẩn ({fmap[tax_key].label})",
                            detail=f"Giá trị '{raw_mst}' không khớp chuẩn MST Việt Nam (10 số hoặc 10-3 số).",
                            suggested_fix="Đối chiếu lại MST trên bản gốc hoặc cổng thông tin thuế.",
                        )
                    )

        # 3. Invoice / PO financial arithmetic verification
        if doc.category in (DocumentCategory.INVOICE, DocumentCategory.PURCHASE_ORDER):
            sub = parse_number(fmap["subtotal"].value) if "subtotal" in fmap else None
            vat = parse_number(fmap["vat_amount"].value) if "vat_amount" in fmap else None
            total = parse_number(fmap["total_amount"].value) if "total_amount" in fmap else None
            vat_rate = parse_number(fmap["vat_rate"].value) if "vat_rate" in fmap else None

            if sub is not None and vat is not None and total is not None:
                expected_total = sub + vat
                diff = abs(expected_total - total)
                if diff > 1000:
                    issues.append(
                        VerificationIssue(
                            rule_id="DET_INVOICE_SUM_MISMATCH",
                            severity="error",
                            layer="deterministic",
                            field_key="total_amount",
                            title="Sai lệch phép cộng tổng tiền thanh toán",
                            detail=(
                                f"Tiền hàng ({format_vnd(sub)}) + VAT ({format_vnd(vat)}) = {format_vnd(expected_total)}, "
                                f"nhưng tài liệu ghi Tổng cộng là {format_vnd(total)} (chênh {format_vnd(diff)})."
                            ),
                            suggested_fix=f"Kiểm tra lại hóa đơn gốc; giá trị tính toán đúng là {format_vnd(expected_total)}.",
                        )
                    )

            if sub is not None and vat is not None and vat_rate is not None and vat_rate > 0:
                expected_vat = sub * (vat_rate / 100.0)
                if abs(expected_vat - vat) > max(1000.0, expected_vat * 0.015):
                    issues.append(
                        VerificationIssue(
                            rule_id="DET_VAT_RATE_MISMATCH",
                            severity="warning",
                            layer="deterministic",
                            field_key="vat_amount",
                            title="Tiền thuế VAT không khớp thuế suất",
                            detail=(
                                f"Với thuế suất {vat_rate:.0f}% trên {format_vnd(sub)}, "
                                f"VAT dự kiến là {format_vnd(expected_vat)} nhưng ghi nhận {format_vnd(vat)}."
                            ),
                            suggested_fix=f"Xác minh lại dòng thuế suất hoặc số tiền VAT ({format_vnd(expected_vat)}).",
                        )
                    )

            issue_dt = parse_date(fmap["issue_date"].value) if "issue_date" in fmap else None
            due_dt = parse_date(fmap["payment_due_date"].value) if "payment_due_date" in fmap else None
            if issue_dt and due_dt and due_dt < issue_dt:
                issues.append(
                    VerificationIssue(
                        rule_id="DET_DUE_DATE_ORDER",
                        severity="error",
                        layer="deterministic",
                        field_key="payment_due_date",
                        title="Hạn thanh toán sớm hơn ngày lập hóa đơn",
                        detail=f"Ngày lập {fmap['issue_date'].value} nhưng hạn thanh toán là {fmap['payment_due_date'].value}.",
                        suggested_fix="Kiểm tra lại năm/tháng trên ngày lập và hạn thanh toán.",
                    )
                )

        # 4. Contract legal & memory-backed policy checks
        if doc.category == DocumentCategory.CONTRACT:
            eff = parse_date(fmap["effective_date"].value) if "effective_date" in fmap else None
            exp = parse_date(fmap["expiry_date"].value) if "expiry_date" in fmap else None
            if eff and exp and exp < eff:
                issues.append(
                    VerificationIssue(
                        rule_id="DET_CONTRACT_DATE_ORDER",
                        severity="error",
                        layer="deterministic",
                        field_key="expiry_date",
                        title="Ngày hết hạn hợp đồng sớm hơn ngày hiệu lực",
                        detail=f"Hiệu lực từ {fmap['effective_date'].value} nhưng hết hạn {fmap['expiry_date'].value}.",
                        suggested_fix="Chỉnh sửa hoặc yêu cầu pháp chế kiểm tra lại thời hạn hợp đồng.",
                    )
                )

            val = parse_number(fmap["contract_value"].value) if "contract_value" in fmap else None
            penalty = str(fmap["penalty_clause"].value).strip() if "penalty_clause" in fmap else ""
            nda = str(fmap["confidentiality_clause"].value).strip().lower() if "confidentiality_clause" in fmap else ""

            if val is not None and val >= 50_000_000:
                if not penalty or penalty.lower() in ("không", "không có", "chưa có", "n/a"):
                    issues.append(
                        VerificationIssue(
                            rule_id="MEM_CONTRACT_PENALTY_REQUIRED",
                            severity="error",
                            layer="policy",
                            field_key="penalty_clause",
                            title="Thiếu điều khoản phạt cho hợp đồng giá trị >= 50 triệu",
                            detail=(
                                f"Theo quy tắc bộ nhớ nghiệp vụ, hợp đồng trị giá {format_vnd(val)} "
                                "bắt buộc phải có điều khoản phạt vi phạm/chậm tiến độ."
                            ),
                            suggested_fix="Bổ sung phụ lục hoặc yêu cầu đối tác thêm điều khoản phạt trước khi ký.",
                        )
                    )
                if nda in ("", "không", "không có", "no", "thiếu"):
                    issues.append(
                        VerificationIssue(
                            rule_id="MEM_CONTRACT_NDA_REQUIRED",
                            severity="warning",
                            layer="policy",
                            field_key="confidentiality_clause",
                            title="Chưa ghi nhận điều khoản bảo mật (NDA)",
                            detail="Hợp đồng giá trị từ 50.000.000 VND trở lên nên có điều khoản bảo mật thông tin.",
                            suggested_fix="Rà soát điều khoản bảo mật trong văn bản gốc.",
                        )
                    )

        # 5. Customer Case / Complaint policy guardrails
        if doc.category in (DocumentCategory.CUSTOMER_CASE, DocumentCategory.COMPLAINT):
            days = parse_number(fmap["days_since_purchase"].value) if "days_since_purchase" in fmap else None
            claimed = parse_number(fmap["claimed_amount"].value) if "claimed_amount" in fmap else None
            evid = str(fmap["evidence_attached"].value).strip().lower() if "evidence_attached" in fmap else ""

            if days is not None and days > 14:
                issues.append(
                    VerificationIssue(
                        rule_id="POL_REFUND_WINDOW_EXCEEDED",
                        severity="warning",
                        layer="policy",
                        field_key="days_since_purchase",
                        title="Vượt thời hạn đổi trả/hoàn tiền tiêu chuẩn (14 ngày)",
                        detail=f"Khách hàng gửi yêu cầu sau {int(days)} ngày kể từ khi nhận hàng (giới hạn chuẩn là 14 ngày).",
                        suggested_fix="Chuyển ngoại lệ cho quản lý CSKH hoặc soạn thư phản hồi theo chính sách ngoại lệ.",
                    )
                )
            if claimed is not None and claimed > 5_000_000:
                issues.append(
                    VerificationIssue(
                        rule_id="POL_HIGH_VALUE_REFUND",
                        severity="warning",
                        layer="policy",
                        field_key="claimed_amount",
                        title="Giá trị hoàn trả vượt hạn mức duyệt tự động (5 triệu VND)",
                        detail=f"Số tiền yêu cầu {format_vnd(claimed)} vượt ngưỡng duyệt nhanh 5.000.000 VND.",
                        suggested_fix="Bắt buộc phê duyệt cấp Trưởng nhóm / Kế toán trước khi hoàn tiền.",
                    )
                )
            if evid in ("thiếu", "chưa đủ", "không có", "missing"):
                issues.append(
                    VerificationIssue(
                        rule_id="POL_MISSING_EVIDENCE",
                        severity="error",
                        layer="policy",
                        field_key="evidence_attached",
                        title="Hồ sơ thiếu chứng từ đính kèm bắt buộc",
                        detail="Chưa có đủ hóa đơn hoặc hình ảnh sản phẩm/biên bản xác nhận theo quy định dịch vụ.",
                        suggested_fix="Gửi email yêu cầu khách hàng bổ sung chứng từ qua Action MCP.",
                    )
                )

        # Check active custom memory rules match keywords
        active_custom = [
            r for r in memory_rules
            if r.active and r.category in (doc.category, DocumentCategory.GENERAL)
            and r.id not in {
                "mem_rule_vat_math",
                "mem_rule_contract_penalty",
                "mem_rule_refund_window",
                "mem_rule_po_match",
            }
        ]
        for rule in active_custom:
            issues.append(
                VerificationIssue(
                    rule_id=f"MEM_{rule.id}",
                    severity="info",
                    layer="policy",
                    title=f"Áp dụng quy tắc bộ nhớ: {rule.title}",
                    detail=rule.rule_text,
                    suggested_fix="Xác nhận tài liệu tuân thủ quy tắc nghiệp vụ này.",
                )
            )

        return issues

    def _run_reflexion_pass(
        self,
        doc: DocumentRecord,
        current_issues: list[VerificationIssue],
        memory_rules: list[MemoryRule],
    ) -> tuple[list[VerificationIssue], list[str], int, int, bool]:
        if not self.llm.settings.has_live_llm():
            notes = [
                f"Đã kiểm tra phản chiếu cục bộ trên {len(current_issues)} cảnh báo/lỗi; giữ nguyên trạng thái chờ người dùng xác nhận các trường sai lệch."
            ]
            return [], notes, 0, 0, False

        system_prompt = (
            "Bạn là Reflexion Verifier Agent trong hệ thống xác minh tài liệu VeriDoc. "
            "Nhiệm vụ: rà soát dữ liệu đã trích xuất so với văn bản gốc và danh sách lỗi deterministic. "
            "Nếu phát hiện lỗi trích xuất có thể sửa chính xác từ văn bản gốc, trả về corrections; "
            "nếu tài liệu gốc thật sự sai, giải thích rõ trong extra_issues. "
            "Trả về JSON đúng định dạng: "
            '{"corrections": [{"key": "...", "new_value": "...", "reason": "..."}], '
            '"extra_issues": [{"field_key": "...", "severity": "warning|error", "title": "...", "detail": "..."}], '
            '"reflection_summary": "..."}'
        )
        rules_text = "\n".join(f"- {r.title}: {r.rule_text}" for r in memory_rules if r.active)
        fields_dump = [
            {"key": f.key, "label": f.label, "value": f.value, "confidence": f.confidence}
            for f in doc.fields
        ]
        issues_dump = [{"rule_id": i.rule_id, "field": i.field_key, "detail": i.detail} for i in current_issues]

        user_prompt = (
            f"Loại tài liệu: {doc.category.display_vi}\n"
            f"Quy tắc nghiệp vụ:\n{rules_text}\n\n"
            f"Dữ liệu đã trích xuất:\n{fields_dump}\n\n"
            f"Vấn đề phát hiện ở Lớp 1:\n{issues_dump}\n\n"
            f"Văn bản gốc:\n{doc.raw_text[:8000]}"
        )

        resp = self.llm.complete(system_prompt, user_prompt, expect_json=True, temperature=0.05)
        if resp.is_fallback or not resp.parsed_json:
            return [], ["Không thể gọi Reflexion LLM trực tuyến; giữ kết quả xác minh Lớp 1."], 0, 0, False

        data = resp.parsed_json
        did_retry = False
        fmap = doc.field_map()
        for corr in data.get("corrections", []) or []:
            key = corr.get("key")
            new_val = corr.get("new_value")
            if key in fmap and new_val is not None and str(new_val).strip() != "":
                fmap[key].value = new_val
                fmap[key].confidence = max(fmap[key].confidence, 0.88)
                fmap[key].verification_note = f"Reflexion tự chỉnh: {corr.get('reason', '')}"
                did_retry = True

        extra_issues: list[VerificationIssue] = []
        for ex in data.get("extra_issues", []) or []:
            sev = ex.get("severity", "warning")
            if sev not in ("info", "warning", "error"):
                sev = "warning"
            extra_issues.append(
                VerificationIssue(
                    rule_id="REFLEXION_SEMANTIC",
                    severity=sev,
                    layer="reflexion",
                    field_key=ex.get("field_key"),
                    title=str(ex.get("title", "Cảnh báo phản biện ngữ nghĩa")),
                    detail=str(ex.get("detail", "")),
                )
            )

        summary = str(data.get("reflection_summary", "Hoàn tất vòng tự phản biện Reflexion."))
        return extra_issues, [summary], resp.tokens_in, resp.tokens_out, did_retry

    @staticmethod
    def _apply_field_statuses(doc: DocumentRecord, issues: list[VerificationIssue]) -> None:
        issue_by_field: dict[str, list[VerificationIssue]] = {}
        for iss in issues:
            if iss.field_key and not iss.resolved:
                issue_by_field.setdefault(iss.field_key, []).append(iss)

        for field in doc.fields:
            if field.verification_status in ("human_approved", "human_edited"):
                continue
            f_issues = issue_by_field.get(field.key, [])
            if any(i.severity == "error" for i in f_issues):
                field.verification_status = "failed"
                field.verification_note = f_issues[0].title
            elif any(i.severity == "warning" for i in f_issues):
                field.verification_status = "warning"
                field.verification_note = f_issues[0].title
            elif field.value is not None and str(field.value).strip() != "":
                if field.confidence >= 0.85:
                    field.verification_status = "verified"
                    if not field.verification_note:
                        field.verification_note = "Khớp quy tắc & độ tin cậy cao"
                else:
                    field.verification_status = "warning"
                    field.verification_note = "Độ tin cậy trung bình — nên kiểm tra nhanh"
            else:
                field.verification_status = "pending"
