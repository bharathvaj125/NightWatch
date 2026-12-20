"""Add or replace an office account in config/users.json.

    python scripts/add_user.py nhai-salem --name "NHAI PIU Salem" --org "NH-44 Salem" --role owner --match Salem
"""
import argparse
import getpass
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nightproof import auth

p = argparse.ArgumentParser()
p.add_argument("username")
p.add_argument("--name", required=True)
p.add_argument("--org", default="")
p.add_argument("--role", required=True, choices=["state", "owner", "patrol", "rto"])
p.add_argument("--match", default="", help="role owner: text that appears in the owner name of its hazards")
p.add_argument("--route", default="", help="road opened after sign-in")
a = p.parse_args()
if a.role == "owner" and not a.match:
    p.error("--match is needed for role owner")
pw = getpass.getpass("Password (10 characters or more): ")
if len(pw) < 10:
    sys.exit("Too short.")
users = auth.load_users()
users[a.username.lower()] = {"username": a.username.lower(), "name": a.name, "org": a.org, "role": a.role, "match": a.match,
                             "route": a.route, "password": auth.hash_password(pw)}
old = json.loads(auth.USERS_FILE.read_text(encoding="utf-8")) if auth.USERS_FILE.exists() else {}
auth.USERS_FILE.write_text(json.dumps({**old, "users": list(users.values())}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("saved", a.username.lower())
