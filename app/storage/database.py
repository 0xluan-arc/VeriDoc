from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Optional

from app.agents.schemas.models import (
    ActionProposal,
    AuditEntry,
    DocumentCategory,
    DocumentRecord,
    EvalRunReport,
    MemoryRule,
    ReconciliationReport,
    utc_now_iso,
)
from app.config import DB_PATH, ensure_directories


DEFAULT_MEMORY_RULES: list[dict] = [
    {
        "id": "mem_rule_vat_math",
        "title": "Kiểm tra cộng tổng hóa đơn GTGT",
        "category": DocumentCategory.INVOICE.value,
        "rule_type": "business_rule",
        "rule_text": "Tiền hàng chưa thuế + Tiền thuế VAT phải khớp tuyệt đối với Tổng tiền thanh toán (sai số tối đa 1.000 VND do làm tròn).",
    },
    {
        "id": "mem_rule_contract_penalty",
        "title": "Hợp đồng trên 50 triệu bắt buộc có điều khoản phạt & NDA",
        "category": DocumentCategory.CONTRACT.value,
        "rule_type": "policy_constraint",
        "rule_text": "Mọi hợp đồng có giá trị từ 50.000.000 VND trở lên bắt buộc phải có điều khoản phạt vi phạm tiến độ và điều khoản bảo mật (NDA).",
    },
    {
        "id": "mem_rule_refund_window",
        "title": "Giới hạn hoàn tiền CSKH theo chính sách chuẩn",
        "category": DocumentCategory.COMPLAINT.value,
        "rule_type": "policy_constraint",
        "rule_text": "Yêu cầu hoàn tiền trên 5.000.000 VND hoặc quá 14 ngày kể từ ngày nhận hàng phải chuyển phê duyệt cấp quản lý và yêu cầu đủ chứng từ đính kèm.",
    },
    {
        "id": "mem_rule_po_match",
        "title": "Hóa đơn bắt buộc đối chiếu khớp PO và Biên bản giao nhận",
        "category": DocumentCategory.INVOICE.value,
        "rule_type": "business_rule",
        "rule_text": "Không được tự động duyệt chi nếu tổng tiền hóa đơn vượt quá giá trị PO tham chiếu hoặc chưa khớp mã số thuế nhà cung cấp.",
    },
]


