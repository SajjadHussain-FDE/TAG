"""Role -> capabilities. Routes check capabilities, never role names, so a tenant-defined role can replace this map later."""

MANAGERS = ("tenant_admin", "manager")  # one role, "Manager" on screen; two stored names, so old records need no migration

CAPS = {
    "tenant_admin": {"org.manage"},
    "manager": {"org.manage"},
    "recruiter": set(),
}


def can(role: str, cap: str) -> bool:
    return cap in CAPS.get(role, ())
