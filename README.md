# VeriDoc — Intelligent Document Processing & Verification Agent

Ứng dụng **Windows Desktop Native** (PySide6 + Windows 11 Fluent / Mica) hỗ trợ **Đọc → Hiểu → Trích xuất → Đối chiếu → Xác minh → Xử lý tài liệu có kiểm soát**, tích hợp Agentic Hybrid RAG, Bộ nhớ nghiệp vụ dài hạn, Cổng phê duyệt hành động MCP (Human-in-the-Loop) và hệ thống Đánh giá Agent (Evals).

## Khởi chạy trên Windows

Chạy trực tiếp bằng file `run_veridoc.bat` hoặc qua PowerShell:

```powershell
cd D:\DuAnCaNhan\VeriDoc
.\.venv\Scripts\python.exe -m app.main
```

## Chạy kiểm thử tự động

```powershell
cd D:\DuAnCaNhan\VeriDoc
.\.venv\Scripts\pytest.exe -v
```

## Cấu trúc chính

- `app/document/` — Đọc PDF/DOCX/XLSX/ảnh, neo tọa độ nguồn (`bounding box`) và bộ sinh tài liệu mẫu 3 ngành.
- `app/agents/` — Nền tảng Agent (Provider-agnostic LLM Gateway, Router & Extractor, 2-Layer Verifier Deterministic + Reflexion, Cross-Document & Policy Reconciler, Hybrid BM25+Dense Agentic RAG + Long-Term Memory).
- `app/mcp_bridge/` — Chuẩn công cụ Model Context Protocol (MCP) đi qua Cổng phê duyệt duyệt tay + standalone `FastMCP` server (`app/mcp_bridge/server.py`).
- `app/evals/` — Bộ đo lường chất lượng trích xuất & Golden Guardrail Evals.
- `app/ui/` — Giao diện Windows 11 Fluent nhẹ nhàng, mượt mà (Light/Dark mode).
