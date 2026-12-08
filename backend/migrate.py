"""Apply versioned SQL schema changes before the application starts."""

from pathlib import Path

from dotenv import load_dotenv

from backend.database import connect_database


BACKEND_DIR = Path(__file__).resolve().parent
MIGRATIONS_DIR = BACKEND_DIR / "migrations"
MIGRATION_LOCK_KEY = "purchase-order-schema-migrations"


def apply_migrations() -> None:
    """Apply each SQL migration once and record its version in PostgreSQL."""
    # Let local runs read backend/.env; existing process variables still win.
    load_dotenv(BACKEND_DIR / ".env")
    # Filename ordering makes the numbered SQL files run in a stable sequence.
    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migration_files:
        raise RuntimeError(f"No SQL migrations found in {MIGRATIONS_DIR}")

    connection = connect_database()
    try:
        for migration_file in migration_files:
            version = migration_file.stem
            with connection:
                with connection.cursor() as cursor:
                    # The transaction-scoped lock prevents concurrent deploys
                    # from applying the same schema change at the same time.
                    cursor.execute(
                        "SELECT pg_advisory_xact_lock(hashtext(%s))",
                        (MIGRATION_LOCK_KEY,),
                    )
                    # This ledger makes successful migrations one-time actions.
                    cursor.execute(
                        """CREATE TABLE IF NOT EXISTS app_schema_migrations (
                               version TEXT PRIMARY KEY,
                               applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                           )"""
                    )
                    cursor.execute(
                        "SELECT 1 FROM app_schema_migrations WHERE version = %s",
                        (version,),
                    )
                    if cursor.fetchone():
                        print(f"Skipped {version}: already applied.")
                        continue

                    cursor.execute(migration_file.read_text(encoding="utf-8"))
                    cursor.execute(
                        """INSERT INTO app_schema_migrations (version)
                           VALUES (%s)
                           ON CONFLICT (version) DO NOTHING""",
                        (version,),
                    )
            print(f"Applied {version}.")
    finally:
        connection.close()


if __name__ == "__main__":
    apply_migrations()
