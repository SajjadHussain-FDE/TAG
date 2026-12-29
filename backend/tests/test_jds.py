import asyncio
import io
import json

import docx
import httpx

from app import jds, jobs, llm, repo, resumes
from app.config import settings
from app.db import get_db, now
from tests.helpers import add_user, login, make_tenant

JD = """Senior Developer, Pune (Hybrid). 5+ years of experience.
Must have Python and AWS or Azure. JavaScript is used by another team. B.Tech required."""


def item(term, quote):
    return {"term": term, "quote": quote}


ANSWER = {
    "is_jd": True, "title": "Senior Developer", "role_domain": "SDE",
    "summary": "Builds services in Python.", "domain_note": "Writes software; not the same as IT support.",
    "must_have": [item("Python", "Must have Python and AWS or Azure."), item("AWS / Azure", "Must have Python and AWS or Azure."),
                  item("Java", "JavaScript is used by another team."), item("Kafka", "Must have Kafka")],
    "good_to_have": [], "min_experience": 5, "max_experience": 8, "experience_quote": "5+ years of experience",
    "location": item("Pune", "Senior Developer, Pune (Hybrid)."), "work_mode": item("Hybrid", "Pune (Hybrid)"),
    "certifications": [item("CISSP", "CISSP required"), item("Python", "Must have Python and AWS or Azure.")], "qualifications": [item("B.Tech", "B.Tech required.")], "warnings": [],
}


def fake_model(monkeypatch, status=200, content=ANSWER):
    async def post(payload):
        return httpx.Response(status, json={"choices": [{"message": {"content": json.dumps(content)}}]})
    monkeypatch.setattr(settings, "openrouter_api_key", "k")
    monkeypatch.setattr(llm, "_post", post)


async def headers(client, tenant="A", email="r@a.com"):
    await add_user(await make_tenant(tenant), email)
    return await login(client, email)


async def test_extraction_keeps_only_what_the_jd_says(client, monkeypatch):
    h = await headers(client)
    fake_model(monkeypatch)
    r = (await client.post("/api/jds/extract", json={"text": JD}, headers=h)).json()
    assert r["mandatory"] == ["Python", "AWS / Azure"]
    assert r["suggested"] == ["Java", "Kafka"]  # "Java" is only inside "JavaScript"; the Kafka quote is invented
    assert (r["minExp"], r["maxExp"]) == (5, None)  # 8 is nowhere in the JD
    assert (r["location"], r["workMode"], r["qualification"], r["certifications"]) == ("Pune", "Hybrid", "B.Tech", ["Python"])  # listed as a skill too, kept in both
    assert any("CISSP" in w for w in r["warnings"])
    assert (r["summary"], r["domainNote"]) == (ANSWER["summary"], ANSWER["domain_note"])


async def test_extraction_fits_what_can_be_saved(client, monkeypatch):
    h = await headers(client)
    long = "B.Tech " + "x" * 600
    fake_model(monkeypatch, content={**ANSWER, "qualifications": [item(long, long)], "min_experience": 99, "experience_quote": "99 years"})
    r = (await client.post("/api/jds/extract", json={"text": f"{JD} {long} 99 years"}, headers=h)).json()
    assert len(r["qualification"]) == 500 and r["minExp"] is None


async def test_extraction_errors(client, monkeypatch):
    h = await headers(client)
    async def go(text=JD):
        return await client.post("/api/jds/extract", json={"text": text}, headers=h)
    assert (await client.post("/api/jds/extract", json={"text": JD})).status_code == 401
    assert (await go()).status_code == 503  # no key
    assert (await go("x" * 20_001)).status_code == 422
    for status, expect in ((401, 502), (429, 429), (500, 502)):
        fake_model(monkeypatch, status)
        assert (await go()).status_code == expect
    fake_model(monkeypatch, content={"nope": 1})
    assert (await go()).status_code == 502
    fake_model(monkeypatch, content={**ANSWER, "is_jd": False})
    assert (await go()).status_code == 422


