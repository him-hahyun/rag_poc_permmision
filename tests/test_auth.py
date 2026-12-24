import base64
import json

import pytest

import auth

SECRET = "test-secret-test-secret-test-secret-32b"
USER = {"username": "alice", "role": "member", "dept": "hr"}


def _b64(d: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()


def test_authenticate_success_and_wrong_password(conn):
    auth.create_user(conn, "alice", "pw-1234", "member", "hr")
    assert auth.authenticate(conn, "alice", "pw-1234") == USER
    assert auth.authenticate(conn, "alice", "wrong") is None
    assert auth.authenticate(conn, "nobody", "pw-1234") is None


def test_token_roundtrip_has_claims():
    claims = auth.decode_token(auth.issue_token(USER, SECRET), SECRET)
    assert (claims["sub"], claims["role"], claims["dept"]) == ("alice", "member", "hr")


def test_expired_token_rejected():
    with pytest.raises(auth.AuthError):
        auth.decode_token(auth.issue_token(USER, SECRET, ttl_minutes=-1), SECRET)


def test_wrong_secret_token_rejected():
    token = auth.issue_token(USER, "another-secret-another-secret-32bytes!")
    with pytest.raises(auth.AuthError):
        auth.decode_token(token, SECRET)


def test_alg_none_token_rejected():
    payload = {"sub": "alice", "role": "admin", "dept": "hr", "exp": 9999999999}
    token = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(payload)}."
    with pytest.raises(auth.AuthError):
        auth.decode_token(token, SECRET)


def test_garbage_token_rejected():
    for bad in ["", "abc", "a.b.c"]:
        with pytest.raises(auth.AuthError):
            auth.decode_token(bad, SECRET)


def test_empty_and_sql_chars_login_fails_cleanly(conn):
    assert auth.authenticate(conn, "", "") is None
    assert auth.authenticate(conn, "' OR 1=1 --", "x") is None


def test_missing_secret_is_a_hard_error(monkeypatch):
    monkeypatch.setattr(auth.config, "JWT_SECRET", "")
    with pytest.raises(RuntimeError):
        auth.issue_token(USER)
