import json
import re

import httpx

from app import llm, matching, resumes, scoring
from app.config import settings
from app.db import get_db
from tests.helpers import add_user, login, make_tenant

JD_TEXT = "Java developer. You will build payment services."
STRONG = "Asha\nSkills: Java, Kafka\nAcme, Developer, Jan 2015 - Jan 2025\nBuilt payment services."
WEAK = "Ravi\nSkills: Python\nAcme, Developer, Jan 2023 - Jan 2025"


def parsed(text):
    skills = text.split("Skills: ")[1].split("\n")[0]
    dates = re.findall(r"Jan (\d{4})", text)
    return {"is_resume": True, "name": text.split("\n")[0], "headline": "Developer", "current_employer": "Acme", "location": "",
            "summary": "", "skills": [{"term": t, "quote": f"Skills: {skills}"} for t in skills.split(", ")],
            "experience": [{"employer": "Acme", "title": "Developer", "start": f"{dates[0]}-01", "end": f"{dates[1]}-01",
                            "achievements": [], "quote": f"Acme, Developer, Jan {dates[0]} - Jan {dates[1]}"}],
            "education": [], "projects": [], "certifications": [], "stated_years": None, "stated_quote": ""}


def fake_model(monkeypatch, fail_judging=False):
    """Parses from the text; judges the duty as met with a real line, and claims Kafka with an invented one."""
    calls = []

    async def post(payload):
        kind = payload["response_format"]["json_schema"]["name"]
        doc = payload["messages"][1]["content"]
        calls.append(kind)
        if kind == "Resume":
            out = parsed(doc.removeprefix("<document>\n").removesuffix("\n</document>"))
        elif kind == "Duties":
            out = {"responsibilities": [{"duty": "Build payment services", "quote": "You will build payment services."},
                                        {"duty": "Lead the board", "quote": "not in the JD"}]}
        else:
            if fail_judging:
                return httpx.Response(401, json={})
            listed = re.findall(r"^(\d+)\. \[(\w+)\] (.*)$", doc, re.M)
            out = {"judgments": []}
            for i, what, text in listed:
                if what == "responsibility" and "Built payment services." in doc:
                    out["judgments"].append({"id": i, "status": "met", "quote": "Built payment services."})
                elif text == "Kafka":
                    out["judgments"].append({"id": i, "status": "met", "quote": "Ran a Kafka cluster"})
                else:
                    out["judgments"].append({"id": i, "status": "not_evidenced", "quote": ""})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(out)}}]})
    monkeypatch.setattr(settings, "openrouter_api_key", "k")
    monkeypatch.setattr(llm, "_post", post)
    return calls


JD = {"customer": "ABC", "title": "Java Dev", "mandatory": ["Java"], "preferred": ["Kafka"], "minExp": 5,
      "jdText": JD_TEXT, "status": "Active"}


async def setup(client, tenant="A", email="r@a.com", **jd):
    await add_user(await make_tenant(tenant), email)
    h = await login(client, email)
    return h, (await client.post("/api/jds", json=JD | jd, headers=h)).json()["id"]


async def upload(client, h, jd, **texts):
    for name, text in texts.items():
        r = await client.put("/api/resumes", params={"jd": jd, "filename": f"{name}.txt"}, content=text.encode(), headers=h)
        assert r.status_code == 200, r.text
    await resumes.drain()


async def ranked(client, h, jd):
    return (await client.get(f"/api/matches/{jd}", headers=h)).json()


async def test_ranked_after_parsing_with_checked_evidence(client, monkeypatch):
    h, jd = await setup(client)
    calls = fake_model(monkeypatch)
    await upload(client, h, jd, weak=WEAK, strong=STRONG)
    got = await ranked(client, h, jd)
    best, worst = got["items"]
    assert (best["candidate"]["name"], best["mandatory"], worst["candidate"]["name"], worst["mandatory"]) == ("Asha", "Pass", "Ravi", "Fail")
    # Kafka counts for Asha because the parser found it, not because of the invented quote
    assert best["scores"] == {"technical": 100, "experience": 100, "responsibilities": 100, "domain": None, "education": None, "certifications": None}
    assert best["score"] == 100 and best["confidence"] == "High"
    assert worst["scores"]["technical"] == 0 and worst["scores"]["experience"] == 42  # 2.1 of 5 years (both end months count)
    assert worst["score"] == round((20 * 42) / 75, 2)  # weights rescaled over what the JD asks
    kafka = next(e for e in worst["evidence"] if e["skill"] == "Kafka")
    assert kafka["state"] == "missing" and not kafka["snippet"]  # "Ran a Kafka cluster" is not in the resume
    assert [e["skill"] for e in best["evidence"] if e["kind"] == "responsibility"] == ["Build payment services"]
    assert calls.count("Duties") == 1  # one reading of the JD for everyone
    one = (await client.get(f"/api/matches/{jd}/{best['candidateId']}", headers=h)).json()
    assert all(e["snippet"] in one["text"] for e in one["evidence"])
    job = (await client.get(f"/api/jds/{jd}", headers=h)).json()
    assert (job["evaluated"], job["shortlisted"]) == (2, 1) and "responsibilities" not in job


