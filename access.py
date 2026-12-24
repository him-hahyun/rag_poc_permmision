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
