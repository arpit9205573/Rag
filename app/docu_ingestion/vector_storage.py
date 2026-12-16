"""Embed chunks with Cohere and store them in Qdrant Cloud.

Install:  pip install langchain-cohere qdrant-client python-dotenv
.env:     COHERE_API_KEY, QDRANT_URL, QDRANT_API_KEY
"""
import json
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langchain_cohere import CohereEmbeddings
from qdrant_client import QdrantClient, models

COLLECTION = "documents_embed_v5"  # use a new collection if you change the model
MODEL = "embed-v5.0-pro"


def connect():
    load_dotenv()
    for name in ("COHERE_API_KEY", "QDRANT_URL", "QDRANT_API_KEY"):
        if not os.getenv(name):
            raise RuntimeError(f"{name} is not set")
    client = QdrantClient(url=os.environ["QDRANT_URL"], api_key=os.environ["QDRANT_API_KEY"], timeout=60)
    return client, CohereEmbeddings(model=MODEL)


def source_filter(source):
    return models.Filter(must=[models.FieldCondition(key="source", match=models.MatchValue(value=source))])


def index_chunks(chunks_file="output/chunks.json"):
    """Embed the child chunks. Running again replaces the same files' points."""
    data = json.loads(Path(chunks_file).read_text(encoding="utf-8"))
    children = data["children"]
    if not children:
        raise ValueError("No chunks to index")
    parents = {p["id"]: p["text"] for p in data["parents"]}
    client, embedder = connect()

    vectors = embedder.embed_documents([c["text"] for c in children])
    if not client.collection_exists(COLLECTION):
        client.create_collection(
            COLLECTION,
            vectors_config=models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE),
        )
    client.create_payload_index(COLLECTION, "source", models.PayloadSchemaType.KEYWORD)

    points = [
        models.PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{c['source']}/{c['id']}")),
            vector=vector,
            payload={**c, "parent_text": parents[c["parent_id"]]},
        )
        for c, vector in zip(children, vectors)
    ]
    # Remove old chunks of these files, so no stale ones stay behind
    for source in {c["source"] for c in children}:
        client.delete(COLLECTION, points_selector=models.FilterSelector(filter=source_filter(source)))
    client.upload_points(COLLECTION, points, batch_size=64, wait=True)
    return {"collection": COLLECTION, "indexed": len(points)}


def search(question, top_k=5, source=None):
    """Search the small chunks and return their larger parent sections."""
    client, embedder = connect()
    hits = client.query_points(
        COLLECTION,
        query=embedder.embed_query(question),
        query_filter=source_filter(source) if source else None,
        limit=top_k * 4,  # several children can share a parent
        with_payload=True,
    ).points
    results = {}
    for hit in hits:
        p = hit.payload
        results.setdefault((p["source"], p["parent_id"]), {
            "score": round(hit.score, 3), "source": p["source"],
            "heading": p["heading"], "text": p["parent_text"],
        })
    return list(results.values())[:top_k]