import hashlib
from datetime import UTC, datetime, timedelta

from .models import DurableMemory
from .retrieval import semantic_scores, spelling_similarity, terms
from .storage import Store, now


def remember(store: Store, owner: str, kind: str, text: str, source: str | None = None,
             *, run_id: str | None = None) -> None:
    key = hashlib.sha256(f"{owner}:{kind}:{source}:{text}".encode()).hexdigest()[:28]
    expiry = None if kind == "verified_fact" else (datetime.now(UTC) + timedelta(days=30)).isoformat()
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if run_id and not db.execute("SELECT 1 FROM runs WHERE id=? AND owner=?", (run_id, owner)).fetchone():
            return
        if source and not db.execute("SELECT 1 FROM chunks c JOIN documents d ON c.document=d.id WHERE c.id=? AND d.owner=?",
                                     (source, owner)).fetchone():
            return
        db.execute("""
            INSERT INTO memory VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET created=excluded.created, expires=excluded.expires
        """, (key, owner, kind, text, source, now(), expiry))
        db.execute("DELETE FROM memory WHERE expires IS NOT NULL AND expires <= ?", (now(),))
        db.execute("""
            DELETE FROM memory WHERE owner=? AND kind!='verified_fact' AND id NOT IN
            (SELECT id FROM memory WHERE owner=? AND kind!='verified_fact' ORDER BY created DESC LIMIT 200)
        """, (owner, owner))


def durable_fact(store: Store, owner: str, item: DurableMemory) -> None:
    chunk = store.expand(owner, item.chunk_id)
    if chunk.document_id != item.document_id or " ".join(item.text.split()) not in " ".join(chunk.content.split()):
        raise ValueError("A durable fact must be an exact excerpt of its source.")
    remember(store, owner, "verified_fact", item.text, item.chunk_id)


def recall(store: Store, owner: str, query: str, kind: str | None, limit: int, offset: int) -> dict:
    with store.connect() as db:
        rows = [dict(row) for row in db.execute("""
            SELECT m.id, m.kind, m.text, m.source AS chunk_id, m.created, m.expires,
                   d.id AS document_id, d.name AS document_name
            FROM memory m LEFT JOIN chunks c ON c.id=m.source LEFT JOIN documents d ON d.id=c.document
            WHERE m.owner=? AND (m.expires IS NULL OR m.expires>?) AND (? IS NULL OR m.kind=?)
            ORDER BY m.created DESC LIMIT ? OFFSET ?
        """, (owner, now(), kind, kind, 500 if query else limit, 0 if query else offset))]
    engine = "Recent records"
    if query:
        scores = semantic_scores(query, [item["text"] for item in rows], store) if rows else None
        engine = "Local embeddings" if scores is not None else "Character trigrams"
        if scores is None:
            scores = [spelling_similarity(terms(query), terms(item["text"])) for item in rows]
        rows = [{**row, "score": round(score, 4)} for row, score in zip(rows, scores) if score > 0]
        rows.sort(key=lambda row: -row["score"])
        rows = rows[offset:offset + limit]
    return {"records": rows, "backend": engine}
