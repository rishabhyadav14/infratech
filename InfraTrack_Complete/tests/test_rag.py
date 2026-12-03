import json
import sqlite3

import pandas as pd
import pytest

import infra.rag as rag
from infra.rag import cosine_similarity, index_evidence_file, search_evidence, split_into_chunks


def test_chunking_keeps_overlap_without_dropping_text():
    chunks = split_into_chunks("abcdefghij", chunk_size=4, overlap=1)

    assert chunks == ["abcd", "defg", "ghij"]


def test_chunking_rejects_invalid_overlap():
    with pytest.raises(ValueError, match="overlap"):
        split_into_chunks("text", chunk_size=4, overlap=4)


def test_cosine_similarity_rejects_mismatched_embedding_dimensions():
    with pytest.raises(ValueError, match="matching"):
        cosine_similarity([1.0, 0.0], [1.0])


def test_evidence_search_returns_project_scoped_matching_chunks(monkeypatch):
    monkeypatch.setattr(rag, "embed_texts", lambda texts: [[1.0, 0.0]])
    monkeypatch.setattr(
        rag,
        "ollama_settings",
        lambda: {"embedding_model": "nomic-embed-text"},
    )
    monkeypatch.setattr(
        rag,
        "query_df",
        lambda sql, params=(): pd.DataFrame(
            [
                {
                    "chunk_text": "The inspection found a drainage issue.",
                    "embedding_json": json.dumps([1.0, 0.0]),
                    "embedding_model": "nomic-embed-text",
                    "file_name": "inspection.txt",
                    "description": "Inspection notes",
                    "task_name": "Drain installation",
                }
            ]
        ),
    )

    results = search_evidence(4, "What did the inspection find?")

    assert len(results) == 1
    assert results[0]["file_name"] == "inspection.txt"
    assert results[0]["similarity"] == 1.0


def test_indexing_persists_chunks_and_embeddings(tmp_path, monkeypatch):
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    (evidence_dir / "field.txt").write_text("Drainage inspection completed.", encoding="utf-8")
    database = tmp_path / "test.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE evidence(id INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO evidence VALUES(9)")
        connection.execute(
            """CREATE TABLE evidence_chunks(
               id INTEGER PRIMARY KEY,evidence_id INTEGER REFERENCES evidence(id),chunk_index INTEGER,
               chunk_text TEXT,embedding_json TEXT,embedding_model TEXT,
               UNIQUE(evidence_id,chunk_index))"""
        )
    monkeypatch.setattr(
        rag,
        "query_df",
        lambda sql, params=(): pd.DataFrame(
            [{"id": 9, "file_name": "field.txt", "stored_name": "field.txt"}]
        ),
    )
    monkeypatch.setattr(rag, "embed_texts", lambda texts: [[0.5, 0.5] for _ in texts])
    def connect_test_database():
        connection = sqlite3.connect(database)
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    monkeypatch.setattr(rag, "connect", connect_test_database)
    monkeypatch.setattr(
        rag,
        "ollama_settings",
        lambda: {"embedding_model": "nomic-embed-text"},
    )

    chunk_count = index_evidence_file(9, 3, evidence_dir)

    assert chunk_count == 1
    with sqlite3.connect(database) as connection:
        chunk = connection.execute(
            "SELECT chunk_text,embedding_json,embedding_model FROM evidence_chunks"
        ).fetchone()
    assert chunk == ("Drainage inspection completed.", "[0.5, 0.5]", "nomic-embed-text")
