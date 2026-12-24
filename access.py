"""Token -> AccessContext. Only verified token claims are used."""
from dataclasses import dataclass

import auth

ROLES = {"member": 1, "admin": 2}
DEPTS = {"hr", "dev", "sales"}


@dataclass(frozen=True)
class AccessContext:
    username: str
    role: str
    dept: str

    @property
    def rank(self) -> int:
        return ROLES[self.role]


def context_from_token(token: str, secret: str | None = None) -> AccessContext:
    claims = auth.decode_token(token, secret)
    role, dept = claims.get("role"), claims.get("dept")
    if role not in ROLES or dept not in DEPTS:
        raise auth.AuthError("알 수 없는 역할 또는 부서입니다.")
    return AccessContext(username=claims["sub"], role=role, dept=dept)


def context_for_user(conn, token: str, secret: str | None = None) -> AccessContext:
    """Identify the user from the verified token, but take role/dept from the DB so that
    permission changes apply immediately and deleted users are rejected."""
    claims = auth.decode_token(token, secret)
    row = conn.execute("SELECT role, dept FROM users WHERE username = %s", (claims["sub"],)).fetchone()
    if row is None or row[0] not in ROLES or row[1] not in DEPTS:
        raise auth.AuthError("존재하지 않거나 유효하지 않은 사용자입니다.")
    return AccessContext(username=claims["sub"], role=row[0], dept=row[1])
