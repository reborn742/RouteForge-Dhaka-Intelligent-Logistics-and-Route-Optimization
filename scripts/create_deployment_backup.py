
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DB = PROJECT_ROOT / "data" / "routeforge.db"
BACKUP_DIR = PROJECT_ROOT / "data" / "backups"

TIMESTAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
BACKUP_DB = BACKUP_DIR / f"routeforge-deployment-{TIMESTAMP}.db"
RESTORED_DB = BACKUP_DIR / f"routeforge-restored-{TIMESTAMP}.db"


def integrity_check(connection: sqlite3.Connection, label: str) -> None:
    result = connection.execute("PRAGMA integrity_check").fetchone()

    if result is None or result[0] != "ok":
        raise RuntimeError(f"{label} integrity check failed: {result}")

    print(f"{label} integrity: PASS")


def get_tables(connection: sqlite3.Connection) -> list[str]:
    rows = connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()

    return [row[0] for row in rows]


def compare_databases(
    source: sqlite3.Connection,
    restored: sqlite3.Connection,
) -> None:
    source_tables = get_tables(source)
    restored_tables = get_tables(restored)

    if source_tables != restored_tables:
        raise RuntimeError(
            f"Table mismatch: {source_tables} != {restored_tables}"
        )

    print(f"Tables verified: {len(source_tables)}")

    for table in source_tables:
        source_columns = source.execute(
            f'PRAGMA table_info("{table}")'
        ).fetchall()

        restored_columns = restored.execute(
            f'PRAGMA table_info("{table}")'
        ).fetchall()

        if source_columns != restored_columns:
            raise RuntimeError(f"Column mismatch: {table}")

        source_rows = source.execute(
            f'SELECT * FROM "{table}"'
        ).fetchall()

        restored_rows = restored.execute(
            f'SELECT * FROM "{table}"'
        ).fetchall()

        if Counter(source_rows) != Counter(restored_rows):
            raise RuntimeError(f"Data mismatch: {table}")

        print(f"PASS: {table} ({len(source_rows)} rows)")

    schema_objects = """
        SELECT type, name, tbl_name, sql
        FROM sqlite_master
        WHERE type IN ('index', 'trigger', 'view')
          AND name NOT LIKE 'sqlite_%'
        ORDER BY type, name
    """

    source_objects = source.execute(schema_objects).fetchall()
    restored_objects = restored.execute(schema_objects).fetchall()

    if source_objects != restored_objects:
        raise RuntimeError("Index, trigger, or view mismatch")

    print("Indexes, triggers, and views: PASS")


def verify_foreign_keys(
    connection: sqlite3.Connection,
    label: str,
) -> None:
    connection.execute("PRAGMA foreign_keys=ON")

    violations = connection.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    if violations:
        raise RuntimeError(
            f"{label} foreign-key violations: {violations[:10]}"
        )

    print(f"{label} foreign-key check: PASS")


def main() -> None:
    if not SOURCE_DB.is_file():
        raise FileNotFoundError(SOURCE_DB)

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    if BACKUP_DB.exists() or RESTORED_DB.exists():
        raise FileExistsError("Refusing to overwrite backup artifacts")

    print(f"Source: {SOURCE_DB}")
    print(f"Source size: {SOURCE_DB.stat().st_size:,} bytes")

    try:
        with sqlite3.connect(SOURCE_DB) as source:
            integrity_check(source, "Source")
            verify_foreign_keys(source, "Source")

            with sqlite3.connect(BACKUP_DB) as backup:
                source.backup(backup)
                integrity_check(backup, "Backup")

        print(f"Backup created: {BACKUP_DB}")
        print(f"Backup size: {BACKUP_DB.stat().st_size:,} bytes")

        with sqlite3.connect(BACKUP_DB) as backup:
            with sqlite3.connect(RESTORED_DB) as restored:
                backup.backup(restored)
                integrity_check(restored, "Restored")
                verify_foreign_keys(restored, "Restored")

        with sqlite3.connect(SOURCE_DB) as source:
            with sqlite3.connect(RESTORED_DB) as restored:
                compare_databases(source, restored)

        print()
        print("DEPLOYMENT BACKUP AND RESTORE: PASS")
        print("Original database was not modified.")
        print(f"Backup:   {BACKUP_DB}")
        print(f"Restored: {RESTORED_DB}")

    except Exception:
        print("BACKUP VERIFICATION FAILED")
        raise


if __name__ == "__main__":
    main()
