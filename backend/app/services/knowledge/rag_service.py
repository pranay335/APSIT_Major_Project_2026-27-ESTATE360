"""RAG and Qdrant Vector Search Service for Estate360.
Handles fastembed embedding generation, Qdrant collection lifecycle,
inventory indexing, project synchronization, and semantic knowledge retrieval.
"""
import logging
import socket
import threading
import time
import uuid
from typing import Any
from urllib.parse import urlparse

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels
from fastembed import TextEmbedding

from app.core.config import settings

logger = logging.getLogger(__name__)

COLLECTION_NAME = "estate360_knowledge"
EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"
VECTOR_DIMENSION = 384

# Retrieval is a bonus on a live phone call, never a dependency: it must not be able to stall the call.
# Three things keep it honest (measured on Windows: a refused Qdrant connection cost 4-7s per search, and
# the first embedding-model load 34s, both on the call's event loop):
#   * after a failure Qdrant is skipped for QDRANT_RETRY_SECONDS instead of being retried every turn;
#   * a 0.3s TCP probe runs before any real work;
#   * a search never loads the embedding model - it starts loading it in the background and answers empty.
QDRANT_RETRY_SECONDS = 60.0
QDRANT_PROBE_TIMEOUT = 0.3

_qdrant_client: QdrantClient | None = None
_embedding_model: TextEmbedding | None = None
_model_lock = threading.Lock()
_warmup_started = False
_qdrant_down_until = 0.0
_collection_ready = False


def _qdrant_endpoint() -> tuple[str, int]:
    url = settings.estate360_qdrant_url or "http://localhost:6333"
    parsed = urlparse(url if "://" in url else f"http://{url}")
    return parsed.hostname or "localhost", parsed.port or (443 if parsed.scheme == "https" else 6333)


def mark_qdrant_down(reason: str) -> None:
    """Stop trying Qdrant for QDRANT_RETRY_SECONDS. Logs once per outage, not once per turn."""
    global _qdrant_down_until, _collection_ready
    first = time.monotonic() >= _qdrant_down_until
    _qdrant_down_until = time.monotonic() + QDRANT_RETRY_SECONDS
    _collection_ready = False
    if first:
        logger.warning("Qdrant unavailable (%s): knowledge search is off for %.0fs", reason, QDRANT_RETRY_SECONDS)


def qdrant_reachable() -> bool:
    """True when something accepts connections at the Qdrant address. Bounded by QDRANT_PROBE_TIMEOUT, and
    answers False instantly while an outage is being waited out."""
    if time.monotonic() < _qdrant_down_until:
        return False
    host, port = _qdrant_endpoint()
    try:
        with socket.create_connection((host, port), timeout=QDRANT_PROBE_TIMEOUT):
            return True
    except OSError as e:
        mark_qdrant_down(str(e) or type(e).__name__)
        return False


def embedding_model_ready() -> bool:
    return _embedding_model is not None


def get_embedding_model() -> TextEmbedding:
    """Returns the cached Fastembed TextEmbedding instance (loads it, once, if needed - this can take
    tens of seconds on first use, so never call it from a live call; see warm_up_embedding_model)."""
    global _embedding_model
    with _model_lock:
        if _embedding_model is None:
            _embedding_model = TextEmbedding(model_name=EMBEDDING_MODEL_NAME)
        return _embedding_model


def warm_up_embedding_model() -> None:
    """Load the embedding model on a background thread, once, so the first real search finds it ready."""
    global _warmup_started
    if _embedding_model is not None or _warmup_started:
        return
    _warmup_started = True

    def _load() -> None:
        global _warmup_started
        try:
            get_embedding_model()
            logger.info("Embedding model %s is ready", EMBEDDING_MODEL_NAME)
        except Exception as e:
            _warmup_started = False  # allow a later retry
            logger.warning("Embedding model failed to load: %s", e)

    threading.Thread(target=_load, name="embedding-warmup", daemon=True).start()


def get_qdrant_client() -> QdrantClient:
    """Returns the QdrantClient configured with URL and API Key."""
    global _qdrant_client
    if _qdrant_client is None:
        url = settings.estate360_qdrant_url or "http://localhost:6333"
        api_key = settings.estate360_qdrant_api_key or None
        _qdrant_client = QdrantClient(url=url, api_key=api_key, timeout=3, check_compatibility=False)
    return _qdrant_client


def ensure_collection() -> None:
    """Ensures that the knowledge collection exists in Qdrant with cosine distance."""
    global _collection_ready
    if _collection_ready:
        return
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
        _collection_ready = True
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
    if not qdrant_reachable():
        return 0  # the record is already saved in Mongo; the vector copy catches up on the next ingest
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
    if not qdrant_reachable():
        return []
    if not embedding_model_ready():
        warm_up_embedding_model()
        logger.info("Knowledge search skipped: the embedding model is still loading")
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
        mark_qdrant_down(type(e).__name__)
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
