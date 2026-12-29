from app import repo
from app.db import now
from tests.helpers import add_user, login, make_tenant


async def repo_update(team, ref, fields):
    with repo.tenant_context(team):
        await repo.update("resumes", {"ref": ref}, fields)


async def test_tracker_fills_from_the_resume_and_keeps_what_is_typed(client):
    team, rival = await make_tenant("A"), await make_tenant("B")
    await add_user(team, "r@a.com")
    await add_user(rival, "r@b.com")
    h, other = await login(client, "r@a.com"), await login(client, "r@b.com")
    jd = (await client.post("/api/jds", json={"customer": "Acme", "title": "TPM"}, headers=h)).json()["id"]
    with repo.tenant_context(team):
        for ref, score, selected in (("RES-1", 60, True), ("RES-2", 90, True), ("RES-3", 99, False)):
            await repo.insert("resumes", {"_id": f"{team}-{ref}", "ref": ref, "jd": jd, "status": "Parsed", "selected": selected,
                                          "match": {"score": score}, "fileHash": ref, "name": ref, "email": f"{ref}@x.com",
                                          "phone": "99", "role": "Program Lead", "experience": 14.5, "uploadedAt": now()})

    async def stage():
        return (await client.get(f"/api/jds/{jd}", headers=h)).json()["stage"]
    assert await stage() == "Ranked"
    await repo_update(team, "RES-2", {"formatStatus": "Done"})
    assert await stage() == "Formatted"
    await client.post(f"/api/jds/{jd}/status", json={"status": "Closed"}, headers=h)
    assert await stage() == "Closed"
    assert (await client.get("/api/jds", params={"status": "open"}, headers=h)).json()["total"] == 0

    url = f"/api/tracker/{jd}"
    got = (await client.get(url, headers=h)).json()["items"]
    assert [r["candidateId"] for r in got] == ["RES-2", "RES-1"]  # selected only, best first
    assert (got[0]["role"], got[0]["totalExp"], got[0]["phone"], got[0]["ctc"]) == ("Program Lead", "14.06 Yrs", "99", "")

    await client.patch(f"{url}/RES-2", json={"ctc": "28 LPA", "phone": ""}, headers=h)
    await client.patch(f"{url}/RES-2", json={"ectc": "32 LPA"}, headers=h)
    row = (await client.get(url, headers=h)).json()["items"][0]
    assert (row["ctc"], row["ectc"], row["phone"], row["email"]) == ("28 LPA", "32 LPA", "", "RES-2@x.com")

    assert (await client.patch(f"{url}/RES-2", json={"salary": "1"}, headers=h)).status_code == 422
    assert (await client.patch(f"{url}/RES-3", json={"ctc": "1"}, headers=h)).status_code == 404  # not selected
    assert (await client.get(url, headers=other)).status_code == 404
    assert (await client.patch(f"{url}/RES-2", json={"ctc": "1"}, headers=other)).status_code == 404
