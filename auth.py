"""Password hashing and JWT issue/verify."""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

import config

ALGORITHM = "HS256"
# Hash compared against when the user does not exist, to keep timing similar.
_DUMMY_HASH = bcrypt.hashpw(b"dummy", bcrypt.gensalt()).decode()


class AuthError(Exception):
    pass


def _key(secret: str | None) -> str:
    key = secret or config.JWT_SECRET
    if not key:
        raise RuntimeError("JWT_SECRET이 설정되지 않았습니다 (.env 확인).")
    return key


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def create_user(conn, username: str, password: str, role: str, dept: str) -> None:
    conn.execute(
        "INSERT INTO users (username, password_hash, role, dept) VALUES (%s,%s,%s,%s) "
        "ON CONFLICT (username) DO UPDATE SET password_hash=EXCLUDED.password_hash, "
        "role=EXCLUDED.role, dept=EXCLUDED.dept",
        (username, hash_password(password), role, dept))
    conn.commit()


def authenticate(conn, username: str, password: str) -> dict | None:
    row = conn.execute(
        "SELECT password_hash, role, dept FROM users WHERE username = %s", (username,)).fetchone()
    stored = row[0] if row else _DUMMY_HASH
    try:
        ok = bcrypt.checkpw(password.encode(), stored.encode())
    except ValueError:
        ok = False
    if not row or not ok:
        return None
    return {"username": username, "role": row[1], "dept": row[2]}


def issue_token(user: dict, secret: str | None = None, ttl_minutes: int = 30) -> str:
    claims = {
        "sub": user["username"], "role": user["role"], "dept": user["dept"],
        "exp": datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes),
    }
    return jwt.encode(claims, _key(secret), algorithm=ALGORITHM)


def decode_token(token: str, secret: str | None = None) -> dict:
    try:
        return jwt.decode(token, _key(secret), algorithms=[ALGORITHM],
                          options={"require": ["exp", "sub"]})
    except jwt.PyJWTError as exc:
        raise AuthError(str(exc)) from exc
