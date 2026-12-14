import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool


def make_app_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in url or url == "sqlite://":
            kwargs["poolclass"] = StaticPool  # keep one in-memory DB across threads (tests)
        return create_engine(url, future=True, **kwargs)
    if os.environ.get("VERCEL"):
        # Serverless: every instance would hold its own pool and exhaust Postgres. Open/close per request and
        # let the database's pooler (Neon "-pooler" host / PgBouncer) do the pooling.
        return create_engine(url, future=True, poolclass=NullPool)
    return create_engine(url, future=True, pool_pre_ping=True, pool_size=5, max_overflow=10, pool_recycle=1800)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
