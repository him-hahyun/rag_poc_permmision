import os

import psycopg
import pytest
from dotenv import load_dotenv

load_dotenv()

import db  # noqa: E402


@pytest.fixture
def conn():
    url = os.environ["TEST_DATABASE_URL"]
    c = db.connect(url)
    c.execute("DROP TABLE IF EXISTS chunks, documents, users CASCADE")
    c.commit()
    db.init_schema(c)
    yield c
    c.close()
