"""Shared plumbing: config from env, JSON logs, a lazy DB pool, migrations.

The same file exists in every Bozor service (services are deployed
independently, so they do not share a library at runtime).
"""
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path

from psycopg_pool import ConnectionPool

SERVICE = os.environ.get("SERVICE_NAME", "unknown")


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------
def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    value = os.environ.get(name, default)
    if required and not value:
        raise RuntimeError(f"missing required environment variable {name}")
    return value


def db_conninfo() -> str:
    return (
        f"host={env('DB_HOST', 'localhost')} port={env('DB_PORT', '5432')} "
        f"dbname={env('DB_NAME', 'bozor')} user={env('DB_USER', 'bozor')} "
        f"password={env('DB_PASSWORD', '')} sslmode={env('DB_SSLMODE', 'prefer')} "
        f"connect_timeout=3 application_name={SERVICE}"
    )


# --------------------------------------------------------------------------
# Logging: one JSON object per line on stdout
# --------------------------------------------------------------------------
class JsonFormatter(logging.Formatter):
    EXTRA = ("request_id", "method", "path", "status", "ms", "user_id")

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "service": SERVICE,
            "msg": record.getMessage(),
        }
        for key in self.EXTRA:
            if hasattr(record, key):
                entry[key] = getattr(record, key)
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry)


def setup_logging() -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(env("LOG_LEVEL", "INFO").upper())
    for noisy in ("uvicorn.access",):
        logging.getLogger(noisy).disabled = True
    return logging.getLogger(SERVICE)


def add_request_logging(app, log: logging.Logger) -> None:
    """Access log + X-Request-ID, so one request can be followed across services."""
    from starlette.middleware.base import BaseHTTPMiddleware

    class RequestLog(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
            start = time.monotonic()
            response = await call_next(request)
            response.headers["X-Request-ID"] = rid
            if request.url.path not in ("/healthz", "/readyz"):
                log.info("request", extra={
                    "request_id": rid, "method": request.method, "path": request.url.path,
                    "status": response.status_code, "ms": round((time.monotonic() - start) * 1000, 1)})
            return response

    app.add_middleware(RequestLog)


# --------------------------------------------------------------------------
# Database: the pool opens lazily, so the process starts (and /healthz
# answers) even when the database is down. /readyz tells the truth.
# --------------------------------------------------------------------------
_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(db_conninfo(), min_size=1, max_size=int(env("DB_POOL_SIZE", "5")),
                               open=False, kwargs={"autocommit": True})
        _pool.open(wait=False)
    return _pool


def migrations_table() -> str:
    return SERVICE.replace("-", "_") + "_schema_migrations"


def migration_files() -> list[Path]:
    return sorted((Path(__file__).parent / "migrations").glob("*.sql"))


def check_ready() -> tuple[bool, str]:
    """Ready = database answers AND all migrations of this version are applied."""
    try:
        with pool().connection(timeout=3) as conn:
            rows = conn.execute(f"SELECT version FROM {migrations_table()}").fetchall()
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        if "does not exist" in msg:
            return False, "migrations have not been run"
        return False, f"database unavailable: {msg}"
    applied = {r[0] for r in rows}
    missing = [f.stem for f in migration_files() if f.stem not in applied]
    if missing:
        return False, f"migrations pending: {', '.join(missing)}"
    return True, "ready"


def run_migrations(log: logging.Logger) -> None:
    """Apply pending SQL files once. Safe if two copies run at the same time
    (a Postgres advisory lock lets only one of them work)."""
    import psycopg

    table = migrations_table()
    with psycopg.connect(db_conninfo(), autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(hashtext(%s))", (table,))
        try:
            conn.execute(f"CREATE TABLE IF NOT EXISTS {table} ("
                         "version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
            applied = {r[0] for r in conn.execute(f"SELECT version FROM {table}").fetchall()}
            for f in migration_files():
                if f.stem in applied:
                    continue
                log.info(f"applying migration {f.stem}")
                with conn.transaction():
                    conn.execute(f.read_text())
                    conn.execute(f"INSERT INTO {table} (version) VALUES (%s)", (f.stem,))
            log.info("migrations up to date")
        finally:
            conn.execute("SELECT pg_advisory_unlock(hashtext(%s))", (table,))


def version_info() -> dict:
    return {"service": SERVICE, "version": env("APP_VERSION", "dev"),
            "commit": env("GIT_SHA", "unknown"), "hostname": os.uname().nodename}
