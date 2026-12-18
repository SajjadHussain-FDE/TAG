"""Platform CLI, driven the way an operator runs it (`python -m scripts.platform_admin ...` in a subprocess, inside platform()).
Calling the functions directly skips that wrapper and once hid a real crash."""
import os
import re
import subprocess
import sys
from pathlib import Path

from app import repo
from tests.helpers import PW, login

BACKEND = Path(__file__).resolve().parent.parent


def cli(*args, module="scripts.platform_admin") -> subprocess.CompletedProcess:
    assert os.environ["MONGODB_DB"].startswith("tag_test_")  # the subprocess inherits the throwaway DB, never a real one
    return subprocess.run([sys.executable, "-m", module, *args], cwd=BACKEND, capture_output=True, text=True, env=os.environ)


def token_of(out: str) -> str:
    return re.search(r"shown once[^:]*: (\S+)", out).group(1)


async def test_bootstrap_first_tenant_admin_end_to_end(client):
    r = cli("create-tenant", "--name", "Acme", "--admin-email", "Boss@Acme.com", "--demo")
    assert r.returncode == 0, r.stderr
    tok = token_of(r.stdout)
    assert (await client.post("/api/auth/login", json={"email": "boss@acme.com", "password": PW})).status_code == 401  # not active yet
    assert (await client.post("/api/auth/accept-invite", json={"token": tok, "password": PW})).status_code == 200
    h = await login(client, "boss@acme.com")
    me = (await client.get("/api/auth/me", headers=h)).json()
    assert me["role"] == "tenant_admin" and me["tenant"]["name"] == "Acme"
    assert (await client.get("/api/admin/members", headers=h)).json()["total"] == 1
    assert (await client.get("/api/candidates", headers=h)).json()["total"] == 3  # --demo data, in THIS tenant only


async def test_two_tenants_get_independent_admins_and_data(client):
    toks = {}
    for name, email, demo in (("A", "a@a.com", ["--demo"]), ("B", "b@b.com", [])):
        r = cli("create-tenant", "--name", name, "--admin-email", email, *demo)
        assert r.returncode == 0, r.stderr
        toks[email] = token_of(r.stdout)
        await client.post("/api/auth/accept-invite", json={"token": toks[email], "password": PW})
    ha, hb = await login(client, "a@a.com"), await login(client, "b@b.com")
    assert (await client.get("/api/candidates", headers=ha)).json()["total"] == 3
    assert (await client.get("/api/candidates", headers=hb)).json()["total"] == 0
    ma = (await client.get("/api/admin/members", headers=ha)).json()["items"][0]["id"]
    assert (await client.delete(f"/api/admin/members/{ma}", headers=hb)).status_code == 404  # B's admin can't touch A's admin
    rows = cli("list-tenants").stdout.strip().splitlines()
    assert len(rows) == 2 and "members=1" in rows[0] and "candidates=3" in rows[0] and "members=1" in rows[1] and "candidates=0" in rows[1]  # per tenant, not global


async def test_suspend_and_resume(client):
    r = cli("create-tenant", "--name", "Acme", "--admin-email", "boss@acme.com")
    tid = re.search(r"created tenant (\S+)", r.stdout).group(1)
    await client.post("/api/auth/accept-invite", json={"token": token_of(r.stdout), "password": PW})
    h = await login(client, "boss@acme.com")
    assert cli("suspend-tenant", "--id", tid).returncode == 0
    assert (await client.get("/api/auth/me", headers=h)).status_code == 401
    assert (await client.post("/api/auth/login", json={"email": "boss@acme.com", "password": PW})).status_code == 401
    with repo.tenant_context(tid):
        assert await repo.count("memberships") == 1  # data kept
    assert cli("resume-tenant", "--id", tid).returncode == 0
    assert (await client.get("/api/auth/me", headers=h)).status_code == 200


async def test_bad_input_fails_cleanly():
    for args in (("create-tenant", "--name", " ", "--admin-email", "a@a.com"), ("create-tenant", "--name", "X", "--admin-email", "nope"),
                 ("suspend-tenant", "--id", "t404")):
        r = cli(*args)
        assert r.returncode != 0 and "ERROR:" in r.stderr and "Traceback" not in r.stderr, (args, r.stderr)


async def test_reissue_invite(client):
    tok = token_of(cli("create-tenant", "--name", "Acme", "--admin-email", "boss@acme.com").stdout)
    r = cli("reissue-invite", "--email", "Boss@Acme.com")
    assert r.returncode == 0, r.stderr
    new = token_of(r.stdout)
    assert new != tok
    assert (await client.post("/api/auth/accept-invite", json={"token": tok, "password": PW})).status_code == 400  # old token is dead
    assert (await client.post("/api/auth/accept-invite", json={"token": new, "password": PW})).status_code == 200
    await login(client, "boss@acme.com")
    again = cli("reissue-invite", "--email", "boss@acme.com")  # now active: must not mint another way in
    assert again.returncode != 0 and "no pending invite" in again.stderr
    assert "no pending invite" in cli("reissue-invite", "--email", "nobody@x.com").stderr


async def test_operator_lifecycle_is_cli_only(monkeypatch):
    r = cli("create-operator", "--email", "Op@Tag.io", "--name", "Op")
    assert r.returncode == 0, r.stderr
    tok = re.search(r"enrolment token[^:]*: (\S+)", r.stdout).group(1)
    assert f"/platform.html#enroll={tok}" in r.stdout
    assert "already exists" in cli("create-operator", "--email", "op@tag.io").stderr
    assert "op@tag.io" in cli("list-operators").stdout and "pending" in cli("list-operators").stdout
    r2 = cli("reset-operator", "--email", "op@tag.io")
    assert r2.returncode == 0 and re.search(r"enrolment token[^:]*: (\S+)", r2.stdout).group(1) != tok  # old link dead
    assert (await repo.find_one("operators", {"email": "op@tag.io"}))["enroll_token_hash"] != tok
    assert cli("disable-operator", "--email", "op@tag.io").returncode == 0
    assert "disabled" in cli("list-operators").stdout
    assert "no such operator" in cli("disable-operator", "--email", "ghost@tag.io").stderr
