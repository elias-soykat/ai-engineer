"""SQLAlchemy 2.0 database engine, session management, and schema initialization."""

from collections.abc import Generator
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def normalize_sqlalchemy_url(url: str) -> str:
    """Ensure Postgres URLs use the psycopg v3 SQLAlchemy dialect."""
    cleaned = url.strip().strip('"').strip("'")
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned.removeprefix("postgres://")
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned.removeprefix("postgresql://")
    return cleaned


def create_db_engine(database_url: str | None = None):
    """Create a SQLAlchemy engine tuned for Neon Postgres (pooled) or local SQLite."""
    raw_url = database_url or get_settings().database_url
    url = normalize_sqlalchemy_url(raw_url)

    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False}, future=True)

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.close()

        return engine

    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(target_engine=None) -> None:
    """Create database tables using direct (unpooled) connection when configured for Neon Postgres."""
    import backend.models  # noqa: F401

    if target_engine is not None:
        Base.metadata.create_all(bind=target_engine)
        return

    settings = get_settings()
    if settings.is_postgres and settings.database_url_unpooled:
        direct_engine = create_db_engine(settings.database_url_unpooled)
        try:
            Base.metadata.create_all(bind=direct_engine)
        finally:
            direct_engine.dispose()
    else:
        Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
