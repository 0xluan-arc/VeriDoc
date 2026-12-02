from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal, Optional
import uuid

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def new_id(prefix: str = "id") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class DocumentCategory(str, Enum):
    INVOICE = "invoice"
    PURCHASE_ORDER = "purchase_order"
    DELIVERY_NOTE = "delivery_note"
    CONTRACT = "contract"
    ADDENDUM = "addendum"
    INTERNAL_POLICY = "internal_policy"
    CUSTOMER_CASE = "customer_case"
    COMPLAINT = "complaint"
    SERVICE_POLICY = "service_policy"
    GENERAL = "general"

    @property
    def display_vi(self) -> str:
        mapping = {
            self.INVOICE: "Hóa đơn GTGT",
            self.PURCHASE_ORDER: "Đơn đặt hàng (PO)",
            self.DELIVERY_NOTE: "Biên bản giao nhận",
            self.CONTRACT: "Hợp đồng",
            self.ADDENDUM: "Phụ lục hợp đồng",
            self.INTERNAL_POLICY: "Chính sách nội bộ",
            self.CUSTOMER_CASE: "Hồ sơ khách hàng",
            self.COMPLAINT: "Đơn khiếu nại",
            self.SERVICE_POLICY: "Quy định dịch vụ",
            self.GENERAL: "Tài liệu chung",
        }
        return mapping.get(self, self.value)

    @property
    def domain_pack(self) -> str:
        if self in (self.INVOICE, self.PURCHASE_ORDER, self.DELIVERY_NOTE):
            return "Kế toán & Vận hành"
        if self in (self.CONTRACT, self.ADDENDUM, self.INTERNAL_POLICY):
            return "Pháp lý & Doanh nghiệp"
        if self in (self.CUSTOMER_CASE, self.COMPLAINT, self.SERVICE_POLICY):
            return "CSKH & Xử lý hồ sơ"
        return "Tổng hợp"


class BoundingBox(BaseModel):
    page: int = 1
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    y1: float = 0.0
    page_width: float = 595.0
    page_height: float = 842.0


class ExtractedField(BaseModel):
    key: str
    label: str
    value: Any = ""
    field_type: Literal["text", "currency", "date", "number", "tax_id", "list", "status"] = "text"
    confidence: float = 0.0
    source_quote: str = ""
    page: int = 1
    bbox: Optional[BoundingBox] = None
    verification_status: Literal[
        "verified", "warning", "failed", "pending", "human_approved", "human_edited"
    ] = "pending"
    verification_note: str = ""
    original_value: Optional[Any] = None
    required: bool = False


class VerificationIssue(BaseModel):
    id: str = Field(default_factory=lambda: new_id("iss"))
    rule_id: str
    severity: Literal["info", "warning", "error"] = "warning"
    layer: Literal["deterministic", "reflexion", "reconciliation", "policy"] = "deterministic"
    field_key: Optional[str] = None
    title: str
    detail: str
    suggested_fix: Optional[str] = None
    resolved: bool = False


class AgentTraceStep(BaseModel):
    step_name: str
    agent: str
    status: Literal["completed", "warning", "retried", "failed"] = "completed"
    duration_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    summary: str = ""
    reasoning: str = ""
    timestamp: str = Field(default_factory=utc_now_iso)


class DocumentRecord(BaseModel):
    id: str = Field(default_factory=lambda: new_id("doc"))
    filename: str
    file_path: str
    file_hash: str = ""
    file_type: str = "pdf"
    page_count: int = 1
    category: DocumentCategory = DocumentCategory.GENERAL
    status: Literal[
        "new", "processing", "needs_review", "verified", "approved", "rejected"
    ] = "new"
    overall_confidence: float = 0.0
    summary: str = ""
    fields: list[ExtractedField] = Field(default_factory=list)
    issues: list[VerificationIssue] = Field(default_factory=list)
    traces: list[AgentTraceStep] = Field(default_factory=list)
    raw_text: str = ""
    page_texts: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    approved_by: Optional[str] = None
    approved_at: Optional[str] = None

    def field_map(self) -> dict[str, ExtractedField]:
        return {f.key: f for f in self.fields}

    def unresolved_errors(self) -> list[VerificationIssue]:
        return [i for i in self.issues if not i.resolved and i.severity == "error"]

    def unresolved_warnings(self) -> list[VerificationIssue]:
        return [i for i in self.issues if not i.resolved and i.severity == "warning"]


class ReconciliationDiff(BaseModel):
    field_key: str
    label: str
    left_value: str
    right_value: str
    match_status: Literal["matched", "mismatch", "missing", "policy_violation"] = "matched"
    severity: Literal["info", "warning", "error"] = "info"
    explanation: str = ""


class ReconciliationReport(BaseModel):
    id: str = Field(default_factory=lambda: new_id("rec"))
    mode: Literal["cross_document", "policy_compliance"] = "cross_document"
    left_doc_id: str
    left_doc_name: str
    right_doc_id: str
    right_doc_name: str
    overall_status: Literal["matched", "needs_review", "conflict"] = "matched"
    match_score: float = 1.0
    summary: str = ""
    recommended_response: str = ""
    diffs: list[ReconciliationDiff] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)


class MemoryRule(BaseModel):
    id: str = Field(default_factory=lambda: new_id("mem"))
    title: str
    category: DocumentCategory = DocumentCategory.GENERAL
    rule_type: Literal["business_rule", "correction_pattern", "policy_constraint"] = "business_rule"
    rule_text: str
    active: bool = True
    hit_count: int = 0
    created_at: str = Field(default_factory=utc_now_iso)


class RAGCitation(BaseModel):
    doc_id: str
    filename: str
    page: int = 1
    quote: str
    score: float = 0.0
    bbox: Optional[BoundingBox] = None


class RAGAnswer(BaseModel):
    query: str
    sub_queries: list[str] = Field(default_factory=list)
    answer: str
    citations: list[RAGCitation] = Field(default_factory=list)
    memory_applied: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    duration_ms: int = 0


class ActionProposal(BaseModel):
    id: str = Field(default_factory=lambda: new_id("act"))
    tool_name: str
    server_name: str = "veridoc-mcp"
    title: str
    description: str
    doc_ids: list[str] = Field(default_factory=list)
    arguments: dict[str, Any] = Field(default_factory=dict)
    preview_lines: list[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "medium"
    status: Literal[
        "pending_approval", "approved", "executed", "rejected", "failed"
    ] = "pending_approval"
    result_summary: str = ""
    created_at: str = Field(default_factory=utc_now_iso)
    decided_at: Optional[str] = None


class AuditEntry(BaseModel):
    id: str = Field(default_factory=lambda: new_id("aud"))
    timestamp: str = Field(default_factory=utc_now_iso)
    actor: str = "system"
    action: str
    target_type: str
    target_id: str
    details: dict[str, Any] = Field(default_factory=dict)


class EvalRunReport(BaseModel):
    id: str = Field(default_factory=lambda: new_id("evl"))
    timestamp: str = Field(default_factory=utc_now_iso)
    total_docs: int = 0
    verified_or_approved: int = 0
    avg_confidence: float = 0.0
    deterministic_pass_rate: float = 0.0
    human_edit_rate: float = 0.0
    avg_latency_ms: float = 0.0
    total_tokens: int = 0
    golden_checks_passed: int = 0
    golden_checks_total: int = 0
    notes: str = ""