class VeriDocDatabase:
    """Thread-safe local-first SQLite repository for VeriDoc."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        ensure_directories()
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()
        self._seed_default_memory()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    file_hash TEXT,
                    category TEXT NOT NULL,
                    status TEXT NOT NULL,
                    overall_confidence REAL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reconciliations (
                    id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    left_doc_id TEXT NOT NULL,
                    right_doc_id TEXT NOT NULL,
                    overall_status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memory_rules (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    rule_type TEXT NOT NULL,
                    rule_text TEXT NOT NULL,
                    active INTEGER DEFAULT 1,
                    hit_count INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rag_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    page INTEGER DEFAULT 1,
                    content TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS action_proposals (
                    id TEXT PRIMARY KEY,
                    tool_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target_type TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    details_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS eval_runs (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                """
            )

    def _seed_default_memory(self) -> None:
        with self._lock, self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM memory_rules").fetchone()[0]
            if count == 0:
                now = utc_now_iso()
                for item in DEFAULT_MEMORY_RULES:
                    conn.execute(
                        """
                        INSERT INTO memory_rules (id, title, category, rule_type, rule_text, active, hit_count, created_at)
                        VALUES (?, ?, ?, ?, ?, 1, 0, ?)
                        """,
                        (
                            item["id"],
                            item["title"],
                            item["category"],
                            item["rule_type"],
                            item["rule_text"],
                            now,
                        ),
                    )

    # ---------------- Documents ----------------
    def save_document(self, doc: DocumentRecord) -> None:
        doc.updated_at = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO documents
                (id, filename, file_path, file_hash, category, status, overall_confidence, created_at, updated_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc.id,
                    doc.filename,
                    doc.file_path,
                    doc.file_hash,
                    doc.category.value,
                    doc.status,
                    doc.overall_confidence,
                    doc.created_at,
                    doc.updated_at,
                    doc.model_dump_json(),
                ),
            )

    def get_document(self, doc_id: str) -> Optional[DocumentRecord]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM documents WHERE id = ?", (doc_id,)
            ).fetchone()
            if not row:
                return None
            return DocumentRecord.model_validate_json(row["payload_json"])

    def list_documents(self) -> list[DocumentRecord]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM documents ORDER BY updated_at DESC"
            ).fetchall()
            return [DocumentRecord.model_validate_json(r["payload_json"]) for r in rows]

    def delete_document(self, doc_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            conn.execute("DELETE FROM rag_chunks WHERE doc_id = ?", (doc_id,))

    # ---------------- Reconciliations ----------------
    def save_reconciliation(self, report: ReconciliationReport) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO reconciliations
                (id, mode, left_doc_id, right_doc_id, overall_status, created_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.id,
                    report.mode,
                    report.left_doc_id,
                    report.right_doc_id,
                    report.overall_status,
                    report.created_at,
                    report.model_dump_json(),
                ),
            )

    def list_reconciliations(self) -> list[ReconciliationReport]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM reconciliations ORDER BY created_at DESC"
            ).fetchall()
            return [ReconciliationReport.model_validate_json(r["payload_json"]) for r in rows]

    # ---------------- Long-Term Memory Rules ----------------
    def save_memory_rule(self, rule: MemoryRule) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO memory_rules
                (id, title, category, rule_type, rule_text, active, hit_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rule.id,
                    rule.title,
                    rule.category.value,
                    rule.rule_type,
                    rule.rule_text,
                    1 if rule.active else 0,
                    rule.hit_count,
                    rule.created_at,
                ),
            )

    def list_memory_rules(self, active_only: bool = False) -> list[MemoryRule]:
        query = "SELECT * FROM memory_rules"
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY created_at DESC"
        with self._lock, self._connect() as conn:
            rows = conn.execute(query).fetchall()
            return [
                MemoryRule(
                    id=r["id"],
                    title=r["title"],
                    category=DocumentCategory(r["category"]),
                    rule_type=r["rule_type"],
                    rule_text=r["rule_text"],
                    active=bool(r["active"]),
                    hit_count=r["hit_count"],
                    created_at=r["created_at"],
                )
                for r in rows
            ]

    def increment_memory_hit(self, rule_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE memory_rules SET hit_count = hit_count + 1 WHERE id = ?",
                (rule_id,),
            )

    def delete_memory_rule(self, rule_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM memory_rules WHERE id = ?", (rule_id,))

    # ---------------- RAG Chunks ----------------
    def replace_doc_chunks(self, doc_id: str, chunks: list[dict]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM rag_chunks WHERE doc_id = ?", (doc_id,))
            now = utc_now_iso()
            for ch in chunks:
                conn.execute(
                    """
                    INSERT INTO rag_chunks (chunk_id, doc_id, filename, page, content, embedding_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ch["chunk_id"],
                        doc_id,
                        ch["filename"],
                        ch["page"],
                        ch["content"],
                        json.dumps(ch["embedding"]),
                        now,
                    ),
                )

    def list_all_chunks(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM rag_chunks").fetchall()
            return [
                {
                    "chunk_id": r["chunk_id"],
                    "doc_id": r["doc_id"],
                    "filename": r["filename"],
                    "page": r["page"],
                    "content": r["content"],
                    "embedding": json.loads(r["embedding_json"]),
                }
                for r in rows
            ]

    # ---------------- Controlled MCP Action Proposals ----------------
    def save_action_proposal(self, proposal: ActionProposal) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO action_proposals
                (id, tool_name, status, created_at, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    proposal.id,
                    proposal.tool_name,
                    proposal.status,
                    proposal.created_at,
                    proposal.model_dump_json(),
                ),
            )

    def list_action_proposals(self) -> list[ActionProposal]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM action_proposals ORDER BY created_at DESC"
            ).fetchall()
            return [ActionProposal.model_validate_json(r["payload_json"]) for r in rows]

    # ---------------- Immutable Audit Trail ----------------
    def append_audit(
        self,
        actor: str,
        action: str,
        target_type: str,
        target_id: str,
        details: Optional[dict] = None,
    ) -> AuditEntry:
        entry = AuditEntry(
            actor=actor,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details or {},
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (id, timestamp, actor, action, target_type, target_id, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.id,
                    entry.timestamp,
                    entry.actor,
                    entry.action,
                    entry.target_type,
                    entry.target_id,
                    json.dumps(entry.details, ensure_ascii=False),
                ),
            )
        return entry

    def list_audit_logs(self, limit: int = 200) -> list[AuditEntry]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
            return [
                AuditEntry(
                    id=r["id"],
                    timestamp=r["timestamp"],
                    actor=r["actor"],
                    action=r["action"],
                    target_type=r["target_type"],
                    target_id=r["target_id"],
                    details=json.loads(r["details_json"]),
                )
                for r in rows
            ]

    # ---------------- Eval Runs ----------------
    def save_eval_run(self, report: EvalRunReport) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO eval_runs (id, timestamp, payload_json) VALUES (?, ?, ?)",
                (report.id, report.timestamp, report.model_dump_json()),
            )

    def list_eval_runs(self, limit: int = 30) -> list[EvalRunReport]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM eval_runs ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
            return [EvalRunReport.model_validate_json(r["payload_json"]) for r in rows]
