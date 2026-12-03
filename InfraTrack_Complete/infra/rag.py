import json
import math
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from infra.db import connect, query_df
from infra.ollama_client import embed_texts, ollama_settings


class RagError(RuntimeError):
    pass


def split_into_chunks(text: str, chunk_size: int = 1000, overlap: int = 150) -> list[str]:
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Chunk size must be positive and overlap must be smaller than the chunk size.")
    normalized = " ".join(text.split())
    if not normalized:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        chunks.append(normalized[start:end])
        if end == len(normalized):
            break
        start = end - overlap
    return chunks


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        raise ValueError("Embeddings must have matching, non-empty dimensions.")
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        raise ValueError("Embeddings must not be zero vectors.")
    return sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)


def _read_evidence(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".txt":
        text = path.read_text(encoding="utf-8", errors="replace")
    elif suffix == ".pdf":
        try:
            reader = PdfReader(str(path))
            if reader.is_encrypted:
                raise RagError("Encrypted PDFs cannot be indexed. Upload an unlocked PDF.")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except PdfReadError as exc:
            raise RagError(f"Could not read this PDF: {exc}") from exc
    else:
        raise RagError("AI evidence search supports PDF and plain-text files only.")

    if not text.strip():
        raise RagError("No searchable text was found in this file.")
    return text


def index_evidence_file(evidence_id: int, project_id: int, evidence_dir: Path) -> int:
    record = query_df(
        """SELECT e.id,e.file_name,e.stored_name
           FROM evidence e JOIN tasks t ON t.id=e.task_id
           WHERE e.id=? AND t.project_id=?""",
        (evidence_id, project_id),
    )
    if record.empty:
        raise RagError("Evidence was not found in the active project.")

    file_name = str(record.iloc[0]["file_name"])
    stored_name = str(record.iloc[0]["stored_name"])
    base_dir = evidence_dir.resolve()
    path = (base_dir / stored_name).resolve()
    try:
        path.relative_to(base_dir)
    except ValueError as exc:
        raise RagError("The evidence path is outside the configured evidence folder.") from exc
    if not path.is_file():
        raise RagError(f"The evidence file is missing: {file_name}")

    chunks = split_into_chunks(_read_evidence(path))
    if not chunks:
        raise RagError("No searchable text was found in this file.")
    vectors = embed_texts(chunks)
    if len(vectors) != len(chunks):
        raise RagError("Embedding count did not match the extracted evidence chunks.")

    embedding_model = ollama_settings()["embedding_model"]
    with connect() as connection:
        connection.execute("DELETE FROM evidence_chunks WHERE evidence_id=?", (evidence_id,))
        connection.executemany(
            """INSERT INTO evidence_chunks
               (evidence_id,chunk_index,chunk_text,embedding_json,embedding_model)
               VALUES(?,?,?,?,?)""",
            [
                (evidence_id, index, chunk, json.dumps(vector), embedding_model)
                for index, (chunk, vector) in enumerate(zip(chunks, vectors))
            ],
        )
    return len(chunks)


def search_evidence(project_id: int, query: str, limit: int = 5) -> list[dict[str, Any]]:
    query = query.strip()
    if not query:
        raise RagError("Enter a non-empty evidence search query.")
    if len(query) > 1000:
        raise RagError("Evidence search queries must be 1,000 characters or fewer.")
    rows = query_df(
        """SELECT ec.chunk_text,ec.embedding_json,ec.embedding_model,e.file_name,e.description,
                  t.task_name
           FROM evidence_chunks ec
           JOIN evidence e ON e.id=ec.evidence_id
           JOIN tasks t ON t.id=e.task_id
           WHERE t.project_id=?""",
        (project_id,),
    )
    if rows.empty:
        return []

    query_vector = embed_texts([query])[0]
    expected_model = ollama_settings()["embedding_model"]
    scored: list[dict[str, Any]] = []
    for row in rows.to_dict("records"):
        if row["embedding_model"] != expected_model:
            raise RagError(
                "The evidence index was built with a different embedding model. Re-index its files."
            )
        try:
            stored_vector = json.loads(row["embedding_json"])
            score = cosine_similarity(query_vector, stored_vector)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            raise RagError("An indexed evidence embedding is invalid. Re-index its file.") from exc
        scored.append(
            {
                "file_name": row["file_name"],
                "task_name": row["task_name"],
                "description": row["description"],
                "similarity": round(score, 4),
                "text": row["chunk_text"],
            }
        )
    return sorted(scored, key=lambda item: item["similarity"], reverse=True)[:limit]
