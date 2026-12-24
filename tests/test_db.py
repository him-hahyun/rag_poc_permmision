def test_init_schema_creates_tables_and_is_idempotent(conn):
    import db

    db.init_schema(conn)
    db.init_schema(conn)
    tables = {r[0] for r in conn.execute(
        "select table_name from information_schema.tables where table_schema='public'")}
    assert {"users", "documents", "chunks"} <= tables
    ext = conn.execute("select 1 from pg_extension where extname='vector'").fetchone()
    assert ext is not None
