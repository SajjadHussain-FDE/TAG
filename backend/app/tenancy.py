"""Who is asking: the current tenant/actor, carried in contextvars (so it follows the request into
LangGraph tool calls). Set ONLY by repo.tenant_context() / repo.platform(), never from client input."""
from contextvars import ContextVar

current_tenant: ContextVar[str | None] = ContextVar("current_tenant", default=None)
current_actor: ContextVar[str | None] = ContextVar("current_actor", default=None)
current_member: ContextVar[tuple[str, str] | None] = ContextVar("current_member", default=None)  # (membership_id, role)
platform_mode: ContextVar[bool] = ContextVar("platform_mode", default=False)


class NoTenantContext(RuntimeError):
    """A tenant-owned collection was touched with no tenant set. Fail closed instead of returning all tenants' rows."""


def require_tenant() -> str:
    t = current_tenant.get()
    if not t:
        raise NoTenantContext("no tenant in context")
    return t
