"""Verify the migration runner applies a version once and then skips it."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import migrate


class FakeCursor:
    """Minimal cursor double that records migration SQL and ledger operations."""

    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=None):
        if "SELECT 1 FROM app_schema_migrations WHERE version" in query:
            self.result = (params[0],) if params[0] in self.connection.applied else None
        elif "INSERT INTO app_schema_migrations" in query:
            self.connection.applied.add(params[0])
        elif query.strip().startswith("SELECT pg_advisory_xact_lock"):
            self.result = None
        elif "CREATE TABLE IF NOT EXISTS app_schema_migrations" in query:
            self.result = None
        else:
            self.connection.migrations.append(query)

    def fetchone(self):
        return self.result


class FakeConnection:
    """In-memory transaction/connection double used without a live PostgreSQL server."""

    def __init__(self):
        self.applied = set()
        self.migrations = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True


class MigrationRunnerTests(unittest.TestCase):
    """Exercise migration ordering and idempotent version-ledger behavior."""

    def test_applies_migration_once_and_skips_it_next_run(self):
        connection = FakeConnection()
        with tempfile.TemporaryDirectory() as temp_dir:
            migrations_dir = Path(temp_dir)
            (migrations_dir / "001_test.sql").write_text(
                "CREATE TABLE test_table (id INTEGER);",
                encoding="utf-8",
            )
            with patch.object(migrate, "MIGRATIONS_DIR", migrations_dir), \
                 patch.object(migrate, "connect_database", return_value=connection), \
                 patch.object(migrate, "load_dotenv"), \
                 contextlib.redirect_stdout(io.StringIO()):
                migrate.apply_migrations()
                migrate.apply_migrations()

        self.assertEqual(len(connection.migrations), 1)
        self.assertEqual(connection.applied, {"001_test"})
        self.assertTrue(connection.closed)


if __name__ == "__main__":
    unittest.main()
