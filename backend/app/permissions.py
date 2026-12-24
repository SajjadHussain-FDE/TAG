"""Role -> capabilities. Routes check capabilities, never role names, so a tenant-defined role can replace this map later."""

CAPS = {
    "tenant_admin": {"org.manage"},
    "manager": set(),
    "recruiter": set(),
}


def can(role: str, cap: str) -> bool:
    return cap in CAPS.get(role, ())
