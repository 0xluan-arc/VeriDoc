"""Standalone Model Context Protocol (MCP) stdio server exposing VeriDoc read & proposal tools."""
from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from app.agents.orchestrator import VeriDocOrchestrator
from app.config import load_settings
from app.mcp_bridge.tools import ControlledMCPBridge
from app.storage.database import VeriDocDatabase

mcp = FastMCP("VeriDoc-MCP")


def _services() -> tuple[VeriDocDatabase, VeriDocOrchestrator, ControlledMCPBridge]:
    db = VeriDocDatabase()
    settings = load_settings()
    return db, VeriDocOrchestrator(db, settings), ControlledMCPBridge(db)


@mcp.tool()
def list_verified_documents() -> str:
    """List documents stored in VeriDoc with category, confidence, and verification status."""
    db, _, _ = _services()
    docs = [
        {
            "id": d.id,
            "filename": d.filename,
            "category": d.category.value,
            "status": d.status,
            "confidence": d.overall_confidence,
            "unresolved_errors": len(d.unresolved_errors()),
        }
        for d in db.list_documents()
    ]
    return json.dumps(docs, ensure_ascii=False, indent=2)


@mcp.tool()
def query_veridoc_knowledge(question: str) -> str:
    """Run hybrid Agentic RAG query across all indexed documents in VeriDoc."""
    _, orch, _ = _services()
    ans = orch.ask_knowledge(question)
    return ans.model_dump_json(indent=2)


@mcp.tool()
def propose_excel_export(doc_id: str) -> str:
    """Propose an Excel export action into VeriDoc's Human-in-the-Loop Approval Gate."""
    db, _, bridge = _services()
    doc = db.get_document(doc_id)
    if not doc:
        return json.dumps({"error": "Document not found"})
    prop = bridge.propose_excel_export(doc)
    return prop.model_dump_json(indent=2)


if __name__ == "__main__":
    mcp.run()
