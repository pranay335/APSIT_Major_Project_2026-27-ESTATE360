"""Dev-only helper: boots the real FastAPI app with an in-memory Mongo
double instead of a live MongoDB, so the full HTTP stack can be smoke-tested
without Docker/a running Mongo instance. Not used in staging/production —
see app/db/mongo.py for the real connection path."""
import uvicorn
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app

_client = AsyncMongoMockClient()
_original_get_db = mongo.get_db


def _mock_get_db():
    return _client["estate360_dev"]


app.dependency_overrides[_original_get_db] = _mock_get_db

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
