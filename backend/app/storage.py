import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .config import MAX_CORPUS_CHARS, MAX_CORPUS_CHUNKS
from .limits import CorpusLimitError
from .models import Chunk

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversions (
  key TEXT PRIMARY KEY, markdown TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, key TEXT NOT NULL REFERENCES conversions(key),
  name TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, tokens INTEGER NOT NULL,
  created TEXT NOT NULL, chunk_size INTEGER NOT NULL, overlap INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS documents_owner ON documents(owner, created);
CREATE TABLE IF NOT EXISTS chunks (
  id TEXT PRIMARY KEY, document TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL, data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_document ON chunks(document, ordinal);
CREATE TABLE IF NOT EXISTS history (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, created TEXT NOT NULL, data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS history_owner ON history(owner, created);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, data TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
  source TEXT REFERENCES chunks(id) ON DELETE CASCADE, created TEXT NOT NULL, expires TEXT,
  UNIQUE(owner, kind, text, source)
);
CREATE INDEX IF NOT EXISTS memory_owner ON memory(owner, created);
CREATE TABLE IF NOT EXISTS embeddings (
  key TEXT PRIMARY KEY, data TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(UTC).isoformat()


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def document(self, owner: str, document: str) -> dict:
        with self.connect() as db:
            row = db.execute("""
                SELECT d.*, (SELECT count(*) FROM chunks WHERE document=d.id) AS chunk_count
                FROM documents d WHERE owner=? AND id=?
            """, (owner, document)).fetchone()
        if row is None:
            raise KeyError("Document not found.")
        return metadata(row)

    def documents(self, owner: str, limit: int = 50, offset: int = 0) -> list[dict]:
        with self.connect() as db:
            return [metadata(row) for row in db.execute("""
                SELECT d.*, (SELECT count(*) FROM chunks WHERE document=d.id) AS chunk_count
                FROM documents d WHERE owner=? ORDER BY created DESC, id LIMIT ? OFFSET ?
            """, (owner, limit, offset))]

    def corpus(self, owner: str, ids: list[str]) -> tuple[list[dict], list[Chunk]]:
        documents, chunks = [], []
        with self.connect() as db:
            db.execute("BEGIN")
            corpus_chars = 0
            for document in dict.fromkeys(ids):
                row = db.execute("""
                    SELECT d.*, c.markdown, (SELECT count(*) FROM chunks WHERE document=d.id) AS chunk_count
                    FROM documents d JOIN conversions c ON c.key=d.key
                    WHERE owner=? AND id=?
                """, (owner, document)).fetchone()
                if row is None:
                    raise KeyError("Document not found.")
                corpus_chars += len(row["markdown"])
                if corpus_chars > MAX_CORPUS_CHARS or len(chunks) + row["chunk_count"] > MAX_CORPUS_CHUNKS:
                    raise CorpusLimitError("Selected corpus exceeds the text or section limit. Select fewer documents.")
                documents.append({**metadata(row), "markdown": row["markdown"]})
                chunks.extend(Chunk.model_validate_json(r[0]) for r in db.execute(
                    "SELECT data FROM chunks WHERE document=? ORDER BY ordinal", (document,)
                ))
        return documents, chunks

    def expand(self, owner: str, chunk_id: str) -> Chunk:
        with self.connect() as db:
            row = db.execute("""
                SELECT c.data FROM chunks c JOIN documents d ON c.document=d.id
                WHERE c.id=? AND d.owner=?
            """, (chunk_id, owner)).fetchone()
        if row is None:
            raise KeyError("Section not found.")
        return Chunk.model_validate_json(row[0])

    def delete_document(self, owner: str, document: str) -> None:
        with self.connect() as db:
            if not db.execute("DELETE FROM documents WHERE owner=? AND id=?", (owner, document)).rowcount:
                raise KeyError("Document not found.")
            db.execute("DELETE FROM conversions WHERE key NOT IN (SELECT key FROM documents)")
            db.execute("DELETE FROM embeddings")
            db.execute("DELETE FROM history WHERE owner=?", (owner,))
            db.execute("DELETE FROM memory WHERE owner=? AND kind!='verified_fact'", (owner,))
            db.execute("DELETE FROM runs WHERE owner=?", (owner,))

    def history(self, owner, limit=30, offset=0):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT data FROM history WHERE owner=? ORDER BY created DESC LIMIT ? OFFSET ?",
                (owner, limit, offset)
            )]


def metadata(row) -> dict:
    fields = ["id", "name", "sha256", "size", "tokens", "created", "chunk_size", "overlap"]
    if "chunk_count" in row.keys():
        fields.append("chunk_count")
    return {field: row[field] for field in fields}
