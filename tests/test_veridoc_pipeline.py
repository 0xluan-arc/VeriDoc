from __future__ import annotations

from pathlib import Path
import pytest

from app.agents.orchestrator import VeriDocOrchestrator
from app.agents.schemas.models import DocumentCategory
from app.config import AppSettings
from app.document.sample_generator import generate_sample_pdfs
from app.evals.evaluator import AgentEvalEngine
from app.mcp_bridge.tools import ControlledMCPBridge
from app.storage.database import VeriDocDatabase


@pytest.fixture()
def env(tmp_path: Path):
    db = VeriDocDatabase(db_path=tmp_path / "test_veridoc.db")
    settings = AppSettings(provider="local_rule")
    orch = VeriDocOrchestrator(db, settings)
    mcp = ControlledMCPBridge(db)
    evaluator = AgentEvalEngine(db, settings)
    return db, orch, mcp, evaluator


def test_full_agent_pipeline_reconcile_rag_mcp_evals(env):
    db, orch, mcp, evaluator = env
    pdf_paths = generate_sample_pdfs()
    assert len(pdf_paths) == 6

    docs_by_name = {}
    for p in pdf_paths:
        rec = orch.process_document(p)
        docs_by_name[rec.filename] = rec

    # 1. Verify accurate routing across all 3 industry packs
    po = docs_by_name["01_DonDatHang_PO-2026-0088.pdf"]
    inv = docs_by_name["02_HoaDonGTGT_HD-2026-0042.pdf"]
    contract = docs_by_name["03_HopDongDichVu_HDKT-2026-19.pdf"]
    int_policy = docs_by_name["04_ChinhSachPheDuyetNoiBo_CS-2026-01.pdf"]
    complaint = docs_by_name["05_DonKhieuNaiHoanTien_KN-2026-305.pdf"]
    svc_policy = docs_by_name["06_ChinhSachDoiTraCSKH_DV-2026-02.pdf"]

    assert po.category == DocumentCategory.PURCHASE_ORDER
    assert inv.category == DocumentCategory.INVOICE
    assert contract.category == DocumentCategory.CONTRACT
    assert int_policy.category == DocumentCategory.INTERNAL_POLICY
    assert complaint.category == DocumentCategory.COMPLAINT
    assert svc_policy.category == DocumentCategory.SERVICE_POLICY

    # 2. Verify PDF bounding box source grounding works
    grounded = [f for f in inv.fields if f.bbox is not None]
    assert len(grounded) >= 5

    # 3. Verify Layer 1 Deterministic Rules catch planted errors
    assert any(i.rule_id == "DET_INVOICE_SUM_MISMATCH" for i in inv.issues)
    assert any(i.rule_id == "MEM_CONTRACT_PENALTY_REQUIRED" for i in contract.issues)
    assert any(i.rule_id == "POL_MISSING_EVIDENCE" for i in complaint.issues)

    # 4. Verify Human-in-the-Loop Guardrail blocks approval while errors exist
    blocked_doc, msg = orch.approve_document(inv.id, force=False)
    assert blocked_doc is not None
    assert blocked_doc.status != "approved"
    assert "lỗi nghiêm trọng" in msg

    # 5. Verify Cross-Document Reconciliation catches PO (110M) vs Invoice (115M) overbilling
    rec_po_inv = orch.reconcile_documents(inv.id, po.id)
    assert rec_po_inv is not None
    assert rec_po_inv.overall_status == "conflict"

    # 6. Verify Policy Compliance Reconciliation catches Complaint vs Service Policy
    rec_case_pol = orch.reconcile_documents(complaint.id, svc_policy.id)
    assert rec_case_pol is not None
    assert rec_case_pol.mode == "policy_compliance"
    assert rec_case_pol.overall_status == "conflict"
    assert any(d.match_status == "policy_violation" for d in rec_case_pol.diffs)

    # 7. Verify Human Field Edit fixes invoice math + records Audit + learns Memory Rule
    fixed_inv = orch.edit_field(inv.id, "total_amount", "110.000.000 VND", save_memory_pattern=True)
    assert fixed_inv is not None
    assert not fixed_inv.unresolved_errors()
    approved_inv, _ = orch.approve_document(inv.id, force=False)
    assert approved_inv is not None and approved_inv.status == "approved"

    # 8. Verify Hybrid Agentic RAG returns grounded citations & applies memory
    rag_ans = orch.ask_knowledge("Hóa đơn HD-2026-0042 có tổng tiền và thuế VAT bao nhiêu?")
    assert len(rag_ans.citations) >= 1
    assert any("HD-2026-0042" in c.filename or "HD-2026-0042" in c.quote for c in rag_ans.citations)

    # 9. Verify Controlled MCP Approval Gate executes ONLY after approval
    prop = mcp.propose_excel_export(approved_inv)
    assert prop.status == "pending_approval"
    executed = mcp.approve_and_execute(prop.id)
    assert executed.status == "executed"
    assert Path(executed.arguments["output_path"]).exists()

    # 10. Verify Evals Engine & Immutable Audit Trail
    eval_report = evaluator.run_evaluation()
    assert eval_report.total_docs == 6
    assert eval_report.golden_checks_passed == eval_report.golden_checks_total == 3
    assert len(db.list_audit_logs()) >= 10
