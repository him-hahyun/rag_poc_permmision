import auth
import ingest
import session
from access import AccessContext

alice = AccessContext("alice", "member", "hr")
admin = AccessContext("admin", "admin", "hr")


def test_history_reset_when_identity_changes():
    state = {}
    msgs = session.messages_for(state, admin)
    msgs.append({"role": "assistant", "content": "ADMIN-SECRET"})
    assert session.messages_for(state, admin) == [{"role": "assistant", "content": "ADMIN-SECRET"}]
    assert session.messages_for(state, alice) == []          # different user -> cleared
    assert session.messages_for(state, AccessContext("alice", "member", "dev")) == []  # dept change too


def test_ask_hides_internal_errors():
    def boom(*a, **k):
        raise RuntimeError("postgresql://user:SECRETPW@host/db failed")
    text, sources = session.ask(alice, "q", answer_fn=boom, connect=lambda: _FakeConn())
    assert "SECRETPW" not in text and sources == []
    assert text == session.GENERIC_ERROR


def test_ask_hides_connection_errors():
    def bad_connect():
        raise RuntimeError("could not connect SECRETPW")
    text, _ = session.ask(alice, "q", answer_fn=lambda *a, **k: ("x", []), connect=bad_connect)
    assert text == session.GENERIC_ERROR


def test_ask_success_passes_through():
    text, sources = session.ask(alice, "q", answer_fn=lambda c, ctx, q: ("답", ["문서"]),
                                connect=lambda: _FakeConn())
    assert (text, sources) == ("답", ["문서"])


class _FakeConn:
    def close(self):
        pass


def test_admin_password_is_separate_from_member_password(conn, monkeypatch):
    monkeypatch.setenv("SEED_PASSWORD", "member-pass-1")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin-pass-2")
    ingest.seed_users(conn)
    assert auth.authenticate(conn, "alice", "member-pass-1")["role"] == "member"
    assert auth.authenticate(conn, "admin", "admin-pass-2")["role"] == "admin"
    assert auth.authenticate(conn, "admin", "member-pass-1") is None
