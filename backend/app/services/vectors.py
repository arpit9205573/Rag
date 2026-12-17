import os
import uuid

import httpx
from langchain_cohere import CohereEmbeddings

COLLECTION = "rag_chunks_v1"
EMBEDDING_MODEL = "embed-english-v3.0"
_embedder = None


def _services():
    global _embedder
    if not os.getenv("COHERE_API_KEY"):
        raise RuntimeError("Missing required environment variable: COHERE_API_KEY")
    url, key = os.getenv("QDRANT_URL"), os.getenv("QDRANT_API_KEY")
    if not url or not key:
        raise RuntimeError("QDRANT_URL and QDRANT_API_KEY must be configured")
    if _embedder is None:
        _embedder = CohereEmbeddings(model=EMBEDDING_MODEL)
    return url.rstrip("/"), key, _embedder


def _request(url, key, method, path, *, body=None, params=None, missing_ok=False):
    with httpx.Client(
        base_url=url,
        headers={"api-key": key},
        timeout=60,
    ) as client:
        response = client.request(method, path, json=body, params=params)
    if missing_ok and response.status_code == 404:
        return None
    response.raise_for_status()
    return response.json() if response.content else {}


def _ensure_collection(url, key, dimension: int):
    existing = _request(
        url, key, "GET", f"/collections/{COLLECTION}", missing_ok=True
    )
    if existing is not None:
        return
    _request(url, key, "PUT", f"/collections/{COLLECTION}", body={
        "vectors": {"size": dimension, "distance": "Cosine"}
    })
    for field in ("user_id", "document_id"):
        _request(url, key, "PUT", f"/collections/{COLLECTION}/index", body={
            "field_name": field,
            "field_schema": "keyword",
        })


def index_document(user_id: str, document_id: str, filename: str, records):
    url, key, embedder = _services()
    texts = [text for _, text in records]
    vectors = embedder.embed_documents(texts)
    _ensure_collection(url, key, len(vectors[0]))
    points = []
    for (location, text), vector in zip(records, vectors):
        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{document_id}/{location}/{text}"))
        points.append({
            "id": point_id,
            "vector": vector,
            "payload": {
                "user_id": user_id,
                "document_id": document_id,
                "filename": filename,
                "location": location,
                "text": text,
            },
        })
    for start in range(0, len(points), 64):
        _request(
            url, key, "PUT", f"/collections/{COLLECTION}/points",
            params={"wait": "true"},
            body={"points": points[start:start + 64]},
        )


def delete_document_vectors(user_id: str, document_id: str):
    url, key, _ = _services()
    if _request(
        url, key, "GET", f"/collections/{COLLECTION}", missing_ok=True
    ) is None:
        return
    _request(
        url, key, "POST", f"/collections/{COLLECTION}/points/delete",
        params={"wait": "true"},
        body={"filter": {"must": [
            {"key": "user_id", "match": {"value": user_id}},
            {"key": "document_id", "match": {"value": document_id}},
        ]}},
    )


def search(user_id: str, question: str, document_ids: list[str], limit: int = 8):
    url, key, embedder = _services()
    if _request(
        url, key, "GET", f"/collections/{COLLECTION}", missing_ok=True
    ) is None:
        return []
    conditions = [{"key": "user_id", "match": {"value": user_id}}]
    if document_ids:
        conditions.append({"key": "document_id", "match": {"any": document_ids}})
    response = _request(
        url, key, "POST", f"/collections/{COLLECTION}/points/query", body={
            "query": embedder.embed_query(question),
            "filter": {"must": conditions},
            "limit": limit,
            "with_payload": True,
        }
    )
    hits = response.get("result", {}).get("points", [])
    return [{
        "document_id": hit["payload"]["document_id"],
        "filename": hit["payload"]["filename"],
        "location": hit["payload"]["location"],
        "text": hit["payload"]["text"],
        "score": float(hit["score"]),
    } for hit in hits]
