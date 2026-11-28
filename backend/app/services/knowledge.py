"""Knowledge base: ingestion, chunking, embeddings, versioning and hybrid retrieval."""
from __future__ import annotations

import datetime as dt
import io
import re

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import KnowledgeChunk, KnowledgeDocument
from app.services.common import ServiceError, audit, utcnow
from app.services.embeddings import embed, embed_many

CHUNK_CHARS = 700


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith((".md", ".txt", ".markdown")):
        return data.decode("utf-8", errors="replace")
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join((p.extract_text() or "") for p in reader.pages)
    if name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        out = []
        for p in d.paragraphs:
            style = (p.style.name or "").lower() if p.style is not None else ""
            if style.startswith("heading"):
                out.append("## " + p.text)
            else:
                out.append(p.text)
        return "\n".join(out)
    raise ServiceError("unsupported_file", "Supported formats: .md, .txt, .pdf, .docx")


def parse_frontmatter(raw: str) -> tuple[dict, str]:
    meta: dict = {}
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            for line in raw[3:end].strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
            raw = raw[end + 4:].lstrip()
    return meta, raw


def chunk_document(content: str) -> list[tuple[str | None, str]]:
    """Split on markdown headings, then pack paragraphs into ~CHUNK_CHARS chunks with heading context."""
    sections: list[tuple[str | None, list[str]]] = []
    title = None
    current_heading: str | None = None
    buf: list[str] = []
    for line in content.splitlines():
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            if buf:
                sections.append((current_heading, buf))
                buf = []
            if m.group(1) == "#" and title is None:
                title = m.group(2).strip()
                current_heading = title
            else:
                current_heading = f"{title} > {m.group(2).strip()}" if title else m.group(2).strip()
            continue
        buf.append(line)
    if buf:
        sections.append((current_heading, buf))

    chunks: list[tuple[str | None, str]] = []
    for heading, lines in sections:
        paras = [p.strip() for p in "\n".join(lines).split("\n\n") if p.strip()]
        cur = ""
        for p in paras:
            if len(cur) + len(p) > CHUNK_CHARS and cur:
                chunks.append((heading, cur.strip()))
                cur = cur[-120:] + "\n" if len(cur) > 120 else ""  # small overlap
            cur += p + "\n\n"
        if cur.strip():
            chunks.append((heading, cur.strip()))
    return chunks or [(title, content.strip()[:CHUNK_CHARS])]


def index_document(db: Session, doc: KnowledgeDocument) -> int:
    db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == doc.id).delete()
    chunks = chunk_document(doc.content)
    vectors = embed_many([f"{doc.title}\n{h or ''}\n{c}" for h, c in chunks])
    for i, ((heading, content), vec) in enumerate(zip(chunks, vectors)):
        db.add(KnowledgeChunk(document_id=doc.id, chunk_index=i, heading=(heading or "")[:200], content=content, embedding=vec))
    return len(chunks)


def create_document(db: Session, *, doc_key: str, title: str, category: str, content: str, language: str = "en",
                    priority: int = 50, source: str = "manual", status: str = "draft", effective_from: dt.date | None = None,
                    user_id: int | None = None, version: int | None = None) -> KnowledgeDocument:
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-]{1,79}", doc_key):
        raise ServiceError("invalid_doc_key", "doc_key must be lowercase letters, digits and dashes")
    if version is None:
        version = (db.scalar(select(func.max(KnowledgeDocument.version)).where(KnowledgeDocument.doc_key == doc_key)) or 0) + 1
    doc = KnowledgeDocument(doc_key=doc_key, title=title, category=category, content=content, language=language,
                            priority=priority, source=source, status="draft", effective_from=effective_from,
                            version=version, created_by=user_id)
    db.add(doc)
    db.flush()
    index_document(db, doc)
    if status == "approved":
        approve_document(db, doc, user_id)
    elif status == "inactive":
        doc.status = "inactive"
    audit(db, "kb.document_created", actor_user_id=user_id, actor_type="admin", entity_type="knowledge_document",
          entity_id=doc.id, details={"doc_key": doc_key, "version": version})
    return doc


def approve_document(db: Session, doc: KnowledgeDocument, user_id: int | None) -> None:
    # Approving a version supersedes older approved versions of the same document.
    for older in db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.doc_key == doc.doc_key,
                                                             KnowledgeDocument.id != doc.id,
                                                             KnowledgeDocument.status == "approved")):
        older.status = "inactive"
    doc.status = "approved"
    doc.approved_by = user_id
    doc.approved_at = utcnow()


def _or_query(q: str) -> str:
    words = [w for w in re.findall(r"\w+", q.lower()) if len(w) > 1][:12]
    return " | ".join(words) if words else ""


def search(db: Session, query: str, *, category: str | None = None, language: str | None = None, limit: int = 5) -> list[dict]:
    """Hybrid retrieval over APPROVED documents only (latest approved version per doc_key)."""
    qvec = embed(query)
    tsq = _or_query(query)
    sql = text("""
        WITH latest AS (
            SELECT DISTINCT ON (doc_key) id FROM knowledge_documents
            WHERE status = 'approved' AND (effective_from IS NULL OR effective_from <= CURRENT_DATE)
            ORDER BY doc_key, version DESC
        ), scored AS (
            SELECT c.id, c.heading, c.content, d.id AS doc_id, d.doc_key, d.title, d.category, d.language, d.version,
                   d.priority, d.effective_from,
                   1 - (c.embedding <=> CAST(:qvec AS vector)) AS vsim,
                   CASE WHEN :tsq = '' THEN 0 ELSE ts_rank(c.tsv, to_tsquery('simple', :tsq)) END AS trank
            FROM knowledge_chunks c JOIN knowledge_documents d ON d.id = c.document_id
            WHERE d.id IN (SELECT id FROM latest)
              AND (CAST(:cat AS text) IS NULL OR d.category = :cat)
        )
        SELECT *, (0.6 * vsim + 0.4 * LEAST(trank * 5, 1) + priority / 1000.0
                   + CASE WHEN CAST(:lang AS text) IS NOT NULL AND language = :lang THEN 0.05 ELSE 0 END) AS score
        FROM scored ORDER BY score DESC LIMIT :lim
    """)
    rows = db.execute(sql, {"qvec": str(qvec), "tsq": tsq, "cat": category, "lang": language, "lim": limit}).mappings().all()
    return [{
        "source_id": f"KB-{r['doc_key']}-v{r['version']}#{r['id']}",
        "document_title": r["title"], "section": r["heading"], "category": r["category"], "language": r["language"],
        "version": r["version"], "priority": r["priority"],
        "official_policy": r["priority"] >= 100,
        "effective_from": r["effective_from"].isoformat() if r["effective_from"] else None,
        "content": r["content"], "score": round(float(r["score"]), 3),
    } for r in rows]
