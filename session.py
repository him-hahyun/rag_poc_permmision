"""UI-independent session helpers (testable without Streamlit)."""
import logging

import db
import rag
from access import AccessContext

log = logging.getLogger(__name__)
GENERIC_ERROR = "답변을 만드는 중 문제가 발생했습니다. 잠시 후 다시 시도해 주세요."


def messages_for(state: dict, ctx: AccessContext) -> list:
    """Chat history bound to the verified identity; any identity change clears it."""
    identity = (ctx.username, ctx.role, ctx.dept)
    if state.get("messages_owner") != identity:
        state["messages_owner"] = identity
        state["messages"] = []
    return state["messages"]


def ask(ctx: AccessContext, question: str, answer_fn=rag.answer, connect=db.connect):
    """Run the RAG answer; never expose internal error details to the user."""
    try:
        conn = connect()
        try:
            return answer_fn(conn, ctx, question)
        finally:
            conn.close()
    except Exception:
        log.exception("answer failed for user=%s", ctx.username)
        return GENERIC_ERROR, []
