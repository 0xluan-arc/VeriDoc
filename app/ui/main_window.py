from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from qfluentwidgets import (
    FluentIcon,
    FluentWindow,
    InfoBar,
    InfoBarPosition,
    MessageBox,
    NavigationItemPosition,
)

from app.agents.orchestrator import VeriDocOrchestrator
from app.agents.schemas.models import (
    BoundingBox,
    DocumentCategory,
    DocumentRecord,
    MemoryRule,
)
from app.config import AppSettings, load_settings, save_settings
from app.document.sample_generator import generate_sample_pdfs
from app.evals.evaluator import AgentEvalEngine
from app.mcp_bridge.tools import ControlledMCPBridge
from app.storage.database import VeriDocDatabase
from app.ui.theme import apply_app_theme, build_global_qss
from app.ui.views import (
    ActionsView,
    AuditEvalView,
    InboxView,
    KnowledgeView,
    ReconcileView,
    SettingsView,
    WorkspaceView,
)
from app.ui.workers import AgentTaskWorker


class VeriDocMainWindow(FluentWindow):
    """Windows 11 Native Fluent Desktop Application for VeriDoc."""

    def __init__(self) -> None:
        super().__init__()
        self.settings: AppSettings = load_settings()
        self.db = VeriDocDatabase()
        self.orchestrator = VeriDocOrchestrator(self.db, self.settings)
        self.mcp = ControlledMCPBridge(self.db)
        self.evaluator = AgentEvalEngine(self.db, self.settings)
        self._active_workers: list[AgentTaskWorker] = []

        self._configure_window()
        self._init_views()
        self._connect_signals()
        self._apply_theme(self.settings)
        self.refresh_all()

    def _configure_window(self) -> None:
        self.setWindowTitle("VeriDoc — Intelligent Document Processing & Verification")
        self.resize(1360, 860)
        self.setMinimumSize(1080, 700)
        # Enable sleek Windows 11 Mica effect when supported
        try:
            self.setMicaEffectEnabled(True)
        except Exception:
            pass
        self.navigationInterface.setExpandWidth(220)

    def _init_views(self) -> None:
        self.inbox_view = InboxView(self)
        self.inbox_view.setObjectName("inboxView")

        self.workspace_view = WorkspaceView(self)
        self.workspace_view.setObjectName("workspaceView")

        self.reconcile_view = ReconcileView(self)
        self.reconcile_view.setObjectName("reconcileView")

        self.knowledge_view = KnowledgeView(self)
        self.knowledge_view.setObjectName("knowledgeView")

        self.actions_view = ActionsView(self)
        self.actions_view.setObjectName("actionsView")

        self.audit_eval_view = AuditEvalView(self)
        self.audit_eval_view.setObjectName("auditEvalView")

        self.settings_view = SettingsView(self.settings, self)
        self.settings_view.setObjectName("settingsView")

        self.addSubInterface(self.inbox_view, FluentIcon.HOME, "Hộp tài liệu")
        self.addSubInterface(self.workspace_view, FluentIcon.DOCUMENT, "Bàn xác minh")
        self.addSubInterface(self.reconcile_view, FluentIcon.SYNC, "Đối chiếu & Chính sách")
        self.addSubInterface(self.knowledge_view, FluentIcon.BOOK_SHELF, "Kho tri thức & Bộ nhớ")
        self.addSubInterface(self.actions_view, FluentIcon.SEND, "Cổng duyệt MCP")
        self.addSubInterface(self.audit_eval_view, FluentIcon.PIE_SINGLE, "Đánh giá & Kiểm toán")
        self.addSubInterface(
            self.settings_view,
            FluentIcon.SETTING,
            "Cài đặt",
            NavigationItemPosition.BOTTOM,
        )

    def _connect_signals(self) -> None:
        # Inbox
        self.inbox_view.document_selected.connect(self._open_in_workspace)
        self.inbox_view.ingest_files_requested.connect(self._ingest_files)
        self.inbox_view.load_samples_requested.connect(self._load_sample_pack)

        # Workspace
        self.workspace_view.field_edited.connect(self._on_field_edited)
        self.workspace_view.approve_requested.connect(self._on_approve_document)
        self.workspace_view.reject_requested.connect(self._on_reject_document)
        self.workspace_view.reprocess_requested.connect(self._on_reprocess_document)
        self.workspace_view.propose_mcp_requested.connect(self._on_propose_mcp)

        # Reconcile
        self.reconcile_view.reconcile_requested.connect(self._on_reconcile)
        self.reconcile_view.draft_email_from_report.connect(self._on_draft_email_from_reconcile)

        # Knowledge & Memory
        self.knowledge_view.ask_requested.connect(self._on_ask_knowledge)
        self.knowledge_view.citation_clicked.connect(self._on_citation_clicked)
        self.knowledge_view.memory_added.connect(self._on_memory_added)
        self.knowledge_view.memory_toggled.connect(self._on_memory_toggled)
        self.knowledge_view.memory_deleted.connect(self._on_memory_deleted)

        # MCP Actions Gate
        self.actions_view.approve_action.connect(self._on_approve_action)
        self.actions_view.reject_action.connect(self._on_reject_action)

        # Evals & Audit
        self.audit_eval_view.run_eval_requested.connect(self._on_run_eval)

        # Settings
        self.settings_view.settings_saved.connect(self._on_settings_saved)

    def _apply_theme(self, settings: AppSettings) -> None:
        apply_app_theme(settings.theme_mode, settings.accent_color)
        qss = build_global_qss(settings.theme_mode == "dark")
        app = QApplication.instance()
        if app:
            app.setStyleSheet(qss)
        self.inbox_view.set_model_label(settings.active_model_label())

    def _run_async(
        self,
        fn: Callable[..., Any],
        on_done: Callable[[Any], None],
        *args: Any,
        **kwargs: Any,
    ) -> None:
        self.inbox_view.set_busy(True)
        worker = AgentTaskWorker(fn, *args, **kwargs)
        self._active_workers.append(worker)

        def _cleanup() -> None:
            if worker in self._active_workers:
                self._active_workers.remove(worker)
            if not self._active_workers:
                self.inbox_view.set_busy(False)

        def _ok(res: Any) -> None:
            _cleanup()
            on_done(res)

        def _err(msg: str) -> None:
            _cleanup()
            self._toast("Lỗi xử lý", msg, is_error=True)

        worker.finished_ok.connect(_ok)
        worker.failed.connect(_err)
        worker.start()

    def _toast(self, title: str, content: str, is_error: bool = False, is_warning: bool = False) -> None:
        if is_error:
            InfoBar.error(title, content, parent=self, duration=4200, position=InfoBarPosition.TOP_RIGHT)
        elif is_warning:
            InfoBar.warning(title, content, parent=self, duration=3800, position=InfoBarPosition.TOP_RIGHT)
        else:
            InfoBar.success(title, content, parent=self, duration=3000, position=InfoBarPosition.TOP_RIGHT)

    def refresh_all(self) -> None:
        docs = self.db.list_documents()
        self.inbox_view.set_documents(docs)
        self.reconcile_view.set_documents(docs)
        self.knowledge_view.set_documents(docs)
        self.knowledge_view.set_memory_rules(self.db.list_memory_rules())
        self.actions_view.set_proposals(self.db.list_action_proposals())
        self.audit_eval_view.set_audit_logs(self.db.list_audit_logs())
        evals = self.db.list_eval_runs(limit=1)
        if evals:
            self.audit_eval_view.set_eval_report(evals[0])

    # ---------------- Handlers ----------------
    def _ingest_files(self, file_paths: list[str]) -> None:
        def _task() -> list[DocumentRecord]:
            return [self.orchestrator.process_document(p) for p in file_paths]

        def _done(docs: list[DocumentRecord]) -> None:
            self.refresh_all()
            if docs:
                self._toast("Đã hoàn tất xử lý", f"Đã phân tích & xác minh {len(docs)} tài liệu.")
                self._open_in_workspace(docs[-1].id)

        self._run_async(_task, _done)

    def _load_sample_pack(self) -> None:
        def _task() -> list[DocumentRecord]:
            paths = generate_sample_pdfs()
            existing_by_name = {d.filename: d.id for d in self.db.list_documents()}
            return [
                self.orchestrator.process_document(p, existing_doc_id=existing_by_name.get(p.name))
                for p in paths
            ]

        def _done(docs: list[DocumentRecord]) -> None:
            self.refresh_all()
            self._toast(
                "Đã nạp bộ mẫu 3 ngành",
                f"Đã tạo và xác minh {len(docs)} tài liệu PDF (Kế toán, Pháp lý, CSKH) kèm các tình huống sai lệch thực tế.",
            )
            if len(docs) >= 2:
                self._open_in_workspace(docs[1].id)

        self._run_async(_task, _done)

    def _open_in_workspace(
        self, doc_id: str, page: Optional[int] = None, bbox: Optional[BoundingBox] = None
    ) -> None:
        doc = self.db.get_document(doc_id)
        if not doc:
            return
        self.workspace_view.load_document(doc, highlight_page=page, highlight_bbox=bbox)
        self.switchTo(self.workspace_view)

    def _on_field_edited(self, doc_id: str, key: str, value: str, save_mem: bool) -> None:
        doc = self.orchestrator.edit_field(doc_id, key, value, save_memory_pattern=save_mem)
        if doc:
            self.workspace_view.load_document(doc)
            self.refresh_all()
            msg = "Đã cập nhật trường, chạy lại kiểm tra và lưu mẫu vào Bộ nhớ dài hạn." if save_mem else "Đã lưu chỉnh sửa và cập nhật nhật ký kiểm toán."
            self._toast("Đã lưu hiệu chỉnh", msg)

    def _on_approve_document(self, doc_id: str) -> None:
        doc, msg = self.orchestrator.approve_document(doc_id, force=False)
        if doc and doc.status != "approved":
            box = MessageBox(
                "Cảnh báo Cổng kiểm soát (Guardrail)",
                f"{msg}\n\nBạn có chắc chắn muốn phê duyệt ngoại lệ và ghi nhận vào nhật ký kiểm toán không?",
                self,
            )
            if box.exec():
                doc, msg = self.orchestrator.approve_document(doc_id, force=True)
            else:
                return

        if doc:
            self.workspace_view.load_document(doc)
            self.refresh_all()
            self._toast("Đã phê duyệt", msg)

    def _on_reject_document(self, doc_id: str) -> None:
        doc = self.orchestrator.reject_document(doc_id)
        if doc:
            self.workspace_view.load_document(doc)
            self.refresh_all()
            self._toast("Đã từ chối tài liệu", f"Hồ sơ {doc.filename} đã chuyển trạng thái Từ chối.", is_warning=True)

    def _on_reprocess_document(self, doc_id: str) -> None:
        doc = self.db.get_document(doc_id)
        if not doc:
            return

        def _done(updated: DocumentRecord) -> None:
            self.workspace_view.load_document(updated)
            self.refresh_all()
            self._toast("Đã chạy lại Agent", f"Hoàn tất phân tích lại {updated.filename}.")

        self._run_async(self.orchestrator.process_document, _done, doc.file_path, doc.id)

    def _on_propose_mcp(self, doc_id: str, kind: str) -> None:
        doc = self.db.get_document(doc_id)
        if not doc:
            return
        if kind == "excel":
            prop = self.mcp.propose_excel_export(doc)
        elif kind == "organize":
            prop = self.mcp.propose_file_organize(doc)
        elif kind == "email":
            prop = self.mcp.propose_email_draft(doc)
        else:
            prop = self.mcp.propose_json_webhook(doc)

        self.refresh_all()
        self.switchTo(self.actions_view)
        self._toast("Đã tạo đề xuất MCP", f"'{prop.title}' đang chờ phê duyệt tại Cổng kiểm soát.")

    def _on_reconcile(self, left_id: str, right_id: str) -> None:
        def _done(report: Any) -> None:
            if report:
                self.reconcile_view.show_report(report)
                self.refresh_all()
                self._toast("Hoàn tất đối chiếu", report.summary)

        self._run_async(self.orchestrator.reconcile_documents, _done, left_id, right_id)

    def _on_draft_email_from_reconcile(self, doc_id: str, body: str) -> None:
        doc = self.db.get_document(doc_id)
        if not doc:
            return
        prop = self.mcp.propose_email_draft(doc, custom_body=body)
        self.refresh_all()
        self.switchTo(self.actions_view)
        self._toast("Đã tạo đề xuất Email", f"'{prop.title}' đã đưa vào Cổng kiểm duyệt MCP.")

    def _on_ask_knowledge(self, question: str, scope_doc_id: Optional[str]) -> None:
        def _done(answer: Any) -> None:
            self.knowledge_view.show_answer(answer)
            self.refresh_all()

        self._run_async(self.orchestrator.ask_knowledge, _done, question, scope_doc_id)

    def _on_citation_clicked(self, doc_id: str, page: int, bbox: Optional[BoundingBox]) -> None:
        self._open_in_workspace(doc_id, page=page, bbox=bbox)

    def _on_memory_added(self, title: str, cat_val: str, rule_text: str) -> None:
        rule = MemoryRule(
            title=title,
            category=DocumentCategory(cat_val),
            rule_type="business_rule",
            rule_text=rule_text,
        )
        self.db.save_memory_rule(rule)
        self.db.append_audit("user", "MEMORY_RULE_ADDED", "memory_rule", rule.id, {"title": title})
        self.refresh_all()
        self._toast("Đã lưu vào Bộ nhớ dài hạn", f"Quy tắc '{title}' sẽ được áp dụng cho các lần xác minh tới.")

    def _on_memory_toggled(self, rule_id: str, active: bool) -> None:
        for rule in self.db.list_memory_rules():
            if rule.id == rule_id:
                rule.active = active
                self.db.save_memory_rule(rule)
                break

    def _on_memory_deleted(self, rule_id: str) -> None:
        self.db.delete_memory_rule(rule_id)
        self.refresh_all()

    def _on_approve_action(self, proposal_id: str) -> None:
        def _done(prop: Any) -> None:
            self.refresh_all()
            if prop.status == "executed":
                self._toast("Đã thực thi hành động MCP", prop.result_summary)
            else:
                self._toast("Thực thi thất bại", prop.result_summary, is_error=True)

        self._run_async(self.mcp.approve_and_execute, _done, proposal_id)

    def _on_reject_action(self, proposal_id: str) -> None:
        self.mcp.reject_proposal(proposal_id)
        self.refresh_all()
        self._toast("Đã từ chối đề xuất", "Hành động MCP đã bị hủy và ghi nhận vào nhật ký kiểm toán.", is_warning=True)

    def _on_run_eval(self) -> None:
        def _done(report: Any) -> None:
            self.audit_eval_view.set_eval_report(report)
            self.refresh_all()
            self._toast(
                "Hoàn tất đánh giá Agent",
                f"Golden Guardrails đạt {report.golden_checks_passed}/{report.golden_checks_total}.",
            )

        self._run_async(self.evaluator.run_evaluation, _done)

    def _on_settings_saved(self, new_settings: AppSettings) -> None:
        self.settings = new_settings
        save_settings(new_settings)
        self.orchestrator.update_settings(new_settings)
        self.evaluator.settings = new_settings
        self._apply_theme(new_settings)
        self.db.append_audit(
            "user",
            "SETTINGS_UPDATED",
            "settings",
            "app",
            {"provider": new_settings.provider, "theme": new_settings.theme_mode},
        )
        self.refresh_all()
        self._toast("Đã lưu cấu hình", f"Đang dùng: {new_settings.active_model_label()}")
