from __future__ import annotations

import hashlib
import re
import time
from typing import Optional

import numpy as np
from rank_bm25 import BM25Okapi

from app.agents.llm_gateway import LLMGateway
from app.agents.schemas.models import (
    DocumentRecord,
    MemoryRule,
    RAGAnswer,
    RAGCitation,
)
from app.document.parser import DocumentParser
from app.storage.database import VeriDocDatabase

EMBED_DIM = 256


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[0-9a-zA-ZÀ-ỹ_]+", text.lower())


def compute_local_embedding(text: str, dim: int = EMBED_DIM) -> list[float]:
    """Fast, deterministic hybrid word + character trigram hashed embedding (works 100% offline)."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = _tokenize(text)
    if not tokens:
        return vec.tolist()

    for tok in tokens:
        h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).hexdigest(), 16)
        vec[h % dim] += 1.5
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                gram = tok[i : i + 3]
                hg = int(hashlib.blake2b(gram.encode("utf-8"), digest_size=4).hexdigest(), 16)
                vec[hg % dim] += 0.35

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return [round(float(x), 5) for x in vec]


def _chunk_text(text: str, max_chars: int = 520, overlap: int = 90) -> list[str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    chunks: list[str] = []
    current = ""
    for line in lines:
        if len(current) + len(line) + 1 <= max_chars:
            current = f"{current}\n{line}".strip()
        else:
            if current:
                chunks.append(current)
            tail = current[-overlap:] if len(current) > overlap else ""
            current = f"{tail}\n{line}".strip()
    if current:
        chunks.append(current)
    return chunks


class AgenticRAGEngine:
    """Local-first Hybrid RAG (BM25 + Dense Cosine RRF) with ReAct query decomposition & Long-Term Memory."""

    def __init__(self, db: VeriDocDatabase, llm: LLMGateway) -> None:
        self.db = db
        self.llm = llm

    def index_document(self, doc: DocumentRecord) -> int:
        chunks_payload: list[dict] = []
        pages = doc.page_texts if doc.page_texts else [doc.raw_text]
        chunk_idx = 0
        for page_num, page_text in enumerate(pages, start=1):
            for snippet in _chunk_text(page_text):
                chunk_idx += 1
                chunks_payload.append(
                    {
                        "chunk_id": f"{doc.id}_p{page_num}_c{chunk_idx}",
                        "filename": doc.filename,
                        "page": page_num,
                        "content": snippet,
                        "embedding": compute_local_embedding(snippet),
                    }
                )
        self.db.replace_doc_chunks(doc.id, chunks_payload)
        return len(chunks_payload)

    def _decompose_query(self, query: str) -> list[str]:
        parts = [p.strip() for p in re.split(r"\bvà\b|\bso sánh\b|[;?]", query, flags=re.IGNORECASE) if len(p.strip()) >= 4]
        sub_queries = [query.strip()]
        for p in parts:
            if p not in sub_queries and len(sub_queries) < 3:
                sub_queries.append(p)
        return sub_queries

    def query(
        self,
        question: str,
        scope_doc_id: Optional[str] = None,
        top_k: int = 5,
    ) -> RAGAnswer:
        t0 = time.perf_counter()
        all_chunks = self.db.list_all_chunks()
        if scope_doc_id:
            all_chunks = [c for c in all_chunks if c["doc_id"] == scope_doc_id]

        if not all_chunks:
            return RAGAnswer(
                query=question,
                answer="Chưa có tài liệu nào được lập chỉ mục trong Kho tri thức. Hãy nạp tài liệu trước.",
                citations=[],
                confidence=0.0,
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )

        sub_queries = self._decompose_query(question)

        # Hybrid RRF (BM25 + Dense Cosine)
        corpus_tokens = [_tokenize(c["content"]) for c in all_chunks]
        bm25 = BM25Okapi(corpus_tokens)
        matrix = np.array([c["embedding"] for c in all_chunks], dtype=np.float32)

        rrf_scores = np.zeros(len(all_chunks), dtype=np.float32)
        for sq in sub_queries:
            q_toks = _tokenize(sq)
            bm25_scores = bm25.get_scores(q_toks)
            bm25_ranks = np.argsort(-bm25_scores)

            q_vec = np.array(compute_local_embedding(sq), dtype=np.float32)
            dense_scores = matrix @ q_vec
            dense_ranks = np.argsort(-dense_scores)

            k_rrf = 40.0
            for rank, idx in enumerate(bm25_ranks[:20]):
                if bm25_scores[idx] > 0:
                    rrf_scores[idx] += 1.0 / (k_rrf + rank + 1)
            for rank, idx in enumerate(dense_ranks[:20]):
                if dense_scores[idx] > 0.05:
                    rrf_scores[idx] += 1.0 / (k_rrf + rank + 1)

        top_indices = np.argsort(-rrf_scores)[:top_k]
        selected = [
            (all_chunks[i], float(rrf_scores[i]))
            for i in top_indices
            if rrf_scores[i] > 0
        ]
        if not selected:
            selected = [(all_chunks[i], 0.01) for i in top_indices[:3]]

        # Retrieve relevant long-term memory rules
        memory_rules = self.db.list_memory_rules(active_only=True)
        q_tokens_set = set(_tokenize(question))
        applied_memories: list[MemoryRule] = []
        for rule in memory_rules:
            r_tokens = set(_tokenize(f"{rule.title} {rule.rule_text}"))
            if q_tokens_set & r_tokens:
                applied_memories.append(rule)
                self.db.increment_memory_hit(rule.id)

        # Build grounded citations with PDF bbox lookup
        docs_by_id = {d.id: d for d in self.db.list_documents()}
        citations: list[RAGCitation] = []
        for ch, score in selected:
            doc = docs_by_id.get(ch["doc_id"])
            quote = ch["content"].replace("\n", " ").strip()[:220]
            bbox = None
            if doc:
                first_line = ch["content"].splitlines()[0].strip()
                bbox = DocumentParser.locate_quote_bbox(doc.file_path, first_line, preferred_page=ch["page"])
            citations.append(
                RAGCitation(
                    doc_id=ch["doc_id"],
                    filename=ch["filename"],
                    page=ch["page"],
                    quote=quote,
                    score=round(min(0.99, score * 14.0), 2),
                    bbox=bbox,
                )
            )

        answer_text = self._synthesize_answer(question, citations, applied_memories)
        confidence = round(min(0.97, max((c.score for c in citations), default=0.5)), 2)

        return RAGAnswer(
            query=question,
            sub_queries=sub_queries,
            answer=answer_text,
            citations=citations,
            memory_applied=[m.title for m in applied_memories],
            confidence=confidence,
            duration_ms=int((time.perf_counter() - t0) * 1000),
        )

    def _synthesize_answer(
        self,
        question: str,
        citations: list[RAGCitation],
        applied_memories: list[MemoryRule],
    ) -> str:
        if self.llm.settings.has_live_llm():
            context_blocks = "\n\n".join(
                f"[{i}] Tệp: {c.filename} (Trang {c.page})\nNội dung: {c.quote}"
                for i, c in enumerate(citations, start=1)
            )
            mem_block = (
                "\n".join(f"- {m.title}: {m.rule_text}" for m in applied_memories)
                if applied_memories
                else "(Không có quy tắc bổ sung)"
            )
            sys_prompt = (
                "Bạn là trợ lý tra cứu tri thức tài liệu VeriDoc. Chỉ trả lời dựa trên bằng chứng cung cấp, "
                "ghi rõ mã trích dẫn [1], [2]... ngay sau mỗi nhận định quan trọng. Trả lời súc tích, rõ ràng bằng tiếng Việt."
            )
            user_prompt = (
                f"Câu hỏi: {question}\n\n"
                f"Quy tắc bộ nhớ nghiệp vụ liên quan:\n{mem_block}\n\n"
                f"Bằng chứng truy xuất:\n{context_blocks}"
            )
            resp = self.llm.complete(sys_prompt, user_prompt, expect_json=False, temperature=0.15)
            if not resp.is_fallback and resp.text.strip():
                return resp.text.strip()

        # Deterministic grounded synthesis when running offline / without API key
        lines = [f"Tổng hợp trực tiếp từ {len(citations)} đoạn bằng chứng liên quan nhất:"]
        for idx, c in enumerate(citations[:4], start=1):
            lines.append(f"• [{idx}] {c.filename} (Trang {c.page}): \"{c.quote}\"")
        if applied_memories:
            lines.append("\nQuy tắc bộ nhớ nghiệp vụ được áp dụng:")
            for m in applied_memories[:3]:
                lines.append(f"• {m.title}: {m.rule_text}")
        return "\n".join(lines)
