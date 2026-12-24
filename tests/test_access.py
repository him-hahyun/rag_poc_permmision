import pytest

import access
import auth

SECRET = "test-secret-test-secret-test-secret-32b"


def _tok(role="member", dept="hr", user="alice"):
    return auth.issue_token({"username": user, "role": role, "dept": dept}, SECRET)


def test_context_from_valid_token():
    ctx = access.context_from_token(_tok(), SECRET)
    assert (ctx.username, ctx.role, ctx.dept, ctx.rank) == ("alice", "member", "hr", 1)
    assert access.context_from_token(_tok("admin"), SECRET).rank == 2


def test_unknown_role_rejected():
    with pytest.raises(auth.AuthError):
        access.context_from_token(_tok(role="superadmin"), SECRET)


def test_unknown_dept_rejected():
    with pytest.raises(auth.AuthError):
        access.context_from_token(_tok(dept="finance"), SECRET)


def test_invalid_token_rejected():
    with pytest.raises(auth.AuthError):
        access.context_from_token("garbage", SECRET)
