import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class OllamaError(RuntimeError):
    pass


def ollama_settings() -> dict[str, str]:
    return {
        "base_url": os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/"),
        "chat_model": os.environ.get("OLLAMA_MODEL", "llama3.1:8b"),
        "embedding_model": os.environ.get("OLLAMA_EMBED_MODEL", "nomic-embed-text"),
    }


def _post_json(path: str, payload: dict[str, Any], timeout: int = 120) -> dict[str, Any]:
    url = f"{ollama_settings()['base_url']}{path}"
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").strip()
        raise OllamaError(f"Ollama returned HTTP {exc.code}: {detail or exc.reason}") from exc
    except (URLError, TimeoutError) as exc:
        raise OllamaError(
            f"Cannot reach Ollama at {url}. Start Ollama and verify OLLAMA_BASE_URL."
        ) from exc
    except json.JSONDecodeError as exc:
        raise OllamaError(f"Ollama returned invalid JSON from {url}.") from exc

    if not isinstance(data, dict):
        raise OllamaError(f"Ollama returned an unexpected response from {url}.")
    if data.get("error"):
        raise OllamaError(str(data["error"]))
    return data


def chat(model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
    return _post_json(
        "/api/chat",
        {"model": model, "messages": messages, "tools": tools, "stream": False},
    )


def embed_texts(texts: list[str], model: str | None = None) -> list[list[float]]:
    if not texts:
        return []
    selected_model = model or ollama_settings()["embedding_model"]
    response = _post_json("/api/embed", {"model": selected_model, "input": texts})
    embeddings = response.get("embeddings")
    if not isinstance(embeddings, list) or len(embeddings) != len(texts):
        raise OllamaError("Ollama returned an unexpected number of evidence embeddings.")

    vectors: list[list[float]] = []
    for vector in embeddings:
        if not isinstance(vector, list) or not vector:
            raise OllamaError("Ollama returned an invalid evidence embedding.")
        try:
            values = [float(value) for value in vector]
        except (TypeError, ValueError) as exc:
            raise OllamaError("Ollama returned a non-numeric evidence embedding.") from exc
        vectors.append(values)
    return vectors
