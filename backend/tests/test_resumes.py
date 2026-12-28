import io
import json
import zipfile

import httpx
import pytest
from fastapi import HTTPException

from app import llm, repo, resume_parse, resumes
from app.config import settings
from tests.helpers import add_user, login, make_tenant

CV = """Asha Verma
asha.verma@example.com | +91 98480 12345 | linkedin.com/in/asha-verma
Senior Java Developer, Hyderabad
Total experience: 9 years
Skills: Java, springboot, k8s
XYZ Ltd, Senior Java Developer, May 2022 - Present
- Built Spring Boot services.
ABC Tech, Java Developer, Jan 2020 - Jun 2022
B.Tech, JNTU, 2018 - 2019"""


def job(employer, title, start, end, quote, achievements=()):
    return {"employer": employer, "title": title, "start": start, "end": end, "quote": quote, "achievements": list(achievements)}


ANSWER = {
    "is_resume": True, "name": "Asha Verma", "headline": "Senior Java Developer", "current_employer": "XYZ Ltd", "location": "Hyderabad", "summary": "",
    "skills": [{"term": t, "quote": "Skills: Java, springboot, k8s"} for t in ("Java", "springboot", "k8s", "Kafka")],
    "experience": [
        job("ABC Tech", "Java Developer", "2020-01", "2022-06", "ABC Tech, Java Developer, Jan 2020 - Jun 2022"),
        job("XYZ Ltd", "Senior Java Developer", "2022-05", "present", "XYZ Ltd, Senior Java Developer, May 2022 - Present",
            ["Built Spring Boot services.", "Cut costs by 40%."]),
        job("Invented Corp", "CTO", "2015-01", "2019-01", "Invented Corp, CTO"),
    ],
    "education": [{"degree": "B.Tech", "institution": "JNTU", "year": "2019", "quote": "B.Tech, JNTU, 2018 - 2019"}],
    "projects": [], "certifications": [], "stated_years": 9, "stated_quote": "Total experience: 9 years",
}


def fake_model(monkeypatch, content=ANSWER, status=200):
    sent = []

    async def post(payload):
        sent.append(payload["messages"][1]["content"])
        return httpx.Response(status, json={"choices": [{"message": {"content": json.dumps(content)}}]})
    monkeypatch.setattr(settings, "openrouter_api_key", "k")
    monkeypatch.setattr(llm, "_post", post)
    return sent


async def setup(client, tenant="A", email="r@a.com"):
    await add_user(await make_tenant(tenant), email)
    h = await login(client, email)
    jd = (await client.post("/api/jds", json={"customer": "ABC", "title": "Java Dev"}, headers=h)).json()["id"]
    return h, jd


async def put(client, h, jd, name="asha.txt", body=CV.encode(), source="Other"):
    return await client.put("/api/resumes", params={"jd": jd, "filename": name, "source": source}, content=body, headers=h)


async def one(client, h, ref):
    return (await client.get(f"/api/resumes/{ref}", headers=h)).json()


def zipped(**entries) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, body in entries.items():
            z.writestr(name.replace("__", "."), body)
    return buf.getvalue()


def test_masking_hides_contacts_but_keeps_dates():
    masked, found = resume_parse.mask(CV + "\n01.2018 - 03.2020, (040) 2345-6789, https://github.com/asha")
    assert found["email"] == ["asha.verma@example.com"] and found["phone"] == ["+91 98480 12345", "(040) 2345-6789"]
    assert len(found["link"]) == 2
    assert "01.2018 - 03.2020" in masked and "2018 - 2019" in masked and "Jan 2020 - Jun 2022" in masked
    assert "@example" not in masked and "98480" not in masked and "linkedin" not in masked


