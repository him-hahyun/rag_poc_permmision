"""Streamlit UI: JWT login (cookie) + permission-aware RAG chat."""
from datetime import datetime, timedelta

import extra_streamlit_components as stx
import streamlit as st

import admin
import auth
import db
import session
from access import AccessContext, DEPTS, ROLES, context_for_user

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
        conn = db.connect()
        try:
            return context_for_user(conn, token)  # role/dept come from the DB, not the token
        finally:
            conn.close()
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
    st.session_state["pending_cookie"] = token  # written on the next run (rerun would cut it off)
    st.rerun()


PUBLIC = "전사 공개"


def admin_page(ctx: AccessContext) -> None:
    st.title("🛠 권한 관리")
    st.caption("변경은 저장 즉시 적용됩니다. 해당 사용자는 다시 로그인하지 않아도 다음 질문부터 새 권한으로 조회됩니다.")
    if flash := st.session_state.pop("flash", None):
        st.success(flash)
    conn = db.connect()
    try:
        users, docs = admin.list_users(conn, ctx), admin.list_documents(conn, ctx)
        tab_users, tab_docs = st.tabs(["사용자", "문서"])
        with tab_users:
            for u in users:
                c1, c2, c3, c4 = st.columns([2, 2, 2, 1])
                c1.write(f"**{u['username']}**")
                role = c2.selectbox("역할", list(ROLES), index=list(ROLES).index(u["role"]),
                                    key=f"role_{u['username']}", label_visibility="collapsed")
                dept = c3.selectbox("부서", sorted(DEPTS), index=sorted(DEPTS).index(u["dept"]),
                                    key=f"dept_{u['username']}", label_visibility="collapsed")
                if c4.button("저장", key=f"save_u_{u['username']}"):
                    try:
                        admin.update_user(conn, ctx, u["username"], role, dept)
                        st.session_state["flash"] = f"{u['username']}: {role} / {dept} 로 변경했습니다."
                        st.rerun()
                    except (ValueError, PermissionError) as exc:
                        st.error(str(exc))
        with tab_docs:
            depts = [PUBLIC] + sorted(DEPTS)
            for d in docs:
                c1, c2, c3, c4 = st.columns([3, 2, 2, 1])
                c1.write(d["title"])
                dept = c2.selectbox("부서", depts, index=depts.index(d["dept"] or PUBLIC),
                                    key=f"ddept_{d['id']}", label_visibility="collapsed")
                min_role = c3.selectbox("필요 역할", list(ROLES), index=list(ROLES).index(d["min_role"]),
                                        key=f"drole_{d['id']}", label_visibility="collapsed")
                if c4.button("저장", key=f"save_d_{d['id']}"):
                    try:
                        admin.update_document(conn, ctx, d["id"], None if dept == PUBLIC else dept, min_role)
                        st.session_state["flash"] = f"'{d['title']}': {dept} / {min_role} 로 변경했습니다."
                        st.rerun()
                    except (ValueError, PermissionError) as exc:
                        st.error(str(exc))
    finally:
        conn.close()


def chat(ctx: AccessContext) -> None:
    page = "💬 채팅"
    with st.sidebar:
        st.subheader("내 권한")
        st.write(f"**사용자**: {ctx.username}")
        st.write(f"**역할**: {ctx.role}")
        st.write(f"**부서**: {ctx.dept}")
        if ctx.role == "admin":
            page = st.radio("메뉴", ["💬 채팅", "🛠 권한 관리"])
        if st.button("로그아웃"):
            st.session_state.pop("token", None)
            st.session_state["ignore_cookie"] = True
            st.session_state["pending_delete"] = True
            st.rerun()
    if page == "🛠 권한 관리" and ctx.role == "admin":
        admin_page(ctx)
        return
    st.title("📄 문서 질의응답")
    st.caption("내가 접근할 수 있는 문서에서만 답합니다.")
    messages = session.messages_for(st.session_state, ctx)
    for m in messages:
        with st.chat_message(m["role"]):
            st.write(m["content"])
            if m.get("sources"):
                st.caption("출처: " + ", ".join(m["sources"]))
    if question := st.chat_input("질문을 입력하세요"):
        messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.write(question)
        with st.spinner("검색 중..."):
            text, sources = session.ask(ctx, question)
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