async def test_a_network_blip_is_retried_in_the_background(monkeypatch):
    tries = []

    async def post(payload):
        tries.append(1)
        if len(tries) == 1:
            raise httpx.ConnectError("blip")
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"judgments": []}'}}]})
    monkeypatch.setattr(settings, "openrouter_api_key", "k")
    monkeypatch.setattr(llm, "_post", post)
    assert (await llm.ask(scoring.Judged, "s", "d", busy_waits=(0,))).judgments == [] and len(tries) == 2


def test_must_haves_come_before_score():
    assert sorted([("Fail", 99), ("Pass", 10), ("Partial", 80)], key=lambda m: (matching.GROUP[m[0]], -m[1]))[0] == ("Pass", 10)


async def test_waits_for_activation_and_reranks_after_an_edit(client, monkeypatch):
    h, jd = await setup(client, status="Draft")
    fake_model(monkeypatch)
    await upload(client, h, jd, strong=STRONG)
    assert (await ranked(client, h, jd))["unranked"] == 1
    assert (await client.post(f"/api/matches/{jd}/run", headers=h)).status_code == 409
    await client.post(f"/api/jds/{jd}/status", json={"status": "Active"}, headers=h)
    await resumes.drain()
    assert len((await ranked(client, h, jd))["items"]) == 1
    await client.put(f"/api/jds/{jd}", json=JD | {"mandatory": ["Java", "Go"]}, headers=h)
    got = await ranked(client, h, jd)
    assert got["stale"] == 1
    assert (await client.post(f"/api/matches/{jd}/run", headers=h)).json() == {"queued": 1}
    await resumes.drain()
    got = await ranked(client, h, jd)
    assert (got["stale"], got["items"][0]["mandatory"]) == (0, "Partial")
    assert (await client.post(f"/api/matches/{jd}/run", headers=h)).json() == {"queued": 0}


async def test_a_failure_is_shown_and_can_be_run_again(client, monkeypatch):
    h, jd = await setup(client)
    fake_model(monkeypatch, fail_judging=True)
    await upload(client, h, jd, strong=STRONG)
    got = await ranked(client, h, jd)
    assert not got["items"] and "API key" in got["failed"][0]["error"]
    fake_model(monkeypatch)
    await client.post(f"/api/matches/{jd}/run", headers=h)
    await resumes.drain()
    assert len((await ranked(client, h, jd))["items"]) == 1


async def test_interrupted_ranking_resumes_and_old_records_are_reread(client, monkeypatch):
    h, jd = await setup(client, status="Draft")
    fake_model(monkeypatch)
    await upload(client, h, jd, strong=STRONG)
    await get_db().resumes.update_many({}, {"$set": {"matchStatus": "Scoring"}, "$unset": {"text": ""}})
    await matching.resume_pending()
    await resumes.drain()
    assert len((await ranked(client, h, jd))["items"]) == 1


async def test_another_company_cannot_see_or_run(client, monkeypatch):
    h, jd = await setup(client)
    fake_model(monkeypatch)
    await upload(client, h, jd, strong=STRONG)
    ref = (await ranked(client, h, jd))["items"][0]["candidateId"]
    other, _ = await setup(client, "B", "b@b.com")
    for call in (client.get(f"/api/matches/{jd}/{ref}", headers=other),):
        assert (await call).status_code == 404
    # B has its own JD with the same number: it must see none of A's candidates
    assert (await ranked(client, other, jd))["items"] == []


async def test_picking_top_resumes(client, monkeypatch):
    h, jd = await setup(client)
    fake_model(monkeypatch)
    await upload(client, h, jd, weak=WEAK, strong=STRONG)
    best = (await ranked(client, h, jd))["items"][0]["candidateId"]

    async def pick(ids, selected=True, headers=h, job=jd):
        return (await client.post(f"/api/matches/{job}/selection", json={"ids": ids, "selected": selected}, headers=headers)).json()

    assert await pick([best, "RES-99999"]) == {"updated": 1}
    assert [m["selected"] for m in (await ranked(client, h, jd))["items"]] == [True, False]
    other, _ = await setup(client, "B", "b@b.com")
    assert await pick([best], False, other) == {"updated": 0}
    second = (await client.post("/api/jds", json=JD, headers=h)).json()["id"]
    assert await pick([best], False, h, second) == {"updated": 0}  # belongs to the first job
    assert await pick([best], False) == {"updated": 1}
    assert not any(m["selected"] for m in (await ranked(client, h, jd))["items"])


async def test_reading_a_resume_again_scores_it_again(client, monkeypatch):
    h, jd = await setup(client)
    fake_model(monkeypatch)
    await upload(client, h, jd, strong=STRONG)
    first = (await ranked(client, h, jd))["items"][0]
    stored = await get_db().resumes.find_one({"ref": first["candidateId"]})
    await get_db().resumes.update_one({"_id": stored["_id"]}, {"$set": {"match.rankedAt": "old"}})
    assert (await client.post(f"/api/resumes/{first['candidateId']}/retry", headers=h)).status_code == 200
    await resumes.drain()
    assert (await get_db().resumes.find_one({"_id": stored["_id"]}))["match"]["rankedAt"] != "old"
