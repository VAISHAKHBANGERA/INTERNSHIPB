import os
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from dotenv import load_dotenv

load_dotenv()

DEFAULT_ADMIN_URL = "postgresql://postgres:postgres@localhost:5432/postgres"


def _normalize_pg_scheme(dsn: str) -> str:
    """Strip SQLAlchemy driver suffixes (e.g., +psycopg) for raw psycopg/psycopg2 connect()."""
    return dsn.replace("postgresql+psycopg2://", "postgresql://").replace(
        "postgresql+psycopg://", "postgresql://"
    )


def get_admin_db_url() -> str:
    return _normalize_pg_scheme(os.getenv("DATABASE_URL", DEFAULT_ADMIN_URL))


def get_readonly_db_url() -> str:
    explicit = os.getenv("READONLY_DATABASE_URL")
    if explicit:
        return _normalize_pg_scheme(explicit)

    admin_url = get_admin_db_url()
    user = os.getenv("READONLY_DB_USER", "readonly_agent")
    password = os.getenv("READONLY_DB_PASSWORD", "readonly_pass_2026")
    parts = urlsplit(admin_url)
    host_port = parts.hostname or "localhost"
    if parts.port:
        host_port = f"{host_port}:{parts.port}"
    netloc = f"{quote(user)}:{quote(password)}@{host_port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def connect_pg(dsn: str) -> Any:
    """Connect using whichever Postgres driver (psycopg3 or psycopg2) is installed."""
    try:
        import psycopg  # type: ignore

        return psycopg.connect(dsn)
    except ImportError:
        import psycopg2  # type: ignore

        return psycopg2.connect(dsn)