@pytest.mark.parametrize("line", [
    "9848012345/9848012346", "98480 12345  98480 12346", "98480 12345 - 98480 12346", "+91 98480 12345 / +91 98480 12346",
    "98480 12345 2018 - 2022",
])
def test_masking_numbers_written_together(line):
    masked, found = resume_parse.mask(line + "\n01/2018 - 03/2020")
    assert "98480" not in masked and "12346" not in masked and "01/2018 - 03/2020" in masked
    assert all(10 <= sum(c.isdigit() for c in n) <= 12 for n in found["phone"]) and found["phone"]
    assert ("2018 - 2022" in masked) == ("2018 - 2022" in line)


async def test_upload_parses_and_keeps_only_what_the_resume_says(client, monkeypatch):
    h, jd = await setup(client)
    sent = fake_model(monkeypatch)
    r = (await put(client, h, jd)).json()
    assert r["items"][0]["status"] == "Uploaded" and r["items"][0]["jdTitle"] == "Java Dev"
    await resumes.drain()
    assert "98480" not in sent[0] and "example.com" not in sent[0]
    c = await one(client, h, r["items"][0]["id"])
    assert (c["status"], c["name"], c["email"], c["employer"]) == ("Parsed", "Asha Verma", "asha.verma@example.com", "XYZ Ltd")
    assert c["skills"] == ["Java", "Spring Boot", "Kubernetes"]  # aliases; "Kafka" is not in the resume
    assert [j["employer"] for j in c["profile"]["experience"]] == ["XYZ Ltd", "ABC Tech"]  # invented job dropped
    assert c["profile"]["experience"][0]["achievements"] == ["Built Spring Boot services."]
    assert c["profile"]["calculatedYears"] == c["experience"] > 6  # from the dates, not the stated 9
    assert (await client.get(f"/api/resumes/{c['id']}/file", headers=h)).content == CV.encode()


def test_overlapping_jobs_count_once_and_are_flagged():
    assert resume_parse.years_of([(0, 24), (12, 36)]) == 3.0
    x = resume_parse.Resume.model_validate(ANSWER | {"experience": [
        job("XYZ Ltd", "", "2021-01", "2022-12", "XYZ Ltd, Senior Java Developer, May 2022 - Present"),
        job("ABC Tech", "", "2020-01", "2022-06", "ABC Tech, Java Developer, Jan 2020 - Jun 2022")]})
    out = resume_parse.build(x, CV + " 2021", "f")
    assert out["experience"] == 3.0
    assert any("overlap" in w for w in out["warnings"]) and any("says 9 years" in w for w in out["warnings"])


async def test_same_file_is_skipped_and_same_person_is_flagged(client, monkeypatch):
    h, jd = await setup(client)
    fake_model(monkeypatch)
    r = (await put(client, h, jd, "batch.zip", zipped(a__txt=CV, b__txt=CV, c__txt=CV + "\nupdated", photo__png=b"x", old__doc=b"x"))).json()
    assert [i["fileName"] for i in r["items"]] == ["a.txt", "c.txt", "old.doc"]
    assert {s["name"] for s in r["skipped"]} == {"b.txt", "photo.png"}
    await resumes.drain()
    a, c, old = [await one(client, h, i["id"]) for i in r["items"]]
    assert a["status"] == c["status"] == "Parsed"
    assert any(c["id"] in w for w in a["warnings"])
    assert old["status"] == "Failed" and "DOCX or PDF" in old["error"]
    assert (await put(client, h, jd)).json()["items"] == []


async def test_spreadsheet_rows_become_candidates(client, monkeypatch):
    h, jd = await setup(client)
    sent = fake_model(monkeypatch)
    csv = b"Name,Email,Skills\nAsha Verma,asha@example.com,Java\n,,\nRavi K,ravi@example.com,Python\n"
    r = (await put(client, h, jd, "naukri.csv", csv, "Naukri upload")).json()
    assert len(r["items"]) == 2
    await resumes.drain()
    assert all("Skills: " in s and "@example.com" not in s for s in sent)


