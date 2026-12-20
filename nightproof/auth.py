"""Sign-in for road offices: hashed passwords, signed session cookies, and one scope per office.

Reading the map needs no account. Changing anything does, and an office can only change its own items.
Drivers and citizens never sign in: Drive sends only a position, and Report signs each photo with a key
made on the phone.

Accounts live in config/users.json (scripts/add_user.py adds one). The demo accounts in that file have a
published password, so delete them before a real deployment.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from . import config

USERS_FILE = config.ROOT / "config" / "users.json"
COOKIE = "np_session"
SESSION_S = 12 * 3600                      # one shift
ITERATIONS = 200_000
MAX_FAILS, FAIL_WINDOW_S = 8, 300          # per username and address

# Without NIGHTPROOF_SECRET, sessions end when the server restarts.
_SECRET = (os.environ.get("NIGHTPROOF_SECRET") or secrets.token_hex(32)).encode()
_fails: dict[str, list[float]] = {}


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    return f"{salt}${hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), ITERATIONS).hex()}"


def load_users() -> dict[str, dict]:
    if not USERS_FILE.exists():
        return {}
    return {u["username"]: u for u in json.loads(USERS_FILE.read_text(encoding="utf-8"))["users"]}


def demo_logins() -> dict | None:
    """The published demo accounts, for the sign-in page of a server that holds only demo data."""
    data = json.loads(USERS_FILE.read_text(encoding="utf-8")) if USERS_FILE.exists() else {}
    return {"password": data["demo_password"], "users": [public(u) for u in data["users"]]} if data.get("demo_password") else None


def public(user: dict) -> dict:
    return {k: user[k] for k in ("username", "name", "org", "role", "route") if user.get(k)}


def check_login(username: str, password: str, address: str = "") -> dict | None:
    """The user, or None. Raises PermissionError after too many wrong tries."""
    key, now = f"{username}|{address}", time.time()
    _fails[key] = [t for t in _fails.get(key, []) if now - t < FAIL_WINDOW_S]
    if len(_fails[key]) >= MAX_FAILS:
        raise PermissionError("Too many wrong tries. Wait five minutes.")
    user = load_users().get(username.strip().lower())
    stored = user["password"] if user else hash_password("x", "00" * 16)      # same work for unknown names
    ok = hmac.compare_digest(hash_password(password, stored.split("$")[0]), stored) and user is not None
    if ok:
        _fails.pop(key, None)
        return user
    _fails[key].append(now)
    return None


def _sign(body: str) -> str:
    return hmac.new(_SECRET, body.encode(), hashlib.sha256).hexdigest()


def make_session(username: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"u": username, "exp": int(time.time()) + SESSION_S}).encode()).decode()
    return f"{body}.{_sign(body)}"


def read_session(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(sig, _sign(body)):
        return None
    data = json.loads(base64.urlsafe_b64decode(body))
    return load_users().get(data["u"]) if data["exp"] > time.time() else None


def can_act(user: dict, hazard: dict) -> bool:
    """state: everything. owner: hazards whose owner matches. patrol: urgent ones. rto: vehicles with bad tape."""
    role, owner = user["role"], hazard.get("owner") or {}
    if role == "state":
        return True
    if role == "owner":
        return user["match"].lower() in owner.get("primary", "").lower()
    if role == "patrol":
        return bool(owner.get("urgent")) or hazard["kind"] in ("dark_vehicle", "obstruction")
    if role == "rto":
        return hazard["kind"] == "tape_fail"
    return False
