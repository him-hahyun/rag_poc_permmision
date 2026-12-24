import pytest

import access
import admin
import auth
import ingest
import rag
from access import AccessContext

SECRET = "test-secret-test-secret-test-secret-32b"
FAKE = lambda ts: [[1.0] + [0.0] * 1535 for _ in ts]  # noqa: E731
fake_q = lambda q: [1.0] + [0.0] * 1535  # noqa: E731

boss = AccessContext("boss", "admin", "hr")
alice = AccessContext("alice", "member", "hr")


@pytest.fixture
def users(conn):
    auth.create_user(conn, "boss", "pw", "admin", "hr")
    auth.create_user(conn, "alice", "pw", "member", "hr")
    return conn


def test_context_for_user_reads_current_role_from_db(users):
    token = auth.issue_token({"username": "alice", "role": "member", "dept": "hr"}, SECRET)
    assert access.context_for_user(users, token, SECRET) == alice
    admin.update_user(users, boss, "alice", "member", "dev")  # changed after token was issued
    ctx = access.context_for_user(users, token, SECRET)
    assert (ctx.role, ctx.dept) == ("member", "dev")


def test_token_claims_cannot_escalate_when_db_says_member(users):
    forged_claims = auth.issue_token({"username": "alice", "role": "admin", "dept": "hr"}, SECRET)
    assert access.context_for_user(users, forged_claims, SECRET).role == "member"


def test_deleted_user_token_rejected(users):
    token = auth.issue_token({"username": "ghost", "role": "member", "dept": "hr"}, SECRET)
    with pytest.raises(auth.AuthError):
        access.context_for_user(users, token, SECRET)


def test_admin_can_update_user(users):
    admin.update_user(users, boss, "alice", "admin", "sales")
    row = [u for u in admin.list_users(users, boss) if u["username"] == "alice"][0]
    assert (row["role"], row["dept"]) == ("admin", "sales")


def test_member_cannot_use_admin_functions(users):
    with pytest.raises(PermissionError):
        admin.update_user(users, alice, "alice", "admin", "hr")
    with pytest.raises(PermissionError):
        admin.list_users(users, alice)
    with pytest.raises(PermissionError):
        admin.update_document(users, alice, 1, None, "member")
    assert users.execute("select role from users where username='alice'").fetchone()[0] == "member"


def test_admin_cannot_demote_self(users):
    with pytest.raises(ValueError):
        admin.update_user(users, boss, "boss", "member", "hr")


def test_invalid_values_rejected(users):
    with pytest.raises(ValueError):
        admin.update_user(users, boss, "alice", "root", "hr")
    with pytest.raises(ValueError):
        admin.update_user(users, boss, "alice", "member", "finance")
    with pytest.raises(ValueError):
        admin.update_user(users, boss, "nobody", "member", "hr")


def test_document_permission_change_changes_search(users):
    doc_id = ingest.ingest_document(users, "HR 문서", "hr", "member", "휴가", embed=FAKE)
    titles = lambda ctx: {c.doc_title for c in rag.search(users, ctx, "q", k=5, embed=fake_q)}  # noqa: E731
    assert titles(alice) == {"HR 문서"}
    admin.update_document(users, boss, doc_id, "hr", "admin")       # now admin-only
    assert titles(alice) == set() and titles(boss) == {"HR 문서"}
    admin.update_document(users, boss, doc_id, None, "member")      # public
    assert titles(AccessContext("carol", "member", "sales")) == {"HR 문서"}
    admin.update_document(users, boss, doc_id, "dev", "member")     # dev only
    assert titles(alice) == set()


def test_update_document_validation(users):
    doc_id = ingest.ingest_document(users, "d", "hr", "member", "t", embed=FAKE)
    with pytest.raises(ValueError):
        admin.update_document(users, boss, doc_id, "finance", "member")
    with pytest.raises(ValueError):
        admin.update_document(users, boss, doc_id, "hr", "root")
    with pytest.raises(ValueError):
        admin.update_document(users, boss, 99999, "hr", "member")
