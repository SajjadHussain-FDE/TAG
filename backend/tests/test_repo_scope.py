"""The isolation seam itself: every repo call is tenant-scoped, and fails closed with no tenant."""
import pytest

from app import repo, tenancy
from app.db import new_id, ref_of
from app.tenants import create_tenant


@pytest.fixture
async def ab():
    a, b = (await create_tenant("A"))["_id"], (await create_tenant("B"))["_id"]
    for t, name in ((a, "alice"), (b, "bob")):
        with repo.tenant_context(t):
            await repo.insert("candidates", {"_id": await new_id("c"), "name": name, "status": "applied"})
    return a, b


async def test_no_context_fails_closed(ab):
    for call in (
        repo.find("candidates"),
        repo.find_one("candidates", {}),
        repo.get("candidates", "x"),
        repo.count("candidates"),
        repo.update("candidates", {}, {"status": "x"}),
        repo.find_one_and_update("candidates", {}, {"status": "x"}),
        repo.insert("candidates", {"_id": "z"}),
        new_id("c"),
    ):
        with pytest.raises(tenancy.NoTenantContext):
            await call


async def test_reads_and_writes_never_cross_tenants(ab):
    a, b = ab
    with repo.tenant_context(a):
        assert [c["name"] for c in await repo.find("candidates")] == ["alice"]
        assert await repo.count("candidates") == 1
        b_id = f"{b}-c1"
        assert await repo.get("candidates", b_id) is None
        assert await repo.update("candidates", {"_id": b_id}, {"status": "hacked"}) == 0
        assert await repo.find_one_and_update("candidates", {"_id": b_id}, {"status": "hacked"}) is None
        assert await repo.delete("candidates", {"_id": b_id}) == 0
        # a caller-supplied tenant_id is overridden by the context's, so it can't reach B's rows
        assert {c["tenant_id"] for c in await repo.find("candidates", {"tenant_id": b})} == {a}
    with repo.tenant_context(b):
        assert (await repo.get("candidates", b_id))["status"] == "applied"


async def test_insert_stamps_tenant_and_ignores_supplied(ab):
    a, b = ab
    with repo.tenant_context(a):
        await repo.insert("documents", {"_id": "d-x", "tenant_id": b, "name": "Resume"})
    with repo.tenant_context(b):
        assert await repo.get("documents", "d-x") is None
    with repo.tenant_context(a):
        assert (await repo.get("documents", "d-x"))["tenant_id"] == a


async def test_counters_and_refs_are_per_tenant(ab):
    a, b = ab
    with repo.tenant_context(a):
        c2 = await new_id("c")
    with repo.tenant_context(b):
        assert ref_of(await new_id("c")) == "c2" == ref_of(c2)  # both tenants are on their 2nd candidate
        assert (await repo.get("candidates", f"{b}-c1"))["ref"] == "c1"
    assert c2 == f"{a}-c2"


async def test_platform_insert_must_name_tenant(ab):
    a, _ = ab
    with repo.platform():
        with pytest.raises(tenancy.NoTenantContext):
            await repo.insert("documents", {"_id": "d-y"})
        await repo.insert("documents", {"_id": "d-y", "tenant_id": a})
        assert await repo.count("documents") == 1  # platform sees across tenants


async def test_explicit_tenant_wins_inside_platform(ab):
    """Regression: the CLIs run everything inside platform(); a tenant_context nested in it must still scope and stamp."""
    a, _ = ab
    with repo.platform():
        assert await repo.count("candidates") == 2  # platform alone is unscoped
        with repo.tenant_context(a):
            assert [c["name"] for c in await repo.find("candidates")] == ["alice"]
            await repo.insert("documents", {"_id": "d-z", "name": "R"})
            assert (await repo.get("documents", "d-z"))["tenant_id"] == a
        assert await repo.count("candidates") == 2  # and platform is unscoped again afterwards


async def test_global_collections_need_no_tenant():
    await create_tenant("G")
    assert [t["name"] for t in await repo.find("tenants")] == ["G"]


async def test_indexes_build_on_fresh_db():
    await repo.ensure_indexes()
    await repo.ensure_indexes()  # idempotent


async def test_aggregate_and_update_many_are_tenant_scoped(ab):
    a, b = ab
    with repo.tenant_context(a):
        assert await repo.aggregate("candidates", [{"$group": {"_id": "$status", "n": {"$sum": 1}}}]) == [{"_id": "applied", "n": 1}]  # only A's row
        assert await repo.update_many("candidates", {}, {"status": "x"}) == 1  # B's row is not matched
    with repo.tenant_context(b):
        assert (await repo.find("candidates"))[0]["status"] == "applied"
    for call in (repo.aggregate("candidates", []), repo.update_many("candidates", {}, {"status": "x"})):
        with pytest.raises(tenancy.NoTenantContext):
            await call