async def test_read_file(client):
    h = await headers(client)

    async def up(name, data):
        return await client.post("/api/jds/read-file", params={"filename": name}, content=data, headers=h)
    d = docx.Document()
    d.add_paragraph("Data Engineer")
    d.add_table(rows=1, cols=2).rows[0].cells[1].text = "Spark"
    buf = io.BytesIO()
    d.save(buf)
    text = (await up("a.docx", buf.getvalue())).json()["text"]
    assert "Data Engineer" in text and "Spark" in text
    assert (await up("a.txt", b"Python developer")).json()["text"] == "Python developer"
    assert (await up("a.pdf", b"not a pdf")).status_code == 422
    assert (await up("a.doc", b"old")).status_code == 415
    assert (await up("a.txt", b"  ")).status_code == 422


async def test_saved_jds(client):
    h, other = await headers(client), await headers(client, "B", "r@b.com")
    body = {"customer": "Acme", "title": "Dev (C++)", "jdText": "one"}
    j = (await client.post("/api/jds", json=body, headers=h)).json()
    assert (j["id"], j["version"], j["recruiter"], j["minExp"]) == ("JD-2001", 1, "r", None)
    url = f"/api/jds/{j['id']}"
    assert (await client.post(f"{url}/status", json={"status": "Active"}, headers=h)).status_code == 422  # no skills
    assert (await client.put(url, json={**body, "minExp": 9, "maxExp": 2}, headers=h)).status_code == 422
    assert (await client.put(url, json={**body, "jdText": "two", "mandatory": ["C++"]}, headers=h)).json()["version"] == 2
    assert (await client.post(f"{url}/status", json={"status": "Active"}, headers=h)).json()["status"] == "Active"
    assert (await client.get("/api/jds", params={"q": "c++ acme", "status": "Active"}, headers=h)).json()["total"] == 1
    for r in (await client.get(url, headers=other), await client.put(url, json=body, headers=other)):
        assert r.status_code == 404
    assert (await client.get("/api/jds", headers=other)).json()["total"] == 0


async def test_clear_all(client, monkeypatch):
    monkeypatch.setattr(resumes, "enqueue", lambda *a: None)  # parsing is not what is tested here
    team = await make_tenant("A")
    await add_user(team, "r@a.com")
    await add_user(team, "m@a.com", "manager")
    h, boss = await login(client, "r@a.com"), await login(client, "m@a.com")
    other = await headers(client, "B", "r@b.com")
    body = {"customer": "Acme", "title": "Dev"}
    theirs = (await client.post("/api/jds", json=body, headers=h)).json()["id"]
    j = (await client.post("/api/jds", json=body, headers=boss)).json()
    await client.post("/api/jds", json=body, headers=other)
    up = await client.put("/api/resumes", params={"jd": j["id"], "filename": "a.txt"}, content=b"Asha Rao", headers=boss)
    rid = up.json()["items"][0]["id"]

    assert (await client.delete("/api/jds", headers=h)).status_code == 403  # a recruiter
    assert (await client.delete("/api/jds", headers=boss)).json() == {"deleted": 1}
    assert (await client.get("/api/jds", headers=boss)).json()["total"] == 0
    assert (await client.get(f"/api/jds/{theirs}", headers=h)).status_code == 200  # a teammate's JD is not yours to clear
    assert (await client.get("/api/jds", headers=other)).json()["total"] == 1
    kept = (await client.get(f"/api/resumes/{rid}", headers=boss)).json()
    assert (kept["jdDeleted"], kept["jdTitle"]) == (True, "JD deleted")
    assert (await client.get("/api/resumes", headers=boss)).json()["total"] == 1
    assert (await client.get(f"/api/resumes/{rid}", headers=h)).status_code == 404
    assert (await client.get("/api/resumes", headers=h)).json()["total"] == 0
    # the number is not handed out again, so the old resume cannot attach to a new job
    assert (await client.post("/api/jds", json=body, headers=boss)).json()["id"] != j["id"]


async def test_a_stalled_ai_call_gives_up(client, monkeypatch):
    h = await headers(client)

    async def stall(payload):
        await asyncio.sleep(1)
    monkeypatch.setattr(settings, "openrouter_api_key", "k")
    monkeypatch.setattr(llm, "_post", stall)
    monkeypatch.setattr(jds, "AI_TIMEOUT", 0.05)
    assert (await client.post("/api/jds/extract", json={"text": JD}, headers=h)).status_code == 504


