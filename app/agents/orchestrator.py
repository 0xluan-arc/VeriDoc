from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from app.agents.extractor import DocumentRouterAndExtractor
from app.agents.llm_gateway import LLMGateway
from app.agents.rag_memory import AgenticRAGEngine
from app.agents.reconciler import ReconciliationAgent
from app.agents.schemas.models import (
    AgentTraceStep,
    DocumentCategory,
    DocumentRecord,
    MemoryRule,
    RAGAnswer,
    ReconciliationReport,
    utc_now_iso,
)
from app.agents.verifier import VerificationAgent
from app.config import AppSettings
from app.document.parser import DocumentParser
from app.storage.database import VeriDocDatabase


class VeriDocOrchestrator:
    """
    Workflow-first Controlled Agent Orchestrator.
    Coordinates Parse -> Route -> Extract (+BBox) -> Verify (Deterministic + Reflexion) -> Index RAG -> Audit.
    """

    def __init__(self, db: VeriDocDatabase, settings: AppSettings) -> None:
        self.db = db
        self.settings = settings
        self.llm = LLMGateway(settings)
        self.router_extractor = DocumentRouterAndExtractor(self.llm)
        self.verifier = VerificationAgent(self.llm)
        self.reconciler = ReconciliationAgent(self.llm)
        self.rag = AgenticRAGEngine(db, self.llm)

    def update_settings(self, settings: AppSettings) -> None:
        self.settings = settings
        self.llm.update_settings(settings)

    def process_document(
        self, file_path: str | Path, existing_doc_id: Optional[str] = None
    ) -> DocumentRecord:
        traces: list[AgentTraceStep] = []

        # Step 1: Parse document
        t0 = time.perf_counter()
        parsed = DocumentParser.parse(file_path)
        traces.append(
            AgentTraceStep(
                step_name="Ingest · Đọc & Cấu trúc hóa tài liệu",
                agent="DocumentParser",
                status="completed",
                duration_ms=int((time.perf_counter() - t0) * 1000),
                summary=f"Đọc thành công {parsed.filename} ({parsed.page_count} trang, {len(parsed.full_text)} ký tự).",
                reasoning=f"SHA-256: {parsed.file_hash[:12]}… · Định dạng: {parsed.file_type.upper()}",
            )
        )

        # Step 2: Route to Domain Schema
        category, route_trace = self.router_extractor.route(parsed)
        traces.append(route_trace)

        # Step 3: Extract structured fields with BBox source grounding
        fields, summary, extract_trace = self.router_extractor.extract(parsed, category)
        traces.append(extract_trace)

        doc = DocumentRecord(
            filename=parsed.filename,
            file_path=parsed.file_path,
            file_hash=parsed.file_hash,
            file_type=parsed.file_type,
            page_count=parsed.page_count,
            category=category,
            summary=summary,
            fields=fields,
            raw_text=parsed.full_text,
            page_texts=[p.text for p in parsed.pages],
        )
        if existing_doc_id:
            doc.id = existing_doc_id

        # Step 4: Two-layer Verification (Deterministic + Reflexion)
        memory_rules = self.db.list_memory_rules(active_only=True) if self.settings.enable_long_term_memory else []
        issues, verify_traces = self.verifier.verify(
            doc, memory_rules, max_reflexion_rounds=self.settings.max_reflexion_rounds
        )
        doc.issues = issues
        traces.extend(verify_traces)

        # Compute overall confidence & controlled status
        non_empty_confs = [f.confidence for f in doc.fields if str(f.value).strip()]
        doc.overall_confidence = round(
            sum(non_empty_confs) / max(1, len(non_empty_confs)), 2
        )

        if doc.unresolved_errors() or doc.unresolved_warnings() or doc.overall_confidence < self.settings.auto_approve_threshold:
            doc.status = "needs_review"
        else:
            doc.status = "verified"

        # Step 5: Index into Hybrid RAG store
        t_idx = time.perf_counter()
        n_chunks = self.rag.index_document(doc)
        traces.append(
            AgentTraceStep(
                step_name="Index · Lập chỉ mục Kho tri thức Hybrid RAG",
                agent="KnowledgeIndexer",
                status="completed",
                duration_ms=int((time.perf_counter() - t_idx) * 1000),
                summary=f"Đã lưu {n_chunks} đoạn văn bản (BM25 + Dense vector cục bộ) vào Kho tri thức.",
                reasoning="Sẵn sàng cho tra cứu trích dẫn và đối chiếu chéo đa tài liệu.",
            )
        )

        doc.traces = traces
        self.db.save_document(doc)
        self.db.append_audit(
            actor="agent:orchestrator",
            action="DOCUMENT_PROCESSED",
            target_type="document",
            target_id=doc.id,
            details={
                "filename": doc.filename,
                "category": doc.category.value,
                "status": doc.status,
                "confidence": doc.overall_confidence,
                "errors": len(doc.unresolved_errors()),
                "warnings": len(doc.unresolved_warnings()),
            },
        )
        return doc

    def edit_field(
        self,
        doc_id: str,
        field_key: str,
        new_value: str,
        save_memory_pattern: bool = False,
    ) -> Optional[DocumentRecord]:
        doc = self.db.get_document(doc_id)
        if not doc:
            return None
        fmap = doc.field_map()
        if field_key not in fmap:
            return doc

        field = fmap[field_key]
        old_val = field.value
        if str(old_val) == str(new_value):
            return doc

        if field.original_value is None:
            field.original_value = old_val
        field.value = new_value
        field.confidence = 1.0
        field.verification_status = "human_edited"
        field.verification_note = f"Người dùng chỉnh từ '{old_val}' → '{new_value}'"

        # Re-run deterministic checks cleanly after human edit
        memory_rules = self.db.list_memory_rules(active_only=True)
        new_issues = self.verifier._run_deterministic_rules(doc, memory_rules)
        doc.issues = new_issues
        self.verifier._apply_field_statuses(doc, doc.issues)

        if not doc.unresolved_errors():
            doc.status = "verified" if doc.status != "approved" else "approved"

        self.db.save_document(doc)
        self.db.append_audit(
            actor="user",
            action="FIELD_EDITED",
            target_type="document",
            target_id=doc.id,
            details={
                "field_key": field_key,
                "old_value": str(old_val),
                "new_value": str(new_value),
            },
        )

        if save_memory_pattern:
            rule = MemoryRule(
                title=f"Mẫu chỉnh sửa · {field.label} ({doc.category.display_vi})",
                category=doc.category,
                rule_type="correction_pattern",
                rule_text=f"Khi trích xuất '{field.label}' cho {doc.category.display_vi}, ưu tiên chuẩn hóa theo định dạng như '{new_value}'.",
            )
            self.db.save_memory_rule(rule)
            self.db.append_audit(
                actor="user",
                action="MEMORY_RULE_LEARNED",
                target_type="memory_rule",
                target_id=rule.id,
                details={"title": rule.title},
            )
        return doc

    def approve_document(
        self, doc_id: str, approver: str = "Chuyên viên kiểm duyệt", force: bool = False
    ) -> tuple[Optional[DocumentRecord], str]:
        doc = self.db.get_document(doc_id)
        if not doc:
            return None, "Không tìm thấy tài liệu."

        if doc.unresolved_errors() and not force:
            return (
                doc,
                f"Còn {len(doc.unresolved_errors())} lỗi nghiêm trọng chưa xử lý. Hãy sửa trường lỗi hoặc xác nhận duyệt ngoại lệ.",
            )

        doc.status = "approved"
        doc.approved_by = approver
        doc.approved_at = utc_now_iso()
        for f in doc.fields:
            if f.verification_status in ("verified", "warning", "pending"):
                f.verification_status = "human_approved"
        for iss in doc.issues:
            iss.resolved = True

        self.db.save_document(doc)
        self.db.append_audit(
            actor="user",
            action="DOCUMENT_APPROVED",
            target_type="document",
            target_id=doc.id,
            details={
                "filename": doc.filename,
                "approver": approver,
                "force_override": force,
            },
        )
        return doc, "Đã phê duyệt tài liệu và ghi nhận vào nhật ký kiểm toán."

    def reject_document(self, doc_id: str, reason: str = "Không đạt yêu cầu xác minh") -> Optional[DocumentRecord]:
        doc = self.db.get_document(doc_id)
        if not doc:
            return None
        doc.status = "rejected"
        self.db.save_document(doc)
        self.db.append_audit(
            actor="user",
            action="DOCUMENT_REJECTED",
            target_type="document",
            target_id=doc.id,
            details={"filename": doc.filename, "reason": reason},
        )
        return doc

    def reconcile_documents(self, left_doc_id: str, right_doc_id: str) -> Optional[ReconciliationReport]:
        left = self.db.get_document(left_doc_id)
        right = self.db.get_document(right_doc_id)
        if not left or not right:
            return None
        report = self.reconciler.reconcile(left, right)
        self.db.save_reconciliation(report)
        self.db.append_audit(
            actor="agent:reconciler",
            action="RECONCILIATION_COMPLETED",
            target_type="reconciliation",
            target_id=report.id,
            details={
                "mode": report.mode,
                "left": left.filename,
                "right": right.filename,
                "status": report.overall_status,
                "match_score": report.match_score,
            },
        )
        return report

    def ask_knowledge(self, question: str, scope_doc_id: Optional[str] = None) -> RAGAnswer:
        answer = self.rag.query(question, scope_doc_id=scope_doc_id)
        self.db.append_audit(
            actor="agent:rag",
            action="KNOWLEDGE_QUERY",
            target_type="knowledge",
            target_id=scope_doc_id or "all_docs",
            details={
                "query": question,
                "citations": len(answer.citations),
                "memory_applied": answer.memory_applied,
            },
        )
        return answer
