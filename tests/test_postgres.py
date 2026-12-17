import os
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from psql_vcs import PostgresMigrator, URLArgs


@pytest.fixture
def db():
    url = os.getenv("PSQL_VCS_TEST_URL")
    if not url:
        pytest.skip(
            "Set PSQL_VCS_TEST_URL to a dedicated PostgreSQL server URL"
        )
    name = "vcs_" + uuid4().hex
    with psycopg.connect(url + "/postgres", autocommit=True) as admin:
        try:
            migrator = PostgresMigrator(
                URLArgs(
                    url + "/" + name,
                    migrations_database_url=url + "/" + name + "_log",
                )
            )
            yield migrator, admin, name
        finally:
            for database in (name, name + "_log"):
                admin.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {}").format(
                        sql.Identifier(database)
                    )
                )


DDL = """
CREATE TABLE parent(x int, y int, PRIMARY KEY(x,y));
CREATE TABLE child(b int, a int, CONSTRAINT fk FOREIGN KEY(b,a)
    REFERENCES parent(x,y));
CREATE TABLE other(a int, b int, CONSTRAINT fk FOREIGN KEY(a,b)
    REFERENCES parent(y,x));
CREATE INDEX i ON child(a,b) WHERE a::text = 'public.  x';
"""


def connect(m):
    return psycopg.connect(m.target_dsn_obj.encoded_string(), autocommit=True)


def test_catalog(db):
    m, admin, name = db
    admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    with connect(m) as conn:
        conn.execute(DDL)
        conn.execute("CREATE TABLE serials(id serial)")
    snapshot = m._extract_schema()
    fk, other = snapshot["foreign_keys"]
    assert fk["columns"] == ["b", "a"]
    assert fk["ref_columns"] == ["x", "y"]
    assert other["ref_columns"] == ["y", "x"]
    assert "public.  x" in snapshot["indexes"][0]["definition"]
    admin.execute(
        sql.SQL("ALTER DATABASE {} SET search_path TO pg_catalog").format(
            sql.Identifier(name)
        )
    )
    assert snapshot == m._extract_schema()
