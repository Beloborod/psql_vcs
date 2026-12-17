from typing import LiteralString

CHECK_DATABASE: LiteralString = """
                                SELECT EXISTS (
                                    SELECT 1
                                    FROM pg_database
                                    WHERE datname = %s
                                );
                                """

CREATE_DATABASE: LiteralString = """CREATE DATABASE {};"""

INSERT_NEW_MIGRATION: LiteralString = """
                    INSERT INTO migrations.schemas
                        (name, step, schema, sql_request)
                        VALUES
                            (
                                %s,
                                (
                                    SELECT COALESCE(MAX(step), -1) + 1
                                    FROM migrations.schemas
                                    WHERE name = %s
                                ),
                                %s,
                                %s
                            );
                    """

FIND_MIGRATION: LiteralString = """
    WITH exact AS (
        SELECT id FROM migrations.schemas
        WHERE name = %(name)s
          AND schema_hash = md5(%(snapshot)s::jsonb::text)
          AND schema = %(snapshot)s::jsonb
    )
    SELECT m.id, m.step, m.schema, exact.id IS NOT NULL AS is_exact
    FROM migrations.schemas m LEFT JOIN exact USING (id)
    WHERE m.name = %(name)s
    ORDER BY m.step, m.id;
                    """

FIND_MAX_VERSION: LiteralString = """
                    SELECT MAX(step) as max_version FROM migrations.schemas
                        WHERE name = %s;
                    """

FIND_MAP: LiteralString = """
                        SELECT step, sql_request
                        FROM migrations.schemas
                        WHERE name = %s
                          AND step > %s
                            AND step <= %s
                        ORDER BY step;
                        """

FIND_MIGRATION_VERSION: LiteralString = """
                    SELECT EXISTS (
                        SELECT 1
                        FROM migrations.schemas
                        WHERE name = %s
                          AND step = %s
                    );
                    """

DISCONNECT_FROM_DB: LiteralString = """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = %s
                      AND pid <> pg_backend_pid();
                    """

DROP_DATABASE: LiteralString = """DROP DATABASE IF EXISTS {};"""

LOAD_MIGRATION: LiteralString = """INSERT INTO migrations.schemas AS m
                           (id, name, step, schema, sql_request, created_at)
                           VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (id) DO UPDATE SET
                            name = EXCLUDED.name,
                            step = EXCLUDED.step,
                            schema = EXCLUDED.schema,
                            sql_request = EXCLUDED.sql_request,
                            created_at = EXCLUDED.created_at
                        WHERE
                            m.name IS DISTINCT FROM EXCLUDED.name
                            OR m.step IS DISTINCT FROM EXCLUDED.step
                            OR m.schema IS DISTINCT FROM EXCLUDED.schema
                            OR m.sql_request IS DISTINCT
                            FROM EXCLUDED.sql_request
                            OR m.created_at IS DISTINCT
                            FROM EXCLUDED.created_at"""
