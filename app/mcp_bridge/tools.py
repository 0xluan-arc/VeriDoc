from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import openpyxl
from openpyxl.styles import Font, PatternFill
from mcp.types import Tool as MCPTool

from app.agents.schemas.models import ActionProposal, DocumentRecord, utc_now_iso
from app.config import EXPORTS_DIR, ORGANIZED_DIR, ensure_directories
from app.storage.database import VeriDocDatabase


def get_mcp_tool_definitions() -> list[MCPTool]:
    """Standard Model Context Protocol (MCP) tool definitions exposed by VeriDoc."""
    return [
        MCPTool(
            name="export_verified_excel",
            description="Xuất dữ liệu đã trích xuất và kết quả xác minh của tài liệu ra tệp Excel (.xlsx) chuẩn hóa.",
            inputSchema={
                "type": "object",
                "properties": {
                    "doc_id": {"type": "string", "description": "ID tài liệu đã xác minh"},
                    "output_filename": {"type": "string", "description": "Tên file Excel đầu ra"},
                },
                "required": ["doc_id"],
            },
        ),
        MCPTool(
            name="organize_verified_file",
            description="Sao chép và đổi tên tệp tài liệu theo chuẩn quy ước (Ngày_Loại_SốChứngTừ) vào thư mục lưu trữ Windows.",
            inputSchema={
                "type": "object",
                "properties": {
                    "doc_id": {"type": "string", "description": "ID tài liệu"},
                },
                "required": ["doc_id"],
            },
        ),
        MCPTool(
            name="draft_response_email",
            description="Soạn nháp email thông báo sai lệch, phản hồi khách hàng hoặc đề nghị phê duyệt (.eml) lưu tại thư mục exports.",
            inputSchema={
                "type": "object",
                "properties": {
                    "doc_id": {"type": "string"},
                    "recipient": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["doc_id", "subject", "body"],
            },
        ),
        MCPTool(
            name="export_audit_json_webhook",
            description="Xuất gói JSON chuẩn hóa kèm chữ ký kiểm toán (và gửi tới Webhook ERP/CRM nếu cấu hình).",
            inputSchema={
                "type": "object",
                "properties": {
                    "doc_id": {"type": "string"},
                    "webhook_url": {"type": "string"},
                },
                "required": ["doc_id"],
            },
        ),
    ]


class ControlledMCPBridge:
    """
    Human-in-the-Loop MCP Action Planner & Executor.
    Rule: Propose first with human-readable preview -> NEVER execute until explicitly approved.
    """

    def __init__(self, db: VeriDocDatabase) -> None:
        self.db = db
        ensure_directories()

    def list_tools(self) -> list[MCPTool]:
        return get_mcp_tool_definitions()

    def propose_excel_export(self, doc: DocumentRecord) -> ActionProposal:
        safe_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", Path(doc.filename).stem)[:40]
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_file = f"VeriDoc_{safe_name}_{ts}.xlsx"
        out_path = str(EXPORTS_DIR / out_file)

        proposal = ActionProposal(
            tool_name="export_verified_excel",
            server_name="veridoc-mcp",
            title=f"Xuất Excel chuẩn hóa · {doc.filename}",
            description="Tạo sổ tính Excel gồm 2 sheet: Dữ liệu trích xuất có độ tin cậy & Nhật ký kiểm tra xác minh.",
            doc_ids=[doc.id],
            arguments={"doc_id": doc.id, "output_path": out_path},
            preview_lines=[
                f"Tài liệu nguồn: {doc.filename} ({doc.category.display_vi})",
                f"Số trường dữ liệu sẽ xuất: {len(doc.fields)} trường",
                f"Tệp đích: {out_path}",
                "Chế độ: Chỉ tạo tệp mới, không ghi đè tệp gốc.",
            ],
            risk_level="low",
        )
        self.db.save_action_proposal(proposal)
        self.db.append_audit("agent:mcp_planner", "ACTION_PROPOSED", "action", proposal.id, {"tool": proposal.tool_name})
        return proposal

    def propose_file_organize(self, doc: DocumentRecord) -> ActionProposal:
        fmap = doc.field_map()
        doc_no = ""
        for k in ("document_number", "case_number"):
            if k in fmap and str(fmap[k].value).strip():
                doc_no = str(fmap[k].value).strip()
                break
        safe_no = re.sub(r"[^a-zA-Z0-9_\-]", "-", doc_no or Path(doc.filename).stem)[:32]
        date_prefix = datetime.now().strftime("%Y-%m-%d")
        ext = Path(doc.filename).suffix or ".pdf"
        cat_folder = doc.category.value
        dest_path = str(ORGANIZED_DIR / cat_folder / f"{date_prefix}_{cat_folder}_{safe_no}{ext}")

        proposal = ActionProposal(
            tool_name="organize_verified_file",
            server_name="veridoc-mcp",
            title=f"Lưu trữ & Đổi tên chuẩn hóa · {doc.filename}",
            description="Sao chép tài liệu vào thư mục phân loại theo nghiệp vụ với tên tệp chuẩn hóa.",
            doc_ids=[doc.id],
            arguments={"doc_id": doc.id, "source_path": doc.file_path, "dest_path": dest_path},
            preview_lines=[
                f"Nguồn: {doc.file_path}",
                f"Đích: {dest_path}",
                "Thao tác: Sao chép an toàn (giữ nguyên tệp gốc).",
            ],
            risk_level="medium",
        )
        self.db.save_action_proposal(proposal)
        self.db.append_audit("agent:mcp_planner", "ACTION_PROPOSED", "action", proposal.id, {"tool": proposal.tool_name})
        return proposal

    def propose_email_draft(
        self,
        doc: DocumentRecord,
        recipient: str = "doitac@company.vn",
        custom_body: str = "",
    ) -> ActionProposal:
        errs = doc.unresolved_errors()
        warns = doc.unresolved_warnings()
        if errs or warns:
            subject = f"[VeriDoc] Yêu cầu xác minh sai lệch hồ sơ: {doc.filename}"
            issues_lines = "\n".join(f"- [{i.severity.upper()}] {i.title}: {i.detail}" for i in (errs + warns))
            body = custom_body or (
                f"Kính gửi Quý đối tác / Bộ phận liên quan,\n\n"
                f"Hệ thống kiểm duyệt tài liệu VeriDoc ghi nhận các điểm cần làm rõ đối với hồ sơ '{doc.filename}':\n"
                f"{issues_lines}\n\n"
                f"Kính đề nghị kiểm tra và gửi bản điều chỉnh sớm để hoàn tất thủ tục.\n\nTrân trọng."
            )
        else:
            subject = f"[VeriDoc] Xác nhận hồ sơ đạt chuẩn: {doc.filename}"
            body = custom_body or (
                f"Kính gửi Quý đối tác / Bộ phận liên quan,\n\n"
                f"Hồ sơ '{doc.filename}' ({doc.category.display_vi}) đã được xác minh đầy đủ các tiêu chí "
                f"với độ tin cậy {int(doc.overall_confidence * 100)}% và sẵn sàng chuyển bước tiếp theo.\n\nTrân trọng."
            )

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = str(EXPORTS_DIR / f"DraftEmail_{doc.id}_{ts}.eml")

        proposal = ActionProposal(
            tool_name="draft_response_email",
            server_name="veridoc-mcp",
            title=f"Soạn nháp Email phản hồi · {doc.filename}",
            description="Tạo tệp nháp email (.eml) mở được trực tiếp bằng Outlook/Mail trên Windows (không tự gửi).",
            doc_ids=[doc.id],
            arguments={
                "doc_id": doc.id,
                "recipient": recipient,
                "subject": subject,
                "body": body,
                "output_path": out_path,
            },
            preview_lines=[
                f"Người nhận: {recipient}",
                f"Tiêu đề: {subject}",
                f"Tệp nháp (.eml): {out_path}",
                f"Xem trước nội dung: {body[:160].replace(chr(10), ' ')}...",
            ],
            risk_level="medium",
        )
        self.db.save_action_proposal(proposal)
        self.db.append_audit("agent:mcp_planner", "ACTION_PROPOSED", "action", proposal.id, {"tool": proposal.tool_name})
        return proposal

    def propose_json_webhook(self, doc: DocumentRecord, webhook_url: str = "") -> ActionProposal:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = str(EXPORTS_DIR / f"ERP_Payload_{doc.id}_{ts}.json")
        risk = "high" if webhook_url.strip() else "low"

        proposal = ActionProposal(
            tool_name="export_audit_json_webhook",
            server_name="veridoc-mcp",
            title=f"Xuất JSON tích hợp ERP/CRM · {doc.filename}",
            description="Đóng gói dữ liệu đã xác minh + dấu vết kiểm toán dưới dạng JSON chuẩn"
            + (" và đẩy tới Webhook." if webhook_url.strip() else "."),
            doc_ids=[doc.id],
            arguments={
                "doc_id": doc.id,
                "output_path": out_path,
                "webhook_url": webhook_url.strip(),
            },
            preview_lines=[
                f"Tài liệu: {doc.filename} (Trạng thái: {doc.status})",
                f"Lưu tệp JSON cục bộ: {out_path}",
                f"Webhook đích: {webhook_url.strip() or '(Chỉ lưu cục bộ, không gửi mạng)'}",
            ],
            risk_level=risk,
        )
        self.db.save_action_proposal(proposal)
        self.db.append_audit("agent:mcp_planner", "ACTION_PROPOSED", "action", proposal.id, {"tool": proposal.tool_name})
        return proposal

    def approve_and_execute(self, proposal_id: str) -> ActionProposal:
        proposals = {p.id: p for p in self.db.list_action_proposals()}
        prop = proposals.get(proposal_id)
        if not prop:
            raise ValueError("Không tìm thấy đề xuất hành động.")

        prop.status = "approved"
        prop.decided_at = utc_now_iso()
        self.db.append_audit("user", "ACTION_APPROVED", "action", prop.id, {"tool": prop.tool_name})

        try:
            result = self._execute_tool(prop)
            prop.status = "executed"
            prop.result_summary = result
            self.db.append_audit(
                "agent:mcp_executor",
                "ACTION_EXECUTED",
                "action",
                prop.id,
                {"tool": prop.tool_name, "result": result},
            )
        except Exception as exc:
            prop.status = "failed"
            prop.result_summary = f"Lỗi thực thi: {exc}"
            self.db.append_audit(
                "agent:mcp_executor",
                "ACTION_FAILED",
                "action",
                prop.id,
                {"tool": prop.tool_name, "error": str(exc)},
            )

        self.db.save_action_proposal(prop)
        return prop

    def reject_proposal(self, proposal_id: str) -> ActionProposal:
        proposals = {p.id: p for p in self.db.list_action_proposals()}
        prop = proposals.get(proposal_id)
        if not prop:
            raise ValueError("Không tìm thấy đề xuất hành động.")
        prop.status = "rejected"
        prop.decided_at = utc_now_iso()
        prop.result_summary = "Đã từ chối bởi người dùng tại cổng kiểm duyệt."
        self.db.save_action_proposal(prop)
        self.db.append_audit("user", "ACTION_REJECTED", "action", prop.id, {"tool": prop.tool_name})
        return prop

    def _execute_tool(self, prop: ActionProposal) -> str:
        args = prop.arguments
        doc = self.db.get_document(args["doc_id"])
        if not doc:
            raise FileNotFoundError("Tài liệu nguồn không còn tồn tại trong cơ sở dữ liệu.")

        if prop.tool_name == "export_verified_excel":
            out_path = Path(args["output_path"])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Extracted_Data"

            header_fill = PatternFill("solid", fgColor="2563EB")
            header_font = Font(bold=True, color="FFFFFF")
            headers = ["Mã trường", "Tên trường", "Giá trị", "Độ tin cậy", "Trạng thái xác minh", "Trang", "Trích dẫn nguồn"]
            ws.append(headers)
            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font

            for f in doc.fields:
                ws.append([
                    f.key,
                    f.label,
                    str(f.value),
                    f"{int(f.confidence * 100)}%",
                    f.verification_status,
                    f.page,
                    f.source_quote,
                ])

            ws2 = wb.create_sheet("Verification_Issues")
            ws2.append(["Mã quy tắc", "Mức độ", "Lớp kiểm tra", "Tiêu đề", "Chi tiết", "Đề xuất xử lý"])
            for cell in ws2[1]:
                cell.fill = header_fill
                cell.font = header_font
            for iss in doc.issues:
                ws2.append([iss.rule_id, iss.severity, iss.layer, iss.title, iss.detail, iss.suggested_fix or ""])

            for sheet in (ws, ws2):
                for col in sheet.columns:
                    max_len = max((len(str(c.value or "")) for c in col), default=12)
                    sheet.column_dimensions[col[0].column_letter].width = min(48, max(14, max_len + 3))

            wb.save(str(out_path))
            return f"Đã xuất Excel thành công tại: {out_path}"

        if prop.tool_name == "organize_verified_file":
            src = Path(args["source_path"])
            dst = Path(args["dest_path"])
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            return f"Đã sao chép & chuẩn hóa tên tệp tại: {dst}"

        if prop.tool_name == "draft_response_email":
            out_path = Path(args["output_path"])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            eml = (
                f"To: {args.get('recipient', '')}\n"
                f"Subject: {args.get('subject', '')}\n"
                f"Content-Type: text/plain; charset=utf-8\n"
                f"X-Unsent: 1\n\n"
                f"{args.get('body', '')}\n"
            )
            out_path.write_text(eml, encoding="utf-8")
            return f"Đã tạo nháp email (.eml) tại: {out_path}"

        if prop.tool_name == "export_audit_json_webhook":
            out_path = Path(args["output_path"])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "veridoc_version": "0.1.0",
                "exported_at": utc_now_iso(),
                "document": {
                    "id": doc.id,
                    "filename": doc.filename,
                    "file_hash": doc.file_hash,
                    "category": doc.category.value,
                    "status": doc.status,
                    "overall_confidence": doc.overall_confidence,
                    "approved_by": doc.approved_by,
                    "approved_at": doc.approved_at,
                },
                "fields": {f.key: {"value": f.value, "confidence": f.confidence, "status": f.verification_status} for f in doc.fields},
                "issues": [i.model_dump() for i in doc.issues],
            }
            out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            url = args.get("webhook_url", "").strip()
            if url:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.post(url, json=payload)
                    resp.raise_for_status()
                return f"Đã lưu JSON ({out_path}) và gửi Webhook thành công (HTTP {resp.status_code})."
            return f"Đã xuất gói JSON kiểm toán tại: {out_path}"

        raise ValueError(f"Công cụ MCP chưa hỗ trợ: {prop.tool_name}")
