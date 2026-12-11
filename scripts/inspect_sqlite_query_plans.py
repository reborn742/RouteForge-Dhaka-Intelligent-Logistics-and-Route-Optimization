
from pathlib import Path

from sqlalchemy import text

from app.db.session import engine


TABLES = (
    "deliveries",
    "delivery_assignments",
    "dispatch_runs",
    "route_stops",
)

QUERIES = {
    "Delivery listing: newest 100": (
        """
        SELECT id
        FROM deliveries
        ORDER BY created_at DESC, id DESC
        LIMIT 100
        """,
        {},
    ),
    "Delivery listing: status and priority": (
        """
        SELECT id
        FROM deliveries
        WHERE status = :status AND priority = :priority
        ORDER BY created_at DESC, id DESC
        LIMIT 100
        """,
        {"status": "pending", "priority": 3},
    ),
    "Dispatch listing: newest 50": (
        """
        SELECT id
        FROM dispatch_runs
        ORDER BY created_at DESC, id DESC
        LIMIT 50
        """,
        {},
    ),
    "Dispatch listing: status filter": (
        """
        SELECT id
        FROM dispatch_runs
        WHERE status = :status
        ORDER BY created_at DESC, id DESC
        LIMIT 50
        """,
        {"status": "in_progress"},
    ),
    "Dispatch listing: vehicle and status filters": (
        """
        SELECT id
        FROM dispatch_runs
        WHERE vehicle_id = :vehicle_id AND status = :status
        ORDER BY created_at DESC, id DESC
        LIMIT 50
        """,
        {"vehicle_id": 1, "status": "in_progress"},
    ),
    "Active assignment lookup": (
        """
        SELECT id
        FROM delivery_assignments
        WHERE delivery_id = :delivery_id
          AND status IN ('assigned', 'in_progress')
        LIMIT 1
        """,
        {"delivery_id": 1},
    ),
    "Assignments by dispatch run": (
        """
        SELECT id
        FROM delivery_assignments
        WHERE dispatch_run_id = :dispatch_run_id
        ORDER BY id
        """,
        {"dispatch_run_id": 1},
    ),
    "All route stops ordered by sequence": (
        """
        SELECT id
        FROM route_stops
        WHERE dispatch_run_id = :dispatch_run_id
        ORDER BY sequence, id
        """,
        {"dispatch_run_id": 1},
    ),
    "Executable route stops ordered by sequence": (
        """
        SELECT id
        FROM route_stops
        WHERE dispatch_run_id = :dispatch_run_id
          AND status != 'cancelled'
        ORDER BY sequence, id
        """,
        {"dispatch_run_id": 1},
    ),
    "Route stops by dispatch and status": (
        """
        SELECT id
        FROM route_stops
        WHERE dispatch_run_id = :dispatch_run_id
          AND status = :status
        ORDER BY sequence
        """,
        {"dispatch_run_id": 1, "status": "pending"},
    ),
    "Route stops by dispatch and assignment": (
        """
        SELECT id
        FROM route_stops
        WHERE dispatch_run_id = :dispatch_run_id
          AND assignment_id IN (1, 2)
        ORDER BY id
        """,
        {"dispatch_run_id": 1},
    ),
    "Delivery status aggregation": (
        """
        SELECT status, COUNT(*)
        FROM deliveries
        GROUP BY status
        """,
        {},
    ),
    "Dispatch status aggregation": (
        """
        SELECT status, COUNT(*)
        FROM dispatch_runs
        GROUP BY status
        """,
        {},
    ),
    "Completed dispatch route analytics": (
        """
        SELECT total_distance_m, optimization_algorithm
        FROM dispatch_runs
        WHERE status = 'completed'
        """,
        {},
    ),
    "Completed route-stop analytics": (
        """
        SELECT arrived_at, completed_at
        FROM route_stops
        WHERE status = 'completed'
        """,
        {},
    ),
    "Dispatch trend date range": (
        """
        SELECT created_at
        FROM dispatch_runs
        WHERE created_at >= :start_date
          AND created_at < :end_date
        """,
        {
            "start_date": "2026-01-01",
            "end_date": "2027-01-01",
        },
    ),
    "Delivery trend date range": (
        """
        SELECT created_at
        FROM deliveries
        WHERE created_at >= :start_date
          AND created_at < :end_date
        """,
        {
            "start_date": "2026-01-01",
            "end_date": "2027-01-01",
        },
    ),
    "Completed stop trend date range": (
        """
        SELECT completed_at
        FROM route_stops
        WHERE status = 'completed'
          AND completed_at IS NOT NULL
          AND completed_at >= :start_date
          AND completed_at < :end_date
        """,
        {
            "start_date": "2026-01-01",
            "end_date": "2027-01-01",
        },
    ),
}


def print_database_information(connection) -> None:
    database_path = engine.url.database

    print("DATABASE:", database_path)
    print("BACKEND:", engine.url.get_backend_name())

    if database_path:
        path = Path(database_path)

        if path.exists():
            print("DATABASE SIZE:", f"{path.stat().st_size:,} bytes")
        else:
            print("DATABASE FILE: path not found from current working directory")


def print_table_counts(connection) -> None:
    print("\n=== TABLE ROW COUNTS ===")

    for table in TABLES:
        count = connection.execute(
            text(f"SELECT COUNT(*) FROM {table}")
        ).scalar_one()

        print(f"{table}: {count:,}")


def print_indexes(connection) -> None:
    print("\n=== EXISTING INDEXES ===")

    for table in TABLES:
        print(f"\n[{table}]")

        indexes = connection.execute(
            text(f"PRAGMA index_list('{table}')")
        ).mappings().all()

        if not indexes:
            print("  No indexes found.")
            continue

        for index in indexes:
            index_name = index["name"]

            columns = connection.execute(
                text(f"PRAGMA index_info('{index_name}')")
            ).mappings().all()

            column_names = [
                item["name"] for item in columns
            ]

            print(
                f"  {index_name}: {column_names}; "
                f"unique={index['unique']}; "
                f"partial={index['partial']}"
            )


def print_query_plans(connection) -> None:
    print("\n=== QUERY PLANS ===")

    for name, (sql, parameters) in QUERIES.items():
        print(f"\n[{name}]")

        plan = connection.execute(
            text("EXPLAIN QUERY PLAN " + sql),
            parameters,
        ).mappings().all()

        for row in plan:
            print(" ", row["detail"])


def main() -> None:
    if engine.dialect.name != "sqlite":
        raise RuntimeError(
            "This inspection script is intended for SQLite only."
        )

    with engine.connect() as connection:
        print_database_information(connection)
        print_table_counts(connection)
        print_indexes(connection)
        print_query_plans(connection)

    print("\nInspection completed. No database records were modified.")


if __name__ == "__main__":
    main()
