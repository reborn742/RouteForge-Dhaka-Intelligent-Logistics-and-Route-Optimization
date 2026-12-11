
from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


settings = get_settings()
database_url = make_url(settings.database_url)

connect_args: dict[str, object] = {}

if database_url.get_backend_name() == "sqlite":
    connect_args["check_same_thread"] = False

    if database_url.database and database_url.database != ":memory:":
        # Resolve relative SQLite paths against the RouteForge project root,
        # not the current working directory.
        project_root = Path(__file__).resolve().parents[3]
        database_path = Path(database_url.database)

        if not database_path.is_absolute():
            database_path = project_root / database_path

        database_path = database_path.resolve()
        database_path.parent.mkdir(parents=True, exist_ok=True)

        database_url = database_url.set(
            database=str(database_path)
        )


engine = create_engine(
    database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
)


if database_url.get_backend_name() == "sqlite":

    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(
        dbapi_connection: object,
        connection_record: object,
    ) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    class_=Session,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """Provide one database session per request."""
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
