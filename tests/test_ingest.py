import pytest

import ingest

FAKE = lambda ts: [[0.0] * 1536 for _ in ts]  # noqa: E731


def test_chunk_text_respects_size_and_overlap():
    text = "".join(str(i % 10) for i in range(1200))
    chunks = ingest.chunk_text(text, size=500, overlap=50)
    assert all(len(c) <= 500 for c in chunks)
    assert len(chunks) == 3
    assert chunks[0][-50:] == chunks[1][:50]
    assert ingest.chunk_text("짧은 글", 500, 50) == ["짧은 글"]
    assert ingest.chunk_text("", 500, 50) == []


def test_ingest_document_stores_metadata(conn):
    doc_id = ingest.ingest_document(conn, "휴가 규정", "hr", "member", "연차는 15일입니다. " * 80, embed=FAKE)
    row = conn.execute("select title, dept, min_rank from documents where id=%s", (doc_id,)).fetchone()
    assert row == ("휴가 규정", "hr", 1)
    assert conn.execute("select count(*) from chunks where doc_id=%s", (doc_id,)).fetchone()[0] > 1


def test_public_doc_has_null_dept(conn):
    doc_id = ingest.ingest_document(conn, "공지", None, "member", "전사 공지", embed=FAKE)
    assert conn.execute("select dept from documents where id=%s", (doc_id,)).fetchone()[0] is None


def test_ingest_admin_doc_has_min_rank_2(conn):
    doc_id = ingest.ingest_document(conn, "연봉 밴드", "hr", "admin", "비공개", embed=FAKE)
    assert conn.execute("select min_rank from documents where id=%s", (doc_id,)).fetchone()[0] == 2


def test_unknown_role_rejected(conn):
    with pytest.raises(ValueError):
        ingest.ingest_document(conn, "x", "hr", "root", "t", embed=FAKE)


def test_parse_frontmatter():
    meta, body = ingest.parse_doc("title: 가이드\ndept: all\nmin_role: member\n---\n본문입니다")
    assert meta == {"title": "가이드", "dept": None, "min_role": "member"}
    assert body == "본문입니다"


@pytest.mark.slow
def test_embed_dimension_is_1536():
    import embed
    v = embed.embed_query("안녕")
    assert len(v) == 1536
    assert abs(sum(x * x for x in v) - 1.0) < 1e-3
