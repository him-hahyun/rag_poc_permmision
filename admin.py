"""Admin-only permission management (users and documents). Every function re-checks the actor."""
from access import DEPTS, ROLES, AccessContext

_RANK_TO_ROLE = {v: k for k, v in ROLES.items()}


def _require_admin(actor: AccessContext) -> None:
    if actor.role != "admin":
        raise PermissionError("관리자만 사용할 수 있습니다.")


def list_users(conn, actor: AccessContext) -> list[dict]:
    _require_admin(actor)
    rows = conn.execute("SELECT username, role, dept FROM users ORDER BY username").fetchall()
    return [{"username": u, "role": r, "dept": d} for u, r, d in rows]


def update_user(conn, actor: AccessContext, username: str, role: str, dept: str) -> None:
    _require_admin(actor)
    if role not in ROLES:
        raise ValueError(f"알 수 없는 역할: {role}")
    if dept not in DEPTS:
        raise ValueError(f"알 수 없는 부서: {dept}")
    if username == actor.username and role != "admin":
        raise ValueError("자기 자신의 관리자 권한은 내릴 수 없습니다.")
    cur = conn.execute("UPDATE users SET role=%s, dept=%s WHERE username=%s", (role, dept, username))
    if cur.rowcount == 0:
        conn.rollback()
        raise ValueError(f"없는 사용자: {username}")
    conn.commit()


def list_documents(conn, actor: AccessContext) -> list[dict]:
    _require_admin(actor)
    rows = conn.execute("SELECT id, title, dept, min_rank FROM documents ORDER BY id").fetchall()
    return [{"id": i, "title": t, "dept": d, "min_role": _RANK_TO_ROLE[m]} for i, t, d, m in rows]


def update_document(conn, actor: AccessContext, doc_id: int, dept: str | None, min_role: str) -> None:
    _require_admin(actor)
    if dept is not None and dept not in DEPTS:
        raise ValueError(f"알 수 없는 부서: {dept}")
    if min_role not in ROLES:
        raise ValueError(f"알 수 없는 역할: {min_role}")
    cur = conn.execute("UPDATE documents SET dept=%s, min_rank=%s WHERE id=%s",
                       (dept, ROLES[min_role], doc_id))
    if cur.rowcount == 0:
        conn.rollback()
        raise ValueError(f"없는 문서: {doc_id}")
    conn.commit()
