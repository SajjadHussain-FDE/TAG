import io
import json
import re
import zipfile
from collections import Counter

import docx
import httpx
import pytest

from app import formatting, llm, profile, profile_docx, resumes
from app.config import settings
from app.textio import docx_text, norm
from tests.test_matching import setup

RESUME = """ASHA VERMA
Email: asha@mail.com | Phone: 9848012345 | Hyderabad
Senior Java Developer
PROFESSIONAL SUMMARY
Java developer with 9 years of experiance in payment systems and Kafka.
KEY SKILLS
Java | Kafka | Spring Boot
Work Experience
Developer | Acme | Jan 2019 - Present | Pune
• Supported the payments platfrom used by 40 banks.
Key Achievements:
• Reduced release time from 5 days to 1 day using Jenkins.
Associate
Globex Ltd
Jan 2015 - Dec 2018
• Was responsible for fixing production defects in the billing service.
AWARDS
Star performer award for the year 2020 from the delivery team.
EDUCATION
B.Tech (CSE) - JNTU | 2011 - 2015
Page 1 of 2"""

POLISHED = {
    "Java developer with 9 years of experiance in payment systems and Kafka.": "Java developer with 9 years of experience in payment systems and Kafka.",
    "Supported the payments platfrom used by 40 banks.": "Led the payments platform used by 40 banks.",  # a promotion: refused
    "Was responsible for fixing production defects in the billing service.": "Responsible for fixing production defects in the billing service.",
    "Reduced release time from 5 days to 1 day using Jenkins.": "Reduced release time from 5 days to 1 day using Jenkins and Docker.",
}


@pytest.fixture(autouse=True)
def key_set(monkeypatch):
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")


@pytest.mark.parametrize("original,new", [
    ("Supported the CyberArk rollout for 3 banks.", "Implemented the CyberArk rollout for 3 banks."),  # stronger role
    ("Designed the identity platform for retail customers.", "Supported the identity platform for retail customers."),
    ("Led the audit of access rights for 3 banks.", "Handled the audit of access rights for 3 banks."),
    ("Configured single sign-on for the sales portal.", "Reviewed single sign-on for the sales portal."),
    ("Supported the CyberArk rollout for 3 banks.", "Handled the CyberArk rollout for 3 banks."),  # "supported" gone
    ("Built reports for the finance team in Excel.", "Built reports for the finance team in Excel and Tableau."),  # new tool
    ("Built reports for the finance team in Excel.", "Built reports for the finance team in excel and kubernetes clusters daily."),
    ("Cut costs by 10% across two regions.", "Cut costs by 15% across two regions."),
    ("Cut costs by 10% across two regions.", "Cut costs by 10% across regions."),
    ("Ran testing, deployment and monitoring of the platform.", "Ran deployment of the platform."),
    ("Did not handle any payments data directly.", "Did handle any payments data directly."),
    ("Wrote services in Java for the team.", "Wrote services in Java for the team, successfully."),
])
def test_rewrites_that_change_facts_are_refused(original, new):
    assert not profile.safe_rewrite(original, new)


@pytest.mark.parametrize("original,new", [
    ("Java developer with 9 years of experiance in payment systems.", "Java developer with 9 years of experience in payment systems."),
    ("Was responsible for managing the release calendar of 4 teams.", "Responsible for managing the release calendar of 4 teams."),
    ("managed incident , problem and change process for SailPoint.", "Managed incident, problem and change processes for SailPoint."),
])
def test_clean_ups_are_accepted(original, new):
    assert profile.safe_rewrite(original, new)


def words(text):
    return Counter(re.findall(r"[a-z0-9]+", norm(text)))


def test_every_line_is_kept_and_put_under_the_right_heading():
    lines, left = profile.lines_of(RESUME.replace("asha@mail.com", "[EMAIL]").replace("9848012345", "[PHONE]"), wrapped=False)
    known, unknown = profile.headings_of(lines, "Asha Verma")
    assert not unknown  # AWARDS is a known "other" section
    blocks, replaced = profile.blocks_of(lines, known, "Asha Verma")
    where = {b["original"]: (b["section"], b["kind"]) for b in blocks}
    assert where["Key Achievements:"] == ("experience", "sub")  # stays with its job
    assert where["Associate"] == where["Globex Ltd"] == where["Jan 2015 - Dec 2018"] == ("experience", "job")
    assert where["Reduced release time from 5 days to 1 day using Jenkins."] == ("experience", "bullet")
    assert where["B.Tech (CSE) - JNTU | 2011 - 2015"][0] == "education"
    assert where["Star performer award for the year 2020 from the delivery team."][0] == "other"
    assert left[-1] == "Page 1 of 2" and any("Hyderabad" in b["original"] for b in blocks)
    out = docx_text(profile_docx.build("Asha Verma", blocks))
    body = words(out)
    for line in lines:
        if line["text"] not in replaced:
            assert not words(line["text"]) - body, line["text"]  # nothing lost
    assert "asha@mail.com" not in out and "9848012345" not in out and "[" not in out
    assert out.index("PROFESSIONAL SUMMARY") < out.index("CORE COMPETENCIES") < out.index("PROFESSIONAL EXPERIENCE") < out.index("EDUCATION")
    assert docx.Document(io.BytesIO(profile_docx.build("Asha Verma", blocks))).paragraphs[0]._p.xpath(".//w:drawing")  # logo kept


def test_wrapped_pdf_lines_are_joined():
    lines, _ = profile.lines_of("• Designed the identity platform used by many thousands of\nstaff across three regions.\nEDUCATION", wrapped=True)
    assert [x["text"] for x in lines] == ["Designed the identity platform used by many thousands of staff across three regions.", "EDUCATION"]


