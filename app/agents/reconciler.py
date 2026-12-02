from __future__ import annotations

from difflib import SequenceMatcher

from app.agents.llm_gateway import LLMGateway
from app.agents.schemas.models import (
    DocumentCategory,
    DocumentRecord,
    ReconciliationDiff,
    ReconciliationReport,
)
from app.agents.verifier import format_vnd, parse_number


def _norm_text(v: object) -> str:
    return " ".join(str(v or "").strip().lower().split())


def _text_similarity(a: str, b: str) -> float:
    na, nb = _norm_text(a), _norm_text(b)
    if not na or not nb:
        return 0.0
    if na == nb or na in nb or nb in na:
        return 1.0
    return SequenceMatcher(None, na, nb).ratio()


class ReconciliationAgent:
    """Cross-document diff engine and Policy compliance verifier."""

    def __init__(self, llm: LLMGateway) -> None:
        self.llm = llm

    def reconcile(self, left_doc: DocumentRecord, right_doc: DocumentRecord) -> ReconciliationReport:
        policy_cats = {DocumentCategory.INTERNAL_POLICY, DocumentCategory.SERVICE_POLICY}
        if left_doc.category in policy_cats or right_doc.category in policy_cats:
            if left_doc.category in policy_cats:
                return self._reconcile_policy(target_doc=right_doc, policy_doc=left_doc)
            return self._reconcile_policy(target_doc=left_doc, policy_doc=right_doc)
        return self._reconcile_cross_documents(left_doc, right_doc)

    def _reconcile_cross_documents(
        self, left_doc: DocumentRecord, right_doc: DocumentRecord
    ) -> ReconciliationReport:
        lmap = left_doc.field_map()
        rmap = right_doc.field_map()
        diffs: list[ReconciliationDiff] = []

        # Shared comparison pairs: (left_key, right_key, label, is_currency)
        comparison_pairs = [
            ("po_reference", "document_number", "Mã tham chiếu PO / Số chứng từ", False),
            ("document_number", "po_reference", "Số chứng từ / Mã tham chiếu", False),
            ("seller_name", "seller_name", "Nhà cung cấp / Bên bán", False),
            ("seller_tax_id", "seller_tax_id", "Mã số thuế nhà cung cấp", False),
            ("buyer_name", "buyer_name", "Đơn vị mua hàng", False),
            ("party_a", "party_a", "Bên A", False),
            ("party_b", "party_b", "Bên B", False),
            ("subtotal", "subtotal", "Giá trị chưa thuế", True),
            ("vat_amount", "vat_amount", "Tiền thuế VAT", True),
            ("total_amount", "total_amount", "Tổng giá trị thanh toán", True),
            ("contract_value", "adjusted_value", "Giá trị hợp đồng / Điều chỉnh", True),
        ]

        seen_labels: set[str] = set()
        for lk, rk, label, is_num in comparison_pairs:
            if lk not in lmap or rk not in rmap:
                continue
            lv = str(lmap[lk].value or "").strip()
            rv = str(rmap[rk].value or "").strip()
            if not lv and not rv:
                continue
            # Avoid duplicate PO reference check
            if "PO" in label and "PO" in " ".join(seen_labels):
                continue
            seen_labels.add(label)

            if is_num:
                ln, rn = parse_number(lv), parse_number(rv)
                if ln is not None and rn is not None:
                    delta = ln - rn
                    if abs(delta) <= 1000:
                        diffs.append(
                            ReconciliationDiff(
                                field_key=lk,
                                label=label,
                                left_value=format_vnd(ln),
                                right_value=format_vnd(rn),
                                match_status="matched",
                                severity="info",
                                explanation="Số liệu khớp hoàn toàn giữa hai tài liệu.",
                            )
                        )
                    else:
                        sev = "error" if abs(delta) > max(50_000, abs(rn) * 0.02) else "warning"
                        direction = "cao hơn" if delta > 0 else "thấp hơn"
                        diffs.append(
                            ReconciliationDiff(
                                field_key=lk,
                                label=label,
                                left_value=format_vnd(ln),
                                right_value=format_vnd(rn),
                                match_status="mismatch",
                                severity=sev,
                                explanation=(
                                    f"{left_doc.filename} {direction} {right_doc.filename} "
                                    f"là {format_vnd(abs(delta))}."
                                ),
                            )
                        )
                    continue

            sim = _text_similarity(lv, rv)
            if not lv or not rv:
                diffs.append(
                    ReconciliationDiff(
                        field_key=lk,
                        label=label,
                        left_value=lv or "(Trống)",
                        right_value=rv or "(Trống)",
                        match_status="missing",
                        severity="warning",
                        explanation="Một trong hai tài liệu chưa có thông tin trường này.",
                    )
                )
            elif sim >= 0.82:
                diffs.append(
                    ReconciliationDiff(
                        field_key=lk,
                        label=label,
                        left_value=lv,
                        right_value=rv,
                        match_status="matched",
                        severity="info",
                        explanation="Thông tin đối chiếu khớp.",
                    )
                )
            else:
                diffs.append(
                    ReconciliationDiff(
                        field_key=lk,
                        label=label,
                        left_value=lv,
                        right_value=rv,
                        match_status="mismatch",
                        severity="error",
                        explanation="Phát hiện sai lệch thông tin định danh giữa hai tài liệu.",
                    )
                )

        if not diffs:
            diffs.append(
                ReconciliationDiff(
                    field_key="general",
                    label="Trường đối chiếu chung",
                    left_value=left_doc.category.display_vi,
                    right_value=right_doc.category.display_vi,
                    match_status="missing",
                    severity="warning",
                    explanation="Hai tài liệu thuộc hai schema khác nhau nên chưa có cặp trường trùng khớp trực tiếp.",
                )
            )

        matched_cnt = sum(1 for d in diffs if d.match_status == "matched")
        err_cnt = sum(1 for d in diffs if d.severity == "error")
        score = round(matched_cnt / max(1, len(diffs)), 2)

        if err_cnt > 0:
            overall = "conflict"
            summary = f"Phát hiện {err_cnt} điểm sai lệch nghiêm trọng khi đối chiếu {left_doc.filename} và {right_doc.filename}."
            rec_resp = (
                f"Kính gửi Đối tác / Bộ phận liên quan,\n\n"
                f"Qua đối chiếu giữa {left_doc.filename} và {right_doc.filename}, hệ thống VeriDoc ghi nhận "
                f"{err_cnt} sai lệch cần xác minh trước khi phê duyệt thanh toán/ký kết:\n"
                + "\n".join(f"- {d.label}: {d.explanation}" for d in diffs if d.match_status != "matched")
                + "\n\nĐề nghị kiểm tra và phản hồi bản điều chỉnh."
            )
        elif matched_cnt < len(diffs):
            overall = "needs_review"
            summary = f"Khớp {matched_cnt}/{len(diffs)} tiêu chí; còn điểm thiếu hoặc chênh nhẹ cần rà soát."
            rec_resp = "Đề xuất chuyên viên rà soát nhanh các trường đánh dấu cảnh báo trước khi chuyển bước duyệt."
        else:
            overall = "matched"
            summary = f"Khớp toàn bộ {matched_cnt}/{len(diffs)} tiêu chí đối chiếu. Sẵn sàng phê duyệt."
            rec_resp = "Hồ sơ đối chiếu đạt chuẩn, có thể phê duyệt và chuyển sang bước xuất dữ liệu qua MCP."

        return ReconciliationReport(
            mode="cross_document",
            left_doc_id=left_doc.id,
            left_doc_name=left_doc.filename,
            right_doc_id=right_doc.id,
            right_doc_name=right_doc.filename,
            overall_status=overall,
            match_score=score,
            summary=summary,
            recommended_response=rec_resp,
            diffs=diffs,
        )

    def _reconcile_policy(
        self, target_doc: DocumentRecord, policy_doc: DocumentRecord
    ) -> ReconciliationReport:
        tmap = target_doc.field_map()
        pmap = policy_doc.field_map()
        diffs: list[ReconciliationDiff] = []

        # Case 1: Customer Case / Complaint vs Service Policy
        if target_doc.category in (DocumentCategory.CUSTOMER_CASE, DocumentCategory.COMPLAINT):
            req_days = parse_number(tmap["days_since_purchase"].value) if "days_since_purchase" in tmap else None
            max_days = parse_number(pmap["refund_window_days"].value) if "refund_window_days" in pmap else 14.0

            if req_days is not None and max_days is not None:
                ok = req_days <= max_days
                diffs.append(
                    ReconciliationDiff(
                        field_key="days_since_purchase",
                        label="Thời hạn đổi trả / hoàn tiền",
                        left_value=f"{int(req_days)} ngày",
                        right_value=f"Tối đa {int(max_days)} ngày",
                        match_status="matched" if ok else "policy_violation",
                        severity="info" if ok else "error",
                        explanation=(
                            "Nằm trong thời hạn chính sách cho phép."
                            if ok
                            else f"Quá hạn {int(req_days - max_days)} ngày so với quy định dịch vụ."
                        ),
                    )
                )

            claimed = parse_number(tmap["claimed_amount"].value) if "claimed_amount" in tmap else None
            max_auto = parse_number(pmap["max_auto_refund"].value) if "max_auto_refund" in pmap else 5_000_000.0
            if claimed is not None and max_auto is not None:
                ok = claimed <= max_auto
                diffs.append(
                    ReconciliationDiff(
                        field_key="claimed_amount",
                        label="Hạn mức duyệt hoàn tiền tự động",
                        left_value=format_vnd(claimed),
                        right_value=f"<= {format_vnd(max_auto)}",
                        match_status="matched" if ok else "policy_violation",
                        severity="info" if ok else "warning",
                        explanation=(
                            "Nằm trong hạn mức duyệt nhanh."
                            if ok
                            else "Vượt hạn mức tự động — cần chuyển phê duyệt cấp quản lý."
                        ),
                    )
                )

            evid = str(tmap["evidence_attached"].value or "").strip() if "evidence_attached" in tmap else ""
            req_evid = str(pmap["required_evidence"].value or "Hóa đơn & ảnh sản phẩm") if "required_evidence" in pmap else "Đủ chứng từ"
            evid_ok = evid.lower() in ("đủ", "đầy đủ", "có", "complete", "yes")
            diffs.append(
                ReconciliationDiff(
                    field_key="evidence_attached",
                    label="Chứng từ đính kèm bắt buộc",
                    left_value=evid or "(Chưa xác định)",
                    right_value=req_evid,
                    match_status="matched" if evid_ok else "policy_violation",
                    severity="info" if evid_ok else "error",
                    explanation="Đầy đủ chứng từ theo yêu cầu." if evid_ok else "Thiếu chứng từ bắt buộc theo chính sách.",
                )
            )

        # Case 2: Contract vs Internal Policy
        elif target_doc.category in (DocumentCategory.CONTRACT, DocumentCategory.ADDENDUM):
            val = parse_number(tmap["contract_value"].value) if "contract_value" in tmap else None
            threshold = parse_number(pmap["approval_threshold"].value) if "approval_threshold" in pmap else 50_000_000.0
            if val is not None and threshold is not None:
                need_exec = val >= threshold
                diffs.append(
                    ReconciliationDiff(
                        field_key="contract_value",
                        label="Ngưỡng phê duyệt hợp đồng",
                        left_value=format_vnd(val),
                        right_value=f"Ngưỡng duyệt cấp cao: {format_vnd(threshold)}",
                        match_status="policy_violation" if need_exec else "matched",
                        severity="warning" if need_exec else "info",
                        explanation=(
                            "Vượt ngưỡng phê duyệt thông thường — cần Giám đốc & Pháp chế ký duyệt."
                            if need_exec
                            else "Nằm trong thẩm quyền duyệt cấp phòng."
                        ),
                    )
                )

            penalty = str(tmap["penalty_clause"].value or "").strip() if "penalty_clause" in tmap else ""
            has_pen = bool(penalty) and penalty.lower() not in ("không", "không có", "chưa có", "n/a")
            diffs.append(
                ReconciliationDiff(
                    field_key="penalty_clause",
                    label="Điều khoản phạt vi phạm bắt buộc",
                    left_value=penalty or "Không có",
                    right_value="Bắt buộc theo chính sách pháp lý",
                    match_status="matched" if has_pen else "policy_violation",
                    severity="info" if has_pen else "error",
                    explanation="Đã có điều khoản phạt." if has_pen else "Thiếu điều khoản phạt bắt buộc theo chính sách nội bộ.",
                )
            )

            nda = str(tmap["confidentiality_clause"].value or "").strip() if "confidentiality_clause" in tmap else ""
            has_nda = nda.lower() in ("có", "đầy đủ", "yes", "đạt")
            diffs.append(
                ReconciliationDiff(
                    field_key="confidentiality_clause",
                    label="Điều khoản bảo mật (NDA)",
                    left_value=nda or "Không có",
                    right_value="Bắt buộc với hợp đồng đối tác",
                    match_status="matched" if has_nda else "policy_violation",
                    severity="info" if has_nda else "warning",
                    explanation="Đạt yêu cầu bảo mật." if has_nda else "Cần bổ sung điều khoản bảo mật thông tin.",
                )
            )

        if not diffs:
            diffs.append(
                ReconciliationDiff(
                    field_key="policy_general",
                    label="Kiểm tra tuân thủ chung",
                    left_value=target_doc.filename,
                    right_value=policy_doc.filename,
                    match_status="matched",
                    severity="info",
                    explanation="Đã rà soát đối chiếu cơ bản giữa tài liệu và văn bản chính sách.",
                )
            )

        matched_cnt = sum(1 for d in diffs if d.match_status == "matched")
        err_cnt = sum(1 for d in diffs if d.severity == "error")
        score = round(matched_cnt / max(1, len(diffs)), 2)
        overall = "conflict" if err_cnt > 0 else ("needs_review" if matched_cnt < len(diffs) else "matched")

        violations = [d for d in diffs if d.match_status != "matched"]
        if violations:
            summary = f"Hồ sơ {target_doc.filename} có {len(violations)} điểm chưa đạt theo {policy_doc.filename}."
            rec_resp = (
                f"Đề xuất xử lý hồ sơ ({target_doc.filename}) căn cứ theo {policy_doc.filename}:\n"
                + "\n".join(f"- [{d.severity.upper()}] {d.label}: {d.explanation}" for d in violations)
                + "\n\nKhuyến nghị: Chuyển ngoại lệ cho chuyên viên phụ trách kèm tóm tắt bằng chứng này hoặc gửi thông báo yêu cầu bổ sung."
            )
        else:
            summary = f"Hồ sơ {target_doc.filename} tuân thủ hoàn toàn {policy_doc.filename}."
            rec_resp = f"Hồ sơ {target_doc.filename} đáp ứng đầy đủ các tiêu chí trong {policy_doc.filename}. Đề xuất phê duyệt xử lý."

        return ReconciliationReport(
            mode="policy_compliance",
            left_doc_id=target_doc.id,
            left_doc_name=target_doc.filename,
            right_doc_id=policy_doc.id,
            right_doc_name=policy_doc.filename,
            overall_status=overall,
            match_score=score,
            summary=summary,
            recommended_response=rec_resp,
            diffs=diffs,
        )
