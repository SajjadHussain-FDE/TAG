"""Platform administration from the command line. Run by an operator with database access.

Companies (tenants):
  python -m scripts.platform_admin create-tenant --name "Acme" --admin-email boss@acme.com [--admin-name "Boss"] [--demo]
  python -m scripts.platform_admin list-tenants
  python -m scripts.platform_admin suspend-tenant --id t1      # members can no longer sign in; data is kept
  python -m scripts.platform_admin resume-tenant --id t1
  python -m scripts.platform_admin reissue-invite --email boss@acme.com   # lost/mis-copied token; only for a still-pending invite

Platform operators (people who may use the platform dashboard). There is deliberately NO web path to create or reset one:
  python -m scripts.platform_admin create-operator --email you@yourco.com --name "You"   # prints a one-time enrolment link
  python -m scripts.platform_admin reset-operator --email you@yourco.com    # lost phone/password: re-enrol, ends all sessions
  python -m scripts.platform_admin disable-operator --email you@yourco.com
  python -m scripts.platform_admin list-operators
"""
import argparse
import asyncio
import sys

from app import operators, repo
from app.members import INVITE_DAYS
from app.ops import create_company, listing, reissue_invite, set_status


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-tenant")
    c.add_argument("--name", required=True)
    c.add_argument("--admin-email", required=True)
    c.add_argument("--admin-name", default="")
    c.add_argument("--demo", action="store_true", help="seed demo candidates")
    sub.add_parser("list-tenants")
    sub.add_parser("reissue-invite").add_argument("--email", required=True)
    for n in ("suspend-tenant", "resume-tenant"):
        sub.add_parser(n).add_argument("--id", required=True)
    o = sub.add_parser("create-operator")
    o.add_argument("--email", required=True)
    o.add_argument("--name", default="")
    for n in ("reset-operator", "disable-operator"):
        sub.add_parser(n).add_argument("--email", required=True)
    sub.add_parser("list-operators")
    a = p.parse_args(argv)
    try:
        with repo.platform():
            if a.cmd == "create-tenant":
                t, tok = asyncio.run(create_company(a.name, a.admin_email, a.admin_name, a.demo))
                print(f"created tenant {t['_id']} ({t['name']})")
                print(f"admin invite token (shown once; valid {INVITE_DAYS} days): {tok}")
                print("invite link path: /accept-invite?token=<token>")
            elif a.cmd == "list-tenants":
                for t in asyncio.run(listing())[0]:
                    print(f"{t['_id']:6} {t['status']:10} members={t['members']:<3} candidates={t['candidates']:<4} {t['name']}")
            elif a.cmd == "reissue-invite":
                print(f"invite token (shown once; valid {INVITE_DAYS} days): {asyncio.run(reissue_invite(a.email))}")
            elif a.cmd in ("create-operator", "reset-operator"):
                fn = operators.create_operator(a.email, a.name) if a.cmd == "create-operator" else operators.reset_operator(a.email)
                tok = asyncio.run(fn)
                print(f"enrolment token (shown once; valid {operators.ENROL_HOURS} hours): {tok}")
                print(f"enrolment link: {operators.enrol_url(tok)}")
            elif a.cmd == "disable-operator":
                asyncio.run(operators.disable_operator(a.email))
                print(f"{a.email}: disabled (sessions ended)")
            elif a.cmd == "list-operators":
                for op in asyncio.run(operators.list_operators()):
                    print(f"{op['_id']:6} {op['status']:9} last_login={op.get('last_login_at') or '-'} {op['email']}")
            else:
                asyncio.run(set_status(a.id, "suspended" if a.cmd == "suspend-tenant" else "active"))
                print(f"{a.id}: {'suspended' if a.cmd == 'suspend-tenant' else 'active'}")
    except ValueError as e:
        sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
