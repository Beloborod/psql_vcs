def test_import_no_crash():
    from psql_vcs import AuthArgs, PostgresMigrator, URLArgs

    assert callable(PostgresMigrator)
    assert URLArgs("postgres://localhost/test_db").migration_name == "test_db"
    args = AuthArgs("test_db", "127.0.0.1", 5432, "postgres", "postgres")
    assert args.migration_name == "test_db"
