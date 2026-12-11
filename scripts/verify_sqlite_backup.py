
from collections import Counter
from pathlib import Path
import sqlite3
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]

SOURCE_DB = PROJECT_ROOT / "data" / "routeforge.db"
BACKUP_DB = PROJECT_ROOT / "data" / "backups" / "routeforge-backup-test.db"
RESTORED_DB = PROJECT_ROOT / "data" / "backups" / "routeforge-restored-test.db"


def integrity_check(connection: sqlite3.Connection, label: str) -> None:
    result = connection.execute("PRAGMA integrity_check").fetchone()

    if result is None or result[0] != "ok":
        raise RuntimeError(f"{label} integrity check failed: {result}")

    print(f"{label} integrity: PASS")


def get_user_tables(connection: sqlite3.Connection) -> list[str]:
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
    source_tables = get_user_tables(source)
    restored_tables = get_user_tables(restored)

    if source_tables != restored_tables:
        raise RuntimeError(
            "Table mismatch.\n"
            f"Source: {source_tables}\n"
            f"Restored: {restored_tables}"
        )

    print(f"Table count: {len(source_tables)}")

    for table in source_tables:
        source_columns = source.execute(
            f'PRAGMA table_info("{table}")'
        ).fetchall()

        restored_columns = restored.execute(
            f'PRAGMA table_info("{table}")'
        ).fetchall()

        if source_columns != restored_columns:
            raise RuntimeError(f"Column mismatch in table: {table}")

        source_rows = source.execute(
            f'SELECT * FROM "{table}"'
        ).fetchall()

        restored_rows = restored.execute(
            f'SELECT * FROM "{table}"'
        ).fetchall()

        if Counter(source_rows) != Counter(restored_rows):
            raise RuntimeError(f"Data mismatch in table: {table}")

        print(f"PASS: {table} ({len(source_rows)} rows)")


def main() -> int:
    if not SOURCE_DB.is_file():
        raise FileNotFoundError(f"Source database not found: {SOURCE_DB}")

    BACKUP_DB.parent.mkdir(parents=True, exist_ok=True)

    if BACKUP_DB.exists() or RESTORED_DB.exists():
        raise FileExistsError(
            "A backup-test artifact already exists. "
            "Inspect it before running this script again."
        )

    print(f"Source database: {SOURCE_DB}")
    print(f"Source size: {SOURCE_DB.stat().st_size:,} bytes")

    try:
        # Create a consistent backup using SQLite's backup API.
        with sqlite3.connect(SOURCE_DB) as source:
            integrity_check(source, "Source")

            with sqlite3.connect(BACKUP_DB) as backup:
                source.backup(backup)
                integrity_check(backup, "Backup")

        print(f"Backup created: {BACKUP_DB}")
        print(f"Backup size: {BACKUP_DB.stat().st_size:,} bytes")

        # Restore the backup into a separate database.
        with sqlite3.connect(BACKUP_DB) as backup:
            with sqlite3.connect(RESTORED_DB) as restored:
                backup.backup(restored)
                integrity_check(restored, "Restored database")

        # Compare the source and restored database.
        with sqlite3.connect(SOURCE_DB) as source:
            with sqlite3.connect(RESTORED_DB) as restored:
                compare_databases(source, restored)

        print("\nBACKUP AND RESTORE VERIFICATION: PASS")
        print("Original database was not modified.")
        print(f"Backup:   {BACKUP_DB}")
        print(f"Restored: {RESTORED_DB}")

        return 0

    except Exception as exc:
        print(f"\nBACKUP VERIFICATION FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