def fake_model(monkeypatch):
    async def post(payload):
        kind = payload["response_format"]["json_schema"]["name"]
        document = payload["messages"][1]["content"].split("<document>\n")[1].split("\n</document>")[0]
        if kind == "Resume":
            answer = {"is_resume": True, "name": "Asha Verma", "headline": "", "current_employer": "", "location": "", "experience": [],
                      "summary": "", "skills": [{"term": "Java", "quote": "Java | Kafka | Spring Boot"}], "education": [], "projects": [],
                      "certifications": [], "stated_years": None, "stated_quote": ""}
        elif kind == "Lines":
            assert "@" not in document and "9848012345" not in document
            rows = [row.split(": ", 1) for row in document.splitlines()]
            answer = {"lines": [{"id": int(i), "text": POLISHED.get(t, t)} for i, t in rows]}
        elif kind == "Judged":
            answer = {"judgments": []}
        elif kind == "Duties":
            answer = {"responsibilities": []}
        else:
            answer = {"headings": []}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    monkeypatch.setattr(llm, "_post", post)


async def test_format_review_and_download(client, monkeypatch):
    from app import jobs

    h, jd = await setup(client)
    fake_model(monkeypatch)
    res = await client.put("/api/resumes", params={"jd": jd, "filename": "asha.txt"}, content=RESUME.encode(), headers=h)
    ref = res.json()["items"][0]["id"]
    await resumes.drain()

    assert (await client.get(f"/api/format/{jd}/{ref}/file", headers=h)).status_code == 404  # not selected yet
    assert (await client.post(f"/api/format/{jd}/run", headers=h)).json() == {"queued": 0}
    await client.post(f"/api/matches/{jd}/selection", json={"ids": [ref], "selected": True}, headers=h)
    assert (await client.post(f"/api/format/{jd}/run", headers=h)).json() == {"queued": 1}
    await jobs.drain()

    [item] = (await client.get(f"/api/format/{jd}", headers=h)).json()["items"]
    assert (item["status"], item["changes"]) == ("Done", 2), item
    assert (await client.post(f"/api/format/{jd}/run", headers=h)).json() == {"queued": 0}  # already current
    preview = (await client.get(f"/api/format/{jd}/{ref}", headers=h)).json()
    changed = [b for s in preview["sections"] for b in s["blocks"] if b["changed"]]
    assert [b["text"].split()[0] for b in changed] == ["Java", "Responsible"]  # the promotion and the new tool were refused

    async def text():
        got = await client.get(f"/api/format/{jd}/{ref}/file", headers=h)
        assert got.status_code == 200 and "attachment" in got.headers["content-disposition"]
        return docx_text(got.content)

    out = await text()
    assert "experience in payment" in out and "Supported the payments platfrom" in out and "Docker" not in out
    assert "asha@mail.com" not in out and "9848012345" not in out
    await client.patch(f"/api/format/{jd}/{ref}", json={"undo": [changed[0]["id"]]}, headers=h)
    assert "experiance" in await text()

    got = await client.get(f"/api/format/{jd}/files", headers=h)
    assert zipfile.ZipFile(io.BytesIO(got.content)).namelist() == [item["fileName"]]

    other, _ = await setup(client, "B", "b@b.com")
    assert (await client.get(f"/api/format/{jd}/files", headers=other)).status_code in (404, 409)  # nothing of ours
    assert (await client.get(f"/api/format/{jd}/{ref}/file", headers=other)).status_code == 404
    await client.post(f"/api/resumes/{ref}/retry", headers=h)  # read again: the old file no longer counts
    await resumes.drain()
    assert (await client.get(f"/api/format/{jd}", headers=h)).json()["items"][0]["status"] == ""


def test_publications_after_the_last_job_are_their_own_section():
    lines, _ = profile.lines_of("Experience\nDev | Acme | Jan 2019 - Present\nBuilt the billing service for the company.\nKey Achievements:\n"
                                "Cut costs.\nPublications\nWrote about testing.\nEducation\nB.Sc", wrapped=False)
    blocks, _ = profile.blocks_of(lines, profile.headings_of(lines, "Asha")[0], "Asha")
    where = {b["original"]: b["section"] for b in blocks}
    assert where["Cut costs."] == "experience" and where["Wrote about testing."] == "other"


@pytest.mark.parametrize("before,after", [
    ("Used Okta,Ping and SAML , daily .", "Used Okta, Ping and SAML, daily."),
    ("Built .NET and Node.js services for 1,000 users ( 3 teams ).", "Built .NET and Node.js services for 1,000 users (3 teams)."),
])
def test_tidying_changes_spacing_only(before, after):
    assert profile.tidy(before) == after


@pytest.mark.parametrize("answers_on", [2, 9])  # the second time of asking, or never
async def test_unanswered_sentences_are_asked_again_and_counted(monkeypatch, answers_on):
    calls = []

    async def ask(answer, system, document, **kw):
        calls.append(document)
        ids = [int(row.split(":")[0]) for row in document.splitlines()]
        return profile.Lines(lines=[profile.Line(id=i, text="Fixed the billing service for the company.")
                                    for i in ids if i != 1 or len(calls) >= answers_on])

    monkeypatch.setattr(llm, "ask", ask)
    blocks = [{"id": i, "section": "experience", "kind": "bullet", "original": "Fixed the billing servise for the company.",
               "text": "Fixed the billing servise for the company."} for i in (0, 1)]
    assert await formatting._polish(blocks) == (0 if answers_on == 2 else 1)
    assert len(calls) == 2 and blocks[0]["text"].split()[3] == "service"
