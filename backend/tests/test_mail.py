"""Mailbox connections: owner-only control, admins see metadata only, tokens never leave the server. Mail is a fake provider."""
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet

from app import mail, repo
from app.config import settings
from app.db import new_id
from tests.helpers import add_user, login, make_tenant


class FakeProvider:
    auth, scope, extra = "https://provider.test/auth", "mail", {}

    async def exchange(self, code, verifier, redirect):
        return "refresh-123", "rec@mail.test"

    async def send(self, refresh, frm, to, subject, body, thread_id, files):
        raise mail.AuthError("revoked")


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setitem(mail.PROVIDERS, "fake", FakeProvider())
    monkeypatch.setattr(mail, "_creds", lambda name: ("id", "secret"))
    monkeypatch.setattr(settings, "mailbox_token_key", Fernet.generate_key().decode())


@pytest.fixture
async def w(client, fake):
    tid = await make_tenant("A")
    rec = await add_user(tid, "rec@a.com")
    await add_user(tid, "mgr@a.com", "manager")
    await add_user(tid, "adm@a.com", "tenant_admin")
    with repo.tenant_context(tid):
        mid = await new_id("mbx")
        await repo.insert("mailboxes", {"_id": mid, "owner_member_id": rec["membership_id"], "provider": "fake", "address": "rec@a.com", "status": "connected",
                                        "token_enc": Fernet(settings.mailbox_token_key.encode()).encrypt(b"r").decode(), "send_enabled": True})
    return {"tid": tid, "rec": rec, "mid": mid, "H": await login(client, "rec@a.com"), "HM": await login(client, "mgr@a.com"), "HA": await login(client, "adm@a.com")}


async def test_switches_are_owner_only_and_admin_sees_no_token(client, w):
    mid = w["mid"]
    assert (await client.patch(f"/api/mailboxes/{mid}", headers=w["HA"], json={"send_enabled": False})).status_code == 404
    rows = (await client.get("/api/mailboxes", headers=w["HA"])).json()
    assert rows and "token_enc" not in rows[0] and rows[0]["mine"] is False
    assert (await client.get("/api/mailboxes", headers=w["HM"])).json() == []
    assert (await client.patch(f"/api/mailboxes/{mid}", headers=w["H"], json={"send_enabled": False})).json()["send_enabled"] is False
    assert (await client.delete(f"/api/mailboxes/{mid}", headers=w["HM"])).status_code == 404
    assert (await client.delete(f"/api/mailboxes/{mid}", headers=w["HA"])).status_code == 200  # an admin may cut it off
    with repo.tenant_context(w["tid"]):
        assert (await repo.get("mailboxes", mid))["token_enc"] == ""


async def test_connect_is_bound_to_the_member_who_started_it(client, w):
    url = (await client.post("/api/mailboxes/connect/fake", headers=w["H"])).json()["url"]
    body = {"code": "c", "state": parse_qs(urlparse(url).query)["state"][0]}
    assert (await client.post("/api/mailboxes/callback", headers=w["HM"], json=body)).status_code == 400
    r = await client.post("/api/mailboxes/callback", headers=w["H"], json=body)
    assert r.status_code == 201 and r.json()["address"] == "rec@mail.test" and "refresh-123" not in r.text and "token_enc" not in r.json()
    with repo.tenant_context(w["tid"]):
        assert [a["action"] for a in await repo.find("audit_log", {"target_type": "mailbox"})] == ["mailbox.connect"]


async def test_revoked_access_marks_the_mailbox(w):
    with repo.tenant_context(w["tid"]):
        with pytest.raises(RuntimeError):
            await mail.send(await repo.get("mailboxes", w["mid"]), "x@y.com", "s", "b")
        assert (await repo.get("mailboxes", w["mid"]))["status"] == "error"


async def test_providers_endpoint_reports_setup_without_leaking_secrets(client, w, monkeypatch):
    monkeypatch.setattr(mail, "_creds", lambda name: ("gid", "SECRET-VALUE") if name == "google" else ("", ""))
    r = await client.get("/api/mailboxes/providers", headers=w["H"])
    assert r.json() == {"google": True, "microsoft": False, "key_set": True} and "SECRET" not in r.text
    assert (await client.get("/api/mailboxes/providers")).status_code == 401
    monkeypatch.setattr(settings, "mailbox_token_key", "")
    assert (await client.get("/api/mailboxes/providers", headers=w["H"])).json()["key_set"] is False


def test_provider_queries_only_contain_clean_addresses():
    assert mail.clean(['a@x.com" OR "b', "o'brien@x.com", "A@X.com", " ok@x.com ", "", None, "no-at-sign", "a@x.com"]) == ["a@x.com", "ok@x.com"]
    assert mail.gmail_query(100.9, ["a@x.com", "b@x.com"]) == "in:inbox after:100 from:(a@x.com OR b@x.com)"
    f = mail.graph_filter("2027-01-01T00:00:00Z", ["a@x.com", "b@x.com"])
    assert f == "receivedDateTime ge 2027-01-01T00:00:00Z and (from/emailAddress/address eq 'a@x.com' or from/emailAddress/address eq 'b@x.com')"


@pytest.mark.parametrize("provider", [mail.Google(), mail.Microsoft()])
async def test_a_sender_not_asked_for_is_never_opened(monkeypatch, provider):
    """Even if the provider ignores the filter, only the headers are looked at: no body or attachment is fetched."""
    fetched = []

    async def access(refresh):
        return "tok"

    async def get(url, token, **params):
        fetched.append((url, params))
        if provider.name == "microsoft":
            return {"value": [{"id": "m1", "from": {"emailAddress": {"address": "stranger@x.com"}}}]}
        if url.endswith("/messages"):
            return {"messages": [{"id": "m1"}]}
        return {"payload": {"headers": [{"name": "From", "value": "S <stranger@x.com>"}]}}
    monkeypatch.setattr(provider, "_access", access)
    monkeypatch.setattr(mail, "_get", get)
    assert await provider.list_new("r", 0, ["wanted@x.com"]) == []
    assert all(p.get("format") != "full" and "$expand" not in p for _, p in fetched)
