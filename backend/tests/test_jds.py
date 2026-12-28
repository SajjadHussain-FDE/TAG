import asyncio
import io
import json

import docx
import httpx

from app import jds, llm
from app.config import settings
from tests.helpers import add_user, login, make_tenant

JD = """Senior Developer, Pune (Hybrid). 5+ years of experience.
Must have Python and AWS or Azure. JavaScript is used by another team. B.Tech required."""


def item(term, quote):
    return {"term": term, "quote": quote}


ANSWER = {
    "is_jd": True, "title": "Senior Developer", "role_domain": "SDE",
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


async def test_a_stalled_ai_call_gives_up(client, monkeypatch):
    h = await headers(client)

    async def stall(payload):
        await asyncio.sleep(1)
    monkeypatch.setattr(settings, "openrouter_api_key", "k")
    monkeypatch.setattr(llm, "_post", stall)
    monkeypatch.setattr(jds, "AI_TIMEOUT", 0.05)
    assert (await client.post("/api/jds/extract", json={"text": JD}, headers=h)).status_code == 504
