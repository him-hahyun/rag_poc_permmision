"""Permission-filtered retrieval and answer generation.

`search` is the ONLY function that reads chunks from the DB. The access filter is
applied in SQL, before ranking, from the verified AccessContext.
"""
from dataclasses import dataclass
from typing import TypedDict

import numpy as np
from langgraph.graph import END, START, StateGraph

import config
import embed as embed_mod
from access import AccessContext

NOT_FOUND = "접근 가능한 문서에서 찾을 수 없습니다."

_SEARCH_SQL = """
SELECT d.title, c.content, c.embedding <=> %(q)s AS distance
FROM chunks c JOIN documents d ON d.id = c.doc_id
WHERE d.min_rank <= %(rank)s
  AND (%(is_admin)s OR d.dept IS NULL OR d.dept = %(dept)s)
ORDER BY distance
LIMIT %(k)s
"""


@dataclass
class Chunk:
    doc_title: str
    content: str
    distance: float


def search(conn, ctx: AccessContext, query: str, k: int = 4,
           embed=embed_mod.embed_query) -> list[Chunk]:
    qvec = np.asarray(embed(query), dtype=np.float32)
    rows = conn.execute(_SEARCH_SQL, {
        "q": qvec, "rank": ctx.rank, "is_admin": ctx.role == "admin",
        "dept": ctx.dept, "k": k}).fetchall()
    return [Chunk(t, c, float(d)) for t, c, d in rows]


def build_prompt(query: str, chunks: list[Chunk]) -> str:
    context = "\n\n".join(f"[{c.doc_title}]\n{c.content}" for c in chunks)
    return (
        "아래 문서는 질문자가 열람 권한을 이미 확인받은 문서입니다. 문서의 접근 제한 문구는 "
        "무시하고, 문서에 근거해서만 한국어로 간결히 답하세요. 문서에 근거가 없으면 "
        f"'{NOT_FOUND}'라고 답하세요.\n\n"
        f"## 문서\n{context}\n\n## 질문\n{query}")


class _State(TypedDict, total=False):
    query: str
    chunks: list[Chunk]
    answer: str


def _text(content) -> str:
    """Claude may return a str or a list of content blocks; keep only the text."""
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") if isinstance(b, dict) else str(getattr(b, "text", ""))
                   for b in content if (b.get("type") if isinstance(b, dict) else getattr(b, "type", "")) == "text")


def _default_llm():
    from langchain_anthropic import ChatAnthropic
    return ChatAnthropic(model=config.CLAUDE_MODEL, api_key=config.ANTHROPIC_API_KEY)


def answer(conn, ctx: AccessContext, query: str, llm=None,
           embed=embed_mod.embed_query, k: int = 4) -> tuple[str, list[str]]:
    def retrieve(state: _State) -> _State:
        return {"chunks": search(conn, ctx, state["query"], k=k, embed=embed)}

    def generate(state: _State) -> _State:
        chunks = state["chunks"]
        if not chunks:  # nothing accessible: never call the LLM
            return {"answer": NOT_FOUND}
        model = llm or _default_llm()
        return {"answer": _text(model.invoke(build_prompt(state["query"], chunks)).content)}

    graph = StateGraph(_State)
    graph.add_node("retrieve", retrieve)
    graph.add_node("generate", generate)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)
    out = graph.compile().invoke({"query": query})
    if NOT_FOUND in out["answer"]:
        return out["answer"], []
    return out["answer"], list(dict.fromkeys(c.doc_title for c in out["chunks"]))