def test_oversized_zip_is_refused(monkeypatch):
    monkeypatch.setattr(resumes, "MAX_BATCH", 1)
    with pytest.raises(HTTPException) as e:
        resumes.unzip(zipped(a__txt="x", b__txt="y"))
    assert e.value.status_code == 422


async def test_failures_retry_and_a_correction_survives(client, monkeypatch):
    h, jd = await setup(client)
    fake_model(monkeypatch, status=401)
    ref = (await put(client, h, jd)).json()["items"][0]["id"]
    await resumes.drain()
    assert (await one(client, h, ref))["status"] == "Failed"
    await client.patch(f"/api/resumes/{ref}", json={"name": "Asha V", "email": "a@new.com"}, headers=h)
    fake_model(monkeypatch)
    assert (await client.post(f"/api/resumes/{ref}/retry", headers=h)).status_code == 200
    await resumes.drain()
    c = await one(client, h, ref)
    assert (c["status"], c["name"], c["email"], c["phone"]) == ("Parsed", "Asha V", "a@new.com", "+91 98480 12345")
    assert (await client.post(f"/api/resumes/{ref}/retry", headers=h)).status_code == 200  # a parsed one can be read again
    await resumes.drain()


async def test_interrupted_parsing_resumes_after_restart(client, monkeypatch):
    h, jd = await setup(client)
    fake_model(monkeypatch)
    monkeypatch.setattr(resumes, "enqueue", lambda *a: None)  # the process died before parsing
    ref = (await put(client, h, jd)).json()["items"][0]["id"]
    monkeypatch.undo()
    fake_model(monkeypatch)
    await resumes.resume_pending()
    await resumes.drain()
    assert (await one(client, h, ref))["status"] == "Parsed"


async def test_another_company_sees_nothing(client, monkeypatch):
    h, jd = await setup(client)
    fake_model(monkeypatch)
    ref = (await put(client, h, jd)).json()["items"][0]["id"]
    await resumes.drain()
    other, _ = await setup(client, "B", "b@b.com")
    for call in (client.get(f"/api/resumes/{ref}", headers=other), client.get(f"/api/resumes/{ref}/file", headers=other),
                 client.post(f"/api/resumes/{ref}/retry", headers=other),
                 client.patch(f"/api/resumes/{ref}", json={"name": "x"}, headers=other)):
        assert (await call).status_code == 404
    assert (await client.get("/api/resumes", headers=other)).json()["total"] == 0
    with repo.tenant_context("nobody"):
        assert await repo.count("resumes") == 0


@pytest.mark.parametrize("layout", ["pipes", "stacked"])
@pytest.mark.parametrize("kept", [0, 2])  # the AI returns only the newest job, or only the oldest
def test_jobs_the_ai_skipped_are_read_from_their_headings(layout, kept):
    heads = [("Manager", "GSPANN", "Aug 2025 – Apr 2026"), ("Lead", "TCS", "Jan 2019 – Aug 2025"), ("Associate", "Techclarus", "Dec 2014 – Nov 2018")]
    body = "\n".join((f"{t} | {e} | {d} | Delhi" if layout == "pipes" else f"{t}\n{e}\n{d}") + "\nKey Achievements:\nRan a large identity programme for many teams."
                     for t, e, d in heads)
    text = f"Asha Verma\nPROFESSIONAL EXPERIENCE\n{body}\nEDUCATION\nB.Sc | Jun 2009 – Jul 2012"
    title, employer, dates = heads[kept]
    start, end = [("2025-08", "2026-04"), ("2019-01", "2025-08"), ("2014-12", "2018-11")][kept]
    one = resume_parse.Resume.model_validate(ANSWER | {"skills": [], "education": [], "stated_years": None,
                                                       "experience": [job(employer, title, start, end, dates)]})
    out = resume_parse.build(one, text, "f")
    assert [j["employer"] for j in out["profile"]["experience"]] == ["GSPANN", "TCS", "Techclarus"]
    assert out["experience"] > 11 and any("skipped by the AI" in w for w in out["warnings"])  # education years are not counted
