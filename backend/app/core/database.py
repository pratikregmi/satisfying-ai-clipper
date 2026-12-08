
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.app.core.config import settings

DATABASE_URL = settings.database_url
IS_SQLITE = DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    settings.data_dir.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if IS_SQLITE else {},
)

# Milliseconds a connection waits for a write lock before failing.
SQLITE_BUSY_TIMEOUT_MS = 30_000


def configure_sqlite_connection(dbapi_connection, _connection_record=None) -> None:
    """Per-connection SQLite settings.

    - foreign_keys: SQLite ignores FOREIGN KEY / ON DELETE CASCADE unless
      enabled on every connection.
    - WAL: readers no longer block the writer (and vice versa), so the
      dashboard can poll while the pipeline writes. Persistent per file.
    - busy_timeout: wait for a lock instead of "database is locked".
    - synchronous=NORMAL: the recommended durability level for WAL.
    """
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
    finally:
        cursor.close()


if IS_SQLITE:
    event.listen(engine, "connect", configure_sqlite_connection)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
