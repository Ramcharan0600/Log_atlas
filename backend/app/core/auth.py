"""Password hashing, signed login tokens and role checks (viewer < engineer < admin)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import SessionLocal, get_db
from app.models import Account
from app.services.audit import audit

RANK = {"viewer": 1, "engineer": 2, "admin": 3}
TOKEN_TTL = 12 * 3600
LOCAL_USERNAME = "local user"  # used while sign-in is off; the space makes it impossible to register or log in with this name


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split("$", 1)[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


def _sign(body: str) -> str:
    return hmac.new(get_settings().auth_key.encode(), body.encode(), hashlib.sha256).hexdigest()


def issue_token(account_id: int, ttl: int = TOKEN_TTL) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"uid": account_id, "exp": int(time.time()) + ttl}).encode()).decode()
    return f"{body}.{_sign(body)}"


def read_token(token: str) -> int | None:
    try:
        body, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(sig, _sign(body)):
            return None
        data = json.loads(base64.urlsafe_b64decode(body))
        return int(data["uid"]) if data["exp"] > time.time() else None
    except (ValueError, KeyError, TypeError):
        return None


def current_user(request: Request, db: Session = Depends(get_db)) -> Account:
    if not get_settings().auth_enabled:
        return db.scalar(select(Account).where(Account.username == LOCAL_USERNAME))
    header = request.headers.get("authorization", "")
    uid = read_token(header[7:]) if header.lower().startswith("bearer ") else None
    user = db.get(Account, uid) if uid else None  # role is read from the database on every request
    if not user:
        raise HTTPException(401, "Sign in to continue")
    return user


def check_role(user: Account, role: str, what: str = "this operation") -> None:
    if RANK[user.role] < RANK[role]:
        audit("authorization_denied", user.username, outcome="rejected", detail={"required_role": role, "role": user.role, "operation": what})
        raise HTTPException(403, f"The '{role}' role is required for {what}; your role is '{user.role}'")


def require(role: str):
    def dependency(request: Request, user: Account = Depends(current_user)) -> Account:
        check_role(user, role, f"{request.method} {request.url.path}")
        return user

    return dependency


def method_guard(request: Request, db: Session = Depends(get_db)) -> None:
    """For the analysis API: reading needs any signed-in user, changing anything needs an engineer."""
    if request.url.path.endswith("/health"):
        return
    user = current_user(request, db)
    check_role(user, "viewer" if request.method in ("GET", "HEAD") else "engineer", f"{request.method} {request.url.path}")
    request.state.user = user


def _ensure_admin(username: str, password: str) -> None:
    with SessionLocal() as db:
        if not db.scalar(select(Account).where(Account.username == username)):
            db.add(Account(username=username, password_hash=hash_password(password), role="admin"))
            db.commit()


def seed_accounts() -> None:
    st = get_settings()
    if st.admin_password:
        _ensure_admin(st.admin_username, st.admin_password)
    if not st.auth_enabled:
        _ensure_admin(LOCAL_USERNAME, secrets.token_hex(32))  # runs and budgets need an owning account