async def test_private_workspaces(client, monkeypatch):
    monkeypatch.setattr(jobs, "spawn", lambda *a: None)  # the background work itself is tested elsewhere
    team = await make_tenant("A")
    for email, role in (("m@a.com", "tenant_admin"), ("a@a.com", "recruiter"), ("b@a.com", "recruiter")):
        await add_user(team, email, role)
    m, a, b = [await login(client, f"{x}@a.com") for x in "mab"]
    stranger = await headers(client, "B", "c@b.com")
    body = {"customer": "Acme", "title": "Dev", "mandatory": ["Python"]}
    jd = (await client.post("/api/jds", json=body, headers=a)).json()["id"]
    up = await client.put("/api/resumes", params={"jd": jd, "filename": "a.txt"}, content=b"Asha Rao", headers=a)
    rid = up.json()["items"][0]["id"]

    async def total(h, what="jds"):
        return (await client.get(f"/api/{what}", headers=h)).json()["total"]
    assert [await total(h) for h in (a, b, m)] == [1, 0, 0]  # a Manager's own list is their own too
    assert [await total(h, "resumes") for h in (a, b, m)] == [1, 0, 0]

    url, res = f"/api/jds/{jd}", f"/api/resumes/{rid}"
    # ranked, selected and formatted, so every per-candidate route has something to refuse
    match = {"score": 80, "scores": {}, "mandatory": "Pass", "evidence": [], "gaps": [], "confidence": "High", "key": "old"}
    with repo.tenant_context(team):
        await repo.update("resumes", {"ref": rid}, {"status": "Parsed", "selected": True, "match": match, "formatStatus": "Done",
                                                    "format": {"blocks": [], "left": [], "unpolished": 0, "key": ""}})
    for method, path, kw in (("GET", f"/api/matches/{jd}/{rid}", {}), ("GET", f"/api/format/{jd}/{rid}", {}),
                             ("PATCH", f"/api/format/{jd}/{rid}", {"json": {"undo": []}}), ("PATCH", f"/api/tracker/{jd}/{rid}", {"json": {"ctc": "1"}})):
        assert (await client.request(method, path, headers=a, **kw)).status_code == 200, (method, path)
    pick = {"ids": [rid], "selected": True}
    calls = [("GET", url, {}), ("PUT", url, {"json": body}), ("POST", f"{url}/status", {"json": {"status": "Closed"}}),
             ("GET", res, {}), ("GET", f"{res}/file", {}), ("PATCH", res, {"json": {"name": "x"}}), ("POST", f"{res}/retry", {}),
             ("GET", "/api/resumes", {"params": {"jd": jd}}),
             ("PUT", "/api/resumes", {"params": {"jd": jd, "filename": "b.txt"}, "content": b"Ravi"}),
             ("GET", f"/api/matches/{jd}", {}), ("GET", f"/api/matches/{jd}/{rid}", {}), ("POST", f"/api/matches/{jd}/run", {}),
             ("POST", f"/api/matches/{jd}/selection", {"json": pick}),
             ("GET", f"/api/format/{jd}", {}), ("POST", f"/api/format/{jd}/run", {}), ("GET", f"/api/format/{jd}/files", {}),
             ("GET", f"/api/format/{jd}/{rid}", {}), ("PATCH", f"/api/format/{jd}/{rid}", {"json": {"undo": []}}),
             ("GET", f"/api/format/{jd}/{rid}/file", {}),
             ("GET", f"/api/tracker/{jd}", {}), ("PATCH", f"/api/tracker/{jd}/{rid}", {"json": {"ctc": "1"}})]
    for who in (b, stranger):
        for method, path, kw in calls:
            r = await client.request(method, path, headers=who, **kw)
            assert r.status_code == 404, (method, path, r.status_code)

    ids = {x["name"]: x["id"] for x in (await client.get("/api/jds/members", headers=m)).json()["items"]}
    for r in (await client.get("/api/jds/members", headers=a), await client.get("/api/team", headers=a),
              await client.post(f"{url}/owner", json={"ownerId": ids["b"]}, headers=a)):
        assert r.status_code == 403
    assert (await client.get(url, headers=m)).status_code == 200  # a Manager can open and edit
    edited = (await client.put(url, json={**body, "title": "Dev 2"}, headers=m)).json()
    assert (edited["recruiter"], edited["lastWorked"]["name"]) == ("a", "m")

    moved = (await client.post(f"{url}/owner", json={"ownerId": ids["b"]}, headers=m)).json()
    assert (moved["ownerId"], moved["recruiter"]) == (ids["b"], "b")
    assert (await client.get(url, headers=a)).status_code == 404 and (await client.get(res, headers=a)).status_code == 404
    assert (await client.get(res, headers=b)).status_code == 200
    assert (await total(b), await total(b, "resumes"), await total(a, "resumes")) == (1, 1, 0)
    outsider = (await client.get("/api/auth/me", headers=stranger)).json()["user"]["id"]
    assert (await client.post(f"{url}/owner", json={"ownerId": outsider}, headers=m)).status_code == 422

    async def board(h=m):
        got = (await client.get("/api/team", headers=h)).json()
        return {x["name"]: [j["id"] for j in x["jds"]] for x in got["members"]}, [j["id"] for j in got["unassigned"]]
    assert await board() == ({"a": [], "b": [jd], "m": []}, [])

    with repo.tenant_context(team):
        await repo.update("memberships", {"user_id": ids["b"]}, {"status": "deactivated"})
    assert (await board())[0]["b"] == [jd]  # still shown, so it can be assigned on
    assert (await client.post(f"{url}/owner", json={"ownerId": ids["b"]}, headers=m)).status_code == 422
    # a JD saved before owners had ids
    await get_db().jds.update_many({}, {"$unset": {"ownerId": ""}})
    assert (await board())[1] == [jd]
    assert (await client.get(url, headers=a)).status_code == 404


