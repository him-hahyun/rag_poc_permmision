"""Load sample documents (with access metadata) into Postgres."""
import os
from pathlib import Path

import numpy as np

import auth
import db
import embed
from access import ROLES

SAMPLE_DIR = Path(__file__).parent / "sample_docs"


def chunk_text(text: str, size: int = 500, overlap: int = 50) -> list[str]:
    text = text.strip()
    if not text:
        return []
    step = size - overlap
    chunks = []
    for start in range(0, len(text), step):
        chunks.append(text[start:start + size])
        if start + size >= len(text):
            break
    return chunks


def parse_doc(raw: str) -> tuple[dict, str]:
    head, _, body = raw.partition("\n---\n")
    meta = dict(line.split(":", 1) for line in head.strip().splitlines())
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    if meta.get("dept") == "all":
        meta["dept"] = None
    return meta, body.strip()


def ingest_document(conn, title: str, dept: str | None, min_role: str, text: str,
                    embed=embed.embed_texts) -> int:
    if min_role not in ROLES:
        raise ValueError(f"알 수 없는 역할: {min_role}")
    chunks = chunk_text(text)
    vectors = embed(chunks)
    doc_id = conn.execute(
        "INSERT INTO documents (title, dept, min_rank) VALUES (%s,%s,%s) RETURNING id",
        (title, dept, ROLES[min_role])).fetchone()[0]
    for content, vec in zip(chunks, vectors):
        conn.execute("INSERT INTO chunks (doc_id, content, embedding) VALUES (%s,%s,%s)",
                     (doc_id, content, np.asarray(vec, dtype=np.float32)))
    conn.commit()
    return doc_id


def seed_users(conn) -> None:
    pw = os.environ.get("SEED_PASSWORD", "")
    if not pw:
        raise RuntimeError("SEED_PASSWORD가 설정되지 않았습니다 (.env 확인).")
    admin_pw = os.environ.get("ADMIN_PASSWORD", "")
    if not admin_pw or admin_pw == pw:
        raise RuntimeError("ADMIN_PASSWORD가 없거나 SEED_PASSWORD와 같습니다 (.env 확인).")
    for username, role, dept in [("admin", "admin", "hr"), ("alice", "member", "hr"),
                                 ("bob", "member", "dev"), ("carol", "member", "sales")]:
        auth.create_user(conn, username, admin_pw if role == "admin" else pw, role, dept)


def main() -> None:
    conn = db.connect()
    db.init_schema(conn)
    conn.execute("DELETE FROM documents")  # cascades to chunks; makes re-runs idempotent
    conn.commit()
    for path in sorted(SAMPLE_DIR.glob("*.md")):
        meta, body = parse_doc(path.read_text(encoding="utf-8"))
        ingest_document(conn, meta["title"], meta["dept"], meta["min_role"], body)
        print("ingested", path.name)
    seed_users(conn)
    print("seeded users: admin, alice(hr), bob(dev), carol(sales)")


if __name__ == "__main__":
    main()
