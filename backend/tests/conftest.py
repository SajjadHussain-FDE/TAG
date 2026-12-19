"""Test harness. Runs against a throwaway database on a LOCAL mongo (`docker compose up -d mongo`).

Safety: refuses any non-local server unless TEST_ALLOW_REMOTE=1, and always overrides MONGODB_URI/MONGODB_DB
and blanks OPENROUTER_API_KEY *before* the app is imported, so tests can never touch the real `tag` DB or spend LLM credits.
"""
import os
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

import pytest

TEST_URI = os.environ.get("TEST_MONGODB_URI", "mongodb://localhost:27017")
TEST_DB = f"tag_test_{uuid.uuid4().hex[:8]}"

_host = urlparse(TEST_URI).hostname
if _host not in ("localhost", "127.0.0.1", "::1") and os.environ.get("TEST_ALLOW_REMOTE") != "1":
    raise pytest.UsageError(f"Refusing to run tests against non-local mongo host {_host!r} (set TEST_ALLOW_REMOTE=1 to override).")

os.environ["MONGODB_URI"] = TEST_URI
os.environ["MONGODB_DB"] = TEST_DB
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["ENVIRONMENT"] = "development"
os.environ["JWT_SECRET"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import get_db  # noqa: E402  (must come after the env overrides above)

from tests.helpers import new_client  # noqa: E402


@pytest.fixture(autouse=True)
async def clean_db():
    db = get_db()
    assert db.name == TEST_DB and db.name.startswith("tag_test_")
    for name in await db.list_collection_names():
        await db[name].drop()
    yield


@pytest.fixture
async def client():
    async with new_client() as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
async def _drop_test_db_at_end():
    yield  # runs on the session loop, the one the mongo client is bound to
    db = get_db()
    if db.name == TEST_DB:
        await db.client.drop_database(TEST_DB)
