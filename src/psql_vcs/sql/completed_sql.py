from typing import LiteralString

CREATE_SCHEMA_MIGRATIONS: LiteralString = """CREATE SCHEMA IF NOT EXISTS
migrations;"""

CREATE_EXTENSION_UUID: LiteralString = """CREATE EXTENSION IF NOT EXISTS
    "uuid-ossp";"""

CREATE_TABLE_SCHEMAS: LiteralString = """CREATE TABLE IF NOT EXISTS
                                             migrations.schemas
                (
                    id UUID PRIMARY KEY
                    DEFAULT uuid_generate_v4(),
                    name CHARACTER VARYING (40) NOT NULL,
                    step SMALLINT NOT NULL, schema JSONB NOT NULL,
                    sql_request CHARACTER VARYING NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    schema_hash CHARACTER VARYING
                        GENERATED ALWAYS AS (md5(schema::text)) STORED,
                    CONSTRAINT schemas_schema_hash_key
                        UNIQUE (schema_hash)
                );
                               """

SELECT_COLUMNS_INFO: LiteralString = """SELECT table_schema,table_name,
                                               column_name,data_type,
                                               character_maximum_length,
                                               numeric_precision,numeric_scale,
                                               datetime_precision,is_nullable,
                                               column_default,ordinal_position
                                        FROM information_schema.columns
                                        WHERE table_schema
                                          NOT IN (
                                                  'pg_catalog',
                                                  'information_schema'
                                                )
                                        AND table_name NOT LIKE 'pg_%'
                                        ORDER BY
                                          table_schema,
                                          table_name,
                                          ordinal_position;"""

SELECT_SCHEMAS_INFO: LiteralString = """SELECT schemaname, tablename,
                                               indexname, indexdef
                                        FROM pg_indexes
                                        WHERE schemaname NOT IN
                                            (
                                             'pg_catalog',
                                             'information_schema'
                                                )
                                        ORDER BY
                                            schemaname,
                                            tablename,
                                            indexname;"""

SELECT_TABLE_INFO: LiteralString = """
    SELECT ns.nspname, t.relname, c.conname, a.attname,
           rs.nspname, r.relname, b.attname, c.confdeltype, c.confupdtype
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace ns ON ns.oid = t.relnamespace
    JOIN pg_class r ON r.oid = c.confrelid
    JOIN pg_namespace rs ON rs.oid = r.relnamespace
    CROSS JOIN LATERAL unnest(c.conkey, c.confkey)
        WITH ORDINALITY AS k(src, dst, pos)
    JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.src
    JOIN pg_attribute b ON b.attrelid = r.oid AND b.attnum = k.dst
    WHERE c.contype = 'f'
      AND ns.nspname NOT IN ('pg_catalog', 'information_schema')
    ORDER BY c.oid, k.pos;
                    """

SELECT_ALL_MIGRATIONS: LiteralString = """SELECT * FROM migrations.schemas;"""

TRY_CONNECTION: LiteralString = "SELECT 1"
