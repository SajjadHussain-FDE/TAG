"""Role -> capabilities. Routes and access.py check capabilities, never role names, so a tenant-defined role can replace this map later."""

CAPS = {
    "tenant_admin": {"org.manage", "scope.reports", "candidates.assign", "jobs.manage", "workload.view", "automation.manage", "templates.manage"},
    "manager": {"scope.reports", "candidates.assign", "jobs.manage", "workload.view", "templates.manage"},
    "recruiter": set(),
}


def can(role: str, cap: str) -> bool:
    return cap in CAPS.get(role, ())
