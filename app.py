"""Streamlit UI: JWT login (cookie) + permission-aware RAG chat."""
from datetime import datetime, timedelta

import extra_streamlit_components as stx
import streamlit as st

import auth
import db
import rag
from access import AccessContext, context_from_token

COOKIE = "access_token"
TTL_MIN = 30

st.set_page_config(page_title="권한 기반 RAG PoC", page_icon="🔐")
cm = stx.CookieManager(key="cookie_manager")


def current_context() -> AccessContext | None:
    """Verify the token (session first, then cookie). Invalid/expired -> None."""
    cookies = cm.get_all() or {}
    if st.session_state.get("ignore_cookie") and COOKIE not in cookies:
        st.session_state["ignore_cookie"] = False  # browser has dropped the cookie
    token = st.session_state.get("token")
    if not token and not st.session_state.get("ignore_cookie"):
        token = cookies.get(COOKIE)
    if not token:
        return None
    try:
        return context_from_token(token)
    except auth.AuthError:
        st.session_state.pop("token", None)
        if COOKIE in cookies:
            cm.delete(COOKIE)
        st.session_state["expired"] = True
        return None


def login_form() -> None:
    st.title("🔐 로그인")
    if st.session_state.pop("expired", False):
        st.warning("세션이 만료되었거나 유효하지 않습니다. 다시 로그인하세요.")
    with st.form("login"):
        username = st.text_input("아이디")
        password = st.text_input("비밀번호", type="password")
        submitted = st.form_submit_button("로그인")
    if not submitted:
        return
    conn = db.connect()
    try:
        user = auth.authenticate(conn, username, password)
    finally:
        conn.close()
    if user is None:
        st.error("아이디 또는 비밀번호가 올바르지 않습니다.")
        return
    token = auth.issue_token(user, ttl_minutes=TTL_MIN)
    st.session_state["token"] = token
    st.session_state["messages"] = []
    st.session_state["pending_cookie"] = token  # written on the next run (rerun would cut it off)
    st.rerun()


def chat(ctx: AccessContext) -> None:
    with st.sidebar:
        st.subheader("내 권한")
        st.write(f"**사용자**: {ctx.username}")
        st.write(f"**역할**: {ctx.role}")
        st.write(f"**부서**: {ctx.dept}")
        if st.button("로그아웃"):
            st.session_state.pop("token", None)
            st.session_state["messages"] = []
            st.session_state["ignore_cookie"] = True
            st.session_state["pending_delete"] = True
            st.rerun()
    st.title("📄 문서 질의응답")
    st.caption("내가 접근할 수 있는 문서에서만 답합니다.")
    messages = st.session_state.setdefault("messages", [])
    for m in messages:
        with st.chat_message(m["role"]):
            st.write(m["content"])
            if m.get("sources"):
                st.caption("출처: " + ", ".join(m["sources"]))
    if question := st.chat_input("질문을 입력하세요"):
        messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.write(question)
        conn = db.connect()
        try:
            with st.spinner("검색 중..."):
                text, sources = rag.answer(conn, ctx, question)
        except Exception as exc:  # show the failure, never a silent empty answer
            text, sources = f"오류가 발생했습니다: {exc}", []
        finally:
            conn.close()
        messages.append({"role": "assistant", "content": text, "sources": sources})
        with st.chat_message("assistant"):
            st.write(text)
            if sources:
                st.caption("출처: " + ", ".join(sources))


if pending := st.session_state.pop("pending_cookie", None):
    cm.set(COOKIE, pending, expires_at=datetime.now() + timedelta(minutes=TTL_MIN), key="set_cookie")
if st.session_state.pop("pending_delete", False):
    cm.delete(COOKIE, key="delete_cookie")

ctx = current_context()
if ctx is None:
    login_form()
else:
    chat(ctx)