async def test_each_step_records_who_did_it(client, monkeypatch):
    monkeypatch.setattr(jobs, "spawn", lambda *a: None)  # the background work itself is tested elsewhere
    team = await make_tenant("A")
    await add_user(team, "a@a.com")
    await add_user(team, "b@a.com", "manager")
    a, b = await login(client, "a@a.com"), await login(client, "b@a.com")
    body = {"customer": "Acme", "title": "Dev", "mandatory": ["Python"]}
    jd = (await client.post("/api/jds", json=body, headers=a)).json()["id"]
    await client.post(f"/api/jds/{jd}/status", json={"status": "Active"}, headers=a)
    with repo.tenant_context(team):
        await repo.insert("resumes", {"_id": f"{team}-r", "ref": "RES-1", "jd": jd, "status": "Parsed", "name": "Asha",
                                      "match": {"score": 80, "key": "old"}, "fileHash": "x", "uploadedAt": now()})

    async def last():
        return (await client.get(f"/api/jds/{jd}", headers=a)).json()["lastWorked"]["name"]

    async def by_b(method, url, resume=None, **kw):
        """b's action, after resetting the line to a."""
        await client.put(f"/api/jds/{jd}", json={**body, "status": "Active"}, headers=a)
        if resume:
            with repo.tenant_context(team):
                await repo.update("resumes", {"ref": "RES-1"}, resume)
        r = await client.request(method, url, headers=b, **kw)
        assert r.status_code == 200, (url, r.text)
        return await last()

    pick = {"ids": ["RES-1"], "selected": True}
    assert await by_b("POST", f"/api/matches/{jd}/selection", json=pick) == "b"
    assert await by_b("POST", f"/api/matches/{jd}/run") == "b"
    failed = {"formatStatus": "Failed"}
    assert await by_b("POST", f"/api/format/{jd}/run", failed, params={"auto": True}) == "a"  # only opened the page
    assert await by_b("POST", f"/api/format/{jd}/run", failed) == "b"
    assert await by_b("PATCH", f"/api/format/{jd}/RES-1", {"formatStatus": "Done"}, json={"undo": []}) == "b"
    assert await by_b("PATCH", f"/api/tracker/{jd}/RES-1", json={"ctc": "1"}) == "b"
    assert await by_b("PATCH", "/api/resumes/RES-1", json={"name": "Asha Rao"}) == "b"
    assert await by_b("POST", "/api/resumes/RES-1/retry") == "b"
