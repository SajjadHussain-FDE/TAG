"""Structural guards: the isolation seam can't be bypassed by accident, and the platform side stays out of the app."""
import re
from pathlib import Path

from app import repo

APP = Path(__file__).resolve().parent.parent / "app"


def _py():
    return [p for p in APP.rglob("*.py") if "__pycache__" not in p.parts]


def test_only_db_and_repo_touch_the_database():
    for p in _py():
        if p.name in ("db.py", "repo.py"):
            continue
        src = p.read_text(encoding="utf-8")
        assert "get_db" not in src and "AsyncMongoClient" not in src, f"{p.name} bypasses repo.py"


def test_app_never_imports_platform_scripts():
    for p in _py():
        assert not re.search(r"^\s*(from|import)\s+scripts\b", p.read_text(encoding="utf-8"), re.M), p.name


CROSS_TENANT_LOOKUPS = {("memberships", "user_id"), ("memberships", "invite_token_hash")}  # login / accept-invite run before the tenant is known


def test_every_tenant_owned_index_leads_with_tenant_id():
    for coll, keys, _ in repo.INDEXES:
        if coll not in repo.GLOBAL and (coll, keys[0][0]) not in CROSS_TENANT_LOOKUPS:
            assert keys[0][0] == "tenant_id", (coll, keys)
