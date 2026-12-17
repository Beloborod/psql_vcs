import json
import os
from copy import deepcopy
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from results.database import close_pool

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


def create_target(db, ddl):
    m, admin, name = db
    admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    with connect(m) as conn:
        conn.execute(ddl)
    return m._extract_schema()


def test_old_file_and_group(db, tmp_path):
    m, _, name = db
    actual = create_target(db, "CREATE TABLE t(b text, a int)")
    saved = deepcopy(actual)
    columns = saved["tables"]["public.t"]
    columns.reverse()
    for pos, col in enumerate(columns, 1):
        col["position"] = pos
    m._save_schema_diff(saved, "CREATE TABLE t(a int, b text)")
    file = tmp_path / "old.json"
    m.save_migrations(str(file))
    original = json.loads(file.read_text())
    m.load_migrations(str(file))
    m.save_migrations(str(file))
    assert original == json.loads(file.read_text())
    m.migration_name = "another"
    m._save_schema_diff(actual, "SELECT 1")
    m.migration_name = name
    current = m._schema_compare(actual)
    assert current.name == name
    assert current.current_version == 0


def test_clean_then_ambiguous(db):
    m, admin, name = db
    ddl = "CREATE TABLE t(a int, b int)"
    initial = create_target(db, ddl)
    m._save_schema_diff(initial, ddl)
    reordered = deepcopy(initial)
    reordered["tables"]["public.t"].reverse()
    m._save_schema_diff(reordered, "INSERT INTO t VALUES(1,2)")
    admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
    m.migrate_to_last_version()
    with pytest.raises(RuntimeError, match="Ambiguous.*0.*1"):
        m.migrate_to_last_version()
    with connect(m) as conn:
        assert conn.execute("SELECT * FROM t").fetchall() == [(1, 2)]


def test_legacy_fk(db):
    m, admin, _ = db
    old = create_target(db, DDL)
    for fk in old["foreign_keys"]:
        for field in ("columns", "ref_columns"):
            fk[field] = sorted(fk[field] * 2)
    m._save_schema_diff(old, DDL)
    m.migrate_to_last_version()
    with connect(m) as conn:
        conn.execute(
            "ALTER TABLE child DROP CONSTRAINT fk, "
            "ADD CONSTRAINT fk FOREIGN KEY(b,a) "
            "REFERENCES parent(y,x)"
        )
    with pytest.raises(RuntimeError, match="Scheme not found"):
        m.migrate_to_last_version()
    with psycopg.connect(m.migrations_dsn_obj.encoded_string()) as conn:
        conn.execute("UPDATE migrations.schemas SET sql_request='bad sql'")
    with pytest.raises(RuntimeError, match="legacy"):
        m.migrate_to_last_version()
    assert not admin.execute(
        "SELECT datname FROM pg_database WHERE datname LIKE 'vcs_verify_%'"
    ).fetchall()


def test_update_once(db):
    m, _, _ = db
    first = create_target(db, "CREATE TABLE t(a int, b int)")
    first["tables"]["public.t"].reverse()
    m._save_schema_diff(first, "CREATE TABLE t(b int, a int)")
    second = deepcopy(first)
    second["tables"]["public.t"][0]["nullable"] = False
    m._save_schema_diff(
        second,
        "ALTER TABLE t ALTER b SET NOT NULL; "
        "INSERT INTO t(a,b) VALUES(1,2)",
    )
    m.migrate_to_last_version()
    m.migrate_to_last_version()
    with connect(m) as conn:
        assert conn.execute("SELECT * FROM t").fetchall() == [(1, 2)]


def test_duplicate_steps(db):
    m, _, _ = db
    first = create_target(db, "CREATE TABLE t(a int)")
    m._save_schema_diff(first, "CREATE TABLE t(a int)")
    second = deepcopy(first)
    second["tables"]["public.t"][0]["type"] = "text"
    m._save_schema_diff(second, "SELECT 1")
    with psycopg.connect(m.migrations_dsn_obj.encoded_string()) as conn:
        conn.execute("UPDATE migrations.schemas SET step=0")
    with pytest.raises(RuntimeError, match="Duplicate"):
        m.migrate_to_last_version()


def test_diagnostics(db, tmp_path):
    m, _, name = db
    actual = create_target(db, "CREATE TABLE t(a int DEFAULT 1)")
    with pytest.raises(RuntimeError, match="No saved migrations"):
        m.migrate_to_last_version()
    assert not list(tmp_path.iterdir())
    near = deepcopy(actual)
    col = near["tables"]["public.t"][0]
    col["default"] = "'postgresql://me:secret@host/db'"
    m._save_schema_diff(near, "SELECT 'secret'")
    col["nullable"] = False
    m._save_schema_diff(near, "SELECT 2")
    with pytest.raises(RuntimeError) as error:
        PostgresMigrator(
            URLArgs(
                m.target_dsn_obj.encoded_string(),
                migrations_database_url=m.migrations_dsn_obj.encoded_string(),
            ),
            diagnostics_dir=tmp_path,
        ).migrate_to_last_version()
    message = str(error.value)
    for text in (name, "PostgreSQL", "step 0", "public.t.a.default"):
        assert text in message
    assert "secret" not in message
    for key in ("actual", "expected", "diff"):
        data = (tmp_path / f"schema_{key}.json").read_text(encoding="utf8")
        assert "secret" not in data
        assert "position" not in data
        assert json.loads(data)


def test_legacy_literal_collision(db):
    m, _, _ = db
    ddl = (
        "CREATE TABLE t(a text); "
        "CREATE INDEX i ON t(a) WHERE a = 'public.  x'"
    )
    old = create_target(db, ddl.replace("public.  x", " x"))
    idx = old["indexes"][0]
    idx["definition"] = idx["definition"].replace("public.", "")
    m._save_schema_diff(old, ddl)
    with pytest.raises(RuntimeError, match="Scheme not found"):
        m.migrate_to_last_version()


def test_generation_rejects_return_to_earlier_step(db):
    m, _, name = db
    initial = create_target(db, "CREATE TABLE t(a int, b int)")
    m._save_schema_diff(initial, "CREATE TABLE t(a int, b int)")
    second = deepcopy(initial)
    second["tables"]["public.t"].append({"name": "c", "type": "integer"})
    m._save_schema_diff(second, "ALTER TABLE t ADD COLUMN c int")
    with connect(m) as conn:
        conn.execute("DROP TABLE t; CREATE TABLE t(b int, a int)")
    m.test_dsn_obj = type(m.target_dsn_obj)(
        m.target_dsn_obj.encoded_string() + "_test"
    )
    try:
        with pytest.raises(RuntimeError, match="step 0"):
            m.create_migration()
    finally:
        close_pool(m.target_dsn_obj.encoded_string())
        close_pool(m.test_dsn_obj.encoded_string())
        db[1].execute(
            sql.SQL("DROP DATABASE IF EXISTS {}").format(
                sql.Identifier(name + "_test")
            )
        )


def test_password_default(db, tmp_path):
    m, _, _ = db
    actual = create_target(
        db, "CREATE TABLE t(password text DEFAULT 'secret')"
    )
    actual["tables"]["public.t"][0]["default"] = "'previous'"
    m._save_schema_diff(actual, "SELECT 1")
    m.diagnostics_dir = tmp_path
    with pytest.raises(RuntimeError) as error:
        m.migrate_to_last_version()
    report = str(error.value) + "".join(
        path.read_text(encoding="utf8") for path in tmp_path.iterdir()
    )
    assert "secret" not in report and "previous" not in report
