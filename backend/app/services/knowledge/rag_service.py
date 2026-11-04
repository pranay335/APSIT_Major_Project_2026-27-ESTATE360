"""RAG and Qdrant Vector Search Service for Estate360.
Handles fastembed embedding generation, Qdrant collection lifecycle,
inventory indexing, project synchronization, and semantic knowledge retrieval.
"""
import logging
import uuid
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels
from fastembed import TextEmbedding

from app.core.config import settings

logger = logging.getLogger(__name__)

COLLECTION_NAME = "estate360_knowledge"
EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"
VECTOR_DIMENSION = 384

_qdrant_client: QdrantClient | None = None
_embedding_model: TextEmbedding | None = None


def get_embedding_model() -> TextEmbedding:
    """Returns the cached Fastembed TextEmbedding instance."""
    global _embedding_model
    if _embedding_model is None:
        _embedding_model = TextEmbedding(model_name=EMBEDDING_MODEL_NAME)
    return _embedding_model


def get_qdrant_client() -> QdrantClient:
    """Returns the QdrantClient configured with URL and API Key."""
    global _qdrant_client
    if _qdrant_client is None:
        url = settings.estate360_qdrant_url or "http://localhost:6333"
        api_key = settings.estate360_qdrant_api_key or None
        _qdrant_client = QdrantClient(url=url, api_key=api_key, timeout=10)
    return _qdrant_client


def ensure_collection() -> None:
    """Ensures that the knowledge collection exists in Qdrant with cosine distance."""
    client = get_qdrant_client()
    try:
        collections = client.get_collections().collections
        exists = any(c.name == COLLECTION_NAME for c in collections)
        if not exists:
            client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=qmodels.VectorParams(
                    size=VECTOR_DIMENSION,
                    distance=qmodels.Distance.COSINE,
                ),
            )
            logger.info("Created Qdrant collection %r (dim=%d)", COLLECTION_NAME, VECTOR_DIMENSION)
    except Exception as e:
        logger.error("Failed to ensure Qdrant collection %r: %s", COLLECTION_NAME, e)
        raise


def embed_text(text: str) -> list[float]:
    """Generates a 384-dimensional dense vector for a single text."""
    model = get_embedding_model()
    embeddings = list(model.embed([text]))
    return embeddings[0].tolist()


def embed_batch(texts: list[str]) -> list[list[float]]:
    """Generates dense vectors for a list of texts."""
    model = get_embedding_model()
    embeddings = list(model.embed(texts))
    return [e.tolist() for e in embeddings]


def upsert_knowledge_points(points: list[dict[str, Any]]) -> int:
    """Upserts points into Qdrant. Each point must have 'id', 'text', 'metadata'."""
    if not points:
        return 0
    ensure_collection()
    client = get_qdrant_client()
    texts = [p["text"] for p in points]
    vectors = embed_batch(texts)

    qdrant_points = []
    for p, vec in zip(points, vectors):
        point_id = str(p.get("id") or uuid.uuid4())
        # Qdrant accepts UUID or int for point ID
        try:
            val_id = str(uuid.UUID(point_id))
        except ValueError:
            val_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, point_id))

        payload = dict(p.get("metadata") or {})
        payload["text"] = p["text"]
        payload["category"] = p.get("category", "general")

        qdrant_points.append(
            qmodels.PointStruct(
                id=val_id,
                vector=vec,
                payload=payload,
            )
        )

    client.upsert(collection_name=COLLECTION_NAME, points=qdrant_points)
    logger.info("Upserted %d points to Qdrant collection %r", len(qdrant_points), COLLECTION_NAME)
    return len(qdrant_points)


def search_knowledge(
    query: str,
    k: int = 3,
    score_threshold: float = 0.35,
    category: str | None = None,
) -> list[dict[str, Any]]:
    """Searches Qdrant knowledge base for text chunks semantically similar to query.
    Returns list of dicts: {'text': str, 'metadata': dict, 'score': float}.
    """
    if not query or not query.strip():
        return []
    try:
        ensure_collection()
        client = get_qdrant_client()
        query_vector = embed_text(query.strip())

        query_filter = None
        if category:
            query_filter = qmodels.Filter(
                must=[
                    qmodels.FieldCondition(
                        key="category",
                        match=qmodels.MatchValue(value=category),
                    )
                ]
            )

        search_result = client.query_points(
            collection_name=COLLECTION_NAME,
            query=query_vector,
            limit=k,
            query_filter=query_filter,
            score_threshold=score_threshold,
        )

        results = []
        for scored in search_result.points:
            payload = scored.payload or {}
            results.append({
                "text": payload.get("text", ""),
                "score": round(float(scored.score), 4),
                "metadata": {k: v for k, v in payload.items() if k != "text"},
            })
        return results
    except Exception as e:
        logger.warning("Qdrant search_knowledge failed: %s", e)
        return []


def format_project_chunk(project: dict[str, Any]) -> str:
    """Formats a property_project doc into a rich knowledge chunk for RAG."""
    name = project.get("name", "Unknown Project")
    loc = project.get("location", "Unknown Location")
    rera = project.get("rera_registration_number", "Registered")
    possession = project.get("possession_date") or "TBD"
    disclosure = project.get("rera_disclosure") or ""
    map_url = project.get("map_url") or ""

    lines = [
        f"Project: {name}",
        f"Location: {loc}",
        f"MahaRERA Registration Number: {rera}",
        f"Possession Timeline: {possession}",
    ]
    if disclosure:
        lines.append(f"RERA Disclosure: {disclosure}")
    if map_url:
        lines.append(f"Google Maps Location: {map_url}")
    return "\n".join(lines)


def format_unit_chunk(unit: dict[str, Any], project_name: str, location: str) -> str:
    """Formats a property_unit doc into an inventory knowledge chunk."""
    cfg = unit.get("configuration", "Apartment")
    price = unit.get("base_price", 0)
    carpet = unit.get("carpet_area", 0)
    tower = unit.get("tower", "")
    unit_no = unit.get("unit_number", "")
    facing = unit.get("facing", "East")
    status = unit.get("availability_status", "Available")
    amenities = unit.get("amenities") or []

    price_str = f"₹{price:,.0f}" if price else "Price on Request"
    amenities_str = ", ".join(amenities) if amenities else "Standard Residential Amenities"

    return (
        f"Unit at {project_name} ({location}): "
        f"Configuration: {cfg}, Carpet Area: {carpet} sq.ft, Base Price: {price_str}, "
        f"Tower: {tower}, Unit Number: {unit_no}, Facing: {facing}, Status: {status}. "
        f"Key Amenities: {amenities_str}."
    )
