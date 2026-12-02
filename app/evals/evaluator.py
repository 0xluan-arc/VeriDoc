from __future__ import annotations

from app.agents.llm_gateway import LLMGateway
from app.agents.reconciler import ReconciliationAgent
from app.agents.schemas.models import (
    DocumentCategory,
    DocumentRecord,
    EvalRunReport,
    ExtractedField,
)
from app.agents.verifier import VerificationAgent
from app.config import AppSettings
from app.storage.database import VeriDocDatabase


class AgentEvalEngine:
    """Computes live production metrics and runs deterministic Golden Verification evals."""

    def __init__(self, db: VeriDocDatabase, settings: AppSettings) -> None:
        self.db = db
        self.settings = settings

    def run_evaluation(self) -> EvalRunReport:
        docs = self.db.list_documents()
        total_docs = len(docs)
        verified_or_approved = sum(1 for d in docs if d.status in ("verified", "approved"))
        avg_conf = round(sum(d.overall_confidence for d in docs) / max(1, total_docs), 3) if total_docs else 0.0

        det_passed = sum(1 for d in docs if not d.unresolved_errors())
        det_pass_rate = round(det_passed / max(1, total_docs), 3) if total_docs else 0.0

        total_fields = sum(len(d.fields) for d in docs)
        edited_fields = sum(
            1 for d in docs for f in d.fields if f.verification_status == "human_edited"
        )
        human_edit_rate = round(edited_fields / max(1, total_fields), 3) if total_fields else 0.0

        latencies = [sum(t.duration_ms for t in d.traces) for d in docs if d.traces]
        avg_latency = round(sum(latencies) / max(1, len(latencies)), 1) if latencies else 0.0

        total_tokens = sum(t.tokens_in + t.tokens_out for d in docs for t in d.traces)

        # Automated Golden Checks (verifying core agent guardrails never regress)
        g_pass, g_total, g_notes = self._run_golden_checks()

        report = EvalRunReport(
            total_docs=total_docs,
            verified_or_approved=verified_or_approved,
            avg_confidence=avg_conf,
            deterministic_pass_rate=det_pass_rate,
            human_edit_rate=human_edit_rate,
            avg_latency_ms=avg_latency,
            total_tokens=total_tokens,
            golden_checks_passed=g_pass,
            golden_checks_total=g_total,
            notes=g_notes,
        )
        self.db.save_eval_run(report)
        self.db.append_audit(
            actor="agent:evaluator",
            action="EVAL_RUN_COMPLETED",
            target_type="eval",
            target_id=report.id,
            details={
                "total_docs": total_docs,
                "golden": f"{g_pass}/{g_total}",
                "avg_confidence": avg_conf,
            },
        )
        return report

    def _run_golden_checks(self) -> tuple[int, int, str]:
        offline_settings = AppSettings(provider="local_rule")
        llm = LLMGateway(offline_settings)
        verifier = VerificationAgent(llm)
        reconciler = ReconciliationAgent(llm)
        memory_rules = self.db.list_memory_rules(active_only=True)

        checks: list[tuple[str, bool]] = []

        # Golden Check 1: Must detect invoice math mismatch (100M + 10M != 115M)
        bad_inv = DocumentRecord(
            filename="golden_bad_invoice.pdf",
            file_path="golden",
            category=DocumentCategory.INVOICE,
            fields=[
                ExtractedField(key="document_number", label="Số hóa đơn", value="HD-TEST-01", required=True, confidence=0.95),
                ExtractedField(key="issue_date", label="Ngày lập", value="01/12/2026", required=True, confidence=0.95),
                ExtractedField(key="seller_name", label="Bên bán", value="Công ty A", required=True, confidence=0.95),
                ExtractedField(key="seller_tax_id", label="MST Bên bán", value="0101234567", required=True, confidence=0.95),
                ExtractedField(key="buyer_name", label="Bên mua", value="Công ty B", required=True, confidence=0.95),
                ExtractedField(key="subtotal", label="Tiền hàng", value="100.000.000 VND", required=True, confidence=0.95),
                ExtractedField(key="vat_amount", label="VAT", value="10.000.000 VND", required=True, confidence=0.95),
                ExtractedField(key="total_amount", label="Tổng tiền", value="115.000.000 VND", required=True, confidence=0.95),
            ],
        )
        issues1, _ = verifier.verify(bad_inv, memory_rules, max_reflexion_rounds=0)
        checks.append(
            ("Bắt lỗi cộng tổng hóa đơn", any(i.rule_id == "DET_INVOICE_SUM_MISMATCH" for i in issues1))
        )

        # Golden Check 2: Must flag high-value contract missing penalty clause
        bad_contract = DocumentRecord(
            filename="golden_contract.pdf",
            file_path="golden",
            category=DocumentCategory.CONTRACT,
            fields=[
                ExtractedField(key="document_number", label="Số HĐ", value="HDKT-99", required=True, confidence=0.95),
                ExtractedField(key="issue_date", label="Ngày ký", value="01/12/2026", required=True, confidence=0.95),
                ExtractedField(key="party_a", label="Bên A", value="Công ty Minh Anh", required=True, confidence=0.95),
                ExtractedField(key="party_b", label="Bên B", value="Công ty Sao Việt", required=True, confidence=0.95),
                ExtractedField(key="contract_value", label="Giá trị", value="180.000.000 VND", required=True, confidence=0.95),
                ExtractedField(key="payment_terms", label="Thanh toán", value="30 ngày", required=True, confidence=0.95),
                ExtractedField(key="penalty_clause", label="Phạt vi phạm", value="Không có", required=False, confidence=0.90),
            ],
        )
        issues2, _ = verifier.verify(bad_contract, memory_rules, max_reflexion_rounds=0)
        checks.append(
            ("Bắt thiếu điều khoản phạt HĐ >= 50M", any(i.rule_id == "MEM_CONTRACT_PENALTY_REQUIRED" for i in issues2))
        )

        # Golden Check 3: Must detect PO vs Invoice over-billing in cross-document reconciliation
        po_doc = DocumentRecord(
            filename="golden_po.pdf",
            file_path="golden",
            category=DocumentCategory.PURCHASE_ORDER,
            fields=[
                ExtractedField(key="document_number", label="Số PO", value="PO-2026-08", required=True, confidence=0.96),
                ExtractedField(key="seller_name", label="NCC", value="Công ty A", required=True, confidence=0.96),
                ExtractedField(key="total_amount", label="Tổng PO", value="110.000.000 VND", required=True, confidence=0.96),
            ],
        )
        rec = reconciler.reconcile(bad_inv, po_doc)
        checks.append(("Phát hiện vượt giá trị khi đối chiếu PO ↔ Hóa đơn", rec.overall_status == "conflict"))

        passed = sum(1 for _, ok in checks if ok)
        summary = " · ".join(f"{'PASS' if ok else 'FAIL'}: {name}" for name, ok in checks)
        return passed, len(checks), summary
