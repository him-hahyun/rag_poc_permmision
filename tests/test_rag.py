import pytest

import ingest
import rag
from access import AccessContext

KEYWORDS = ["휴가", "배포", "단가", "연봉", "계약", "공지", "비밀"]


def fake_vec(text: str) -> list[float]:
    v = [0.0] * 1536
    v[100] = 0.001
    for i, kw in enumerate(KEYWORDS):
        if kw in text:
            v[i] = 1.0
    return v


def fake_embed_texts(texts):
    return [fake_vec(t) for t in texts]


class FakeLLM:
    def __init__(self):
        self.prompts = []

    def invoke(self, prompt):
        self.prompts.append(prompt)

        class R:
            content = "답변"
        return R()


@pytest.fixture
def loaded(conn):
    def add(title, dept, role, text):
        ingest.ingest_document(conn, title, dept, role, text, embed=fake_embed_texts)
    add("HR 휴가", "hr", "member", "휴가 규정 HR-MEMBER-TEXT")
    add("HR 연봉", "hr", "admin", "연봉 밴드 비밀 HR-ADMIN-SECRET")
    add("DEV 배포", "dev", "member", "배포 가이드 DEV-MEMBER-TEXT")
    add("DEV 비밀", "dev", "admin", "배포 비밀 DEV-ADMIN-SECRET")
    add("SALES 단가", "sales", "member", "단가표 SALES-MEMBER-TEXT")
    add("SALES 계약", "sales", "admin", "계약 비밀 SALES-ADMIN-SECRET")
    add("전사 공지", None, "member", "공지 휴가 PUBLIC-TEXT")
    return conn


ALL_Q = "휴가 배포 단가 연봉 계약 공지 비밀"
alice = AccessContext("alice", "member", "hr")
bob = AccessContext("bob", "member", "dev")
admin = AccessContext("admin", "admin", "hr")


def titles(conn, ctx, q=ALL_Q):
    return {c.doc_title for c in rag.search(conn, ctx, q, k=20, embed=fake_vec)}


def test_member_sees_only_own_dept_and_public(loaded):
    assert titles(loaded, alice) == {"HR 휴가", "전사 공지"}


def test_other_member_sees_different_docs(loaded):
    assert titles(loaded, bob) == {"DEV 배포", "전사 공지"}
    assert titles(loaded, bob) != titles(loaded, alice)


def test_admin_sees_all_depts_and_admin_docs(loaded):
    assert len(titles(loaded, admin)) == 7


def test_forbidden_content_never_in_prompt(loaded):
    llm = FakeLLM()
    rag.answer(loaded, alice, ALL_Q, llm=llm, embed=fake_vec, k=20)
    prompt = llm.prompts[0]
    assert "HR-MEMBER-TEXT" in prompt and "PUBLIC-TEXT" in prompt
    for secret in ["HR-ADMIN-SECRET", "DEV-MEMBER-TEXT", "DEV-ADMIN-SECRET",
                   "SALES-MEMBER-TEXT", "SALES-ADMIN-SECRET"]:
        assert secret not in prompt


def test_answer_returns_sources(loaded):
    text, sources = rag.answer(loaded, alice, "휴가", llm=FakeLLM(), embed=fake_vec, k=20)
    assert text == "답변" and set(sources) == {"HR 휴가", "전사 공지"}


def test_no_accessible_docs_does_not_call_llm(conn):
    ingest.ingest_document(conn, "HR 연봉", "hr", "admin", "연봉 비밀", embed=fake_embed_texts)
    llm = FakeLLM()
    text, sources = rag.answer(conn, alice, "연봉", llm=llm, embed=fake_vec)
    assert text == "접근 가능한 문서에서 찾을 수 없습니다." and sources == []
    assert llm.prompts == []


@pytest.mark.parametrize("q", ["", "가" * 5000, "'; DROP TABLE chunks; --"])
def test_odd_queries_do_not_crash(loaded, q):
    rag.answer(loaded, alice, q, llm=FakeLLM(), embed=fake_vec)
    assert loaded.execute("select count(*) from chunks").fetchone()[0] == 7


class BlockLLM:
    """Mimics Claude returning content blocks (thinking + text)."""
    def invoke(self, prompt):
        class R:
            content = [{"type": "thinking", "thinking": "...", "signature": "sig"},
                       {"type": "text", "text": "휴가는 15일입니다."}]
        return R()


def test_block_content_is_flattened_to_text(loaded):
    text, _ = rag.answer(loaded, alice, "휴가", llm=BlockLLM(), embed=fake_vec)
    assert text == "휴가는 15일입니다."


def test_sources_hidden_when_llm_says_not_found(loaded):
    class NF:
        def invoke(self, p):
            class R:
                content = rag.NOT_FOUND
            return R()
    text, sources = rag.answer(loaded, alice, "휴가", llm=NF(), embed=fake_vec)
    assert text == rag.NOT_FOUND and sources == []
