"""`python -m app.migrate`: apply database migrations, then make sure the admin exists.

Run this ONCE per release, before the new pods start (e.g. as a Kubernetes Job).
ADMIN_EMAIL / ADMIN_PASSWORD are needed only here, never by the running API.
"""
import psycopg

from . import common, security

log = common.setup_logging()


def ensure_admin() -> None:
    email = (common.env("ADMIN_EMAIL") or "").strip().lower()
    password = common.env("ADMIN_PASSWORD") or ""
    if not email:
        log.info("ADMIN_EMAIL not set, no admin account created")
        return
    if err := security.validate_credentials(email, password):
        raise SystemExit(f"ADMIN_PASSWORD/ADMIN_EMAIL invalid: {err}")
    with psycopg.connect(common.db_conninfo(), autocommit=True) as conn:
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'admin') "
            "ON CONFLICT (email) DO UPDATE SET role = 'admin' RETURNING id",
            (email, security.hash_password(password)))
        log.info(f"admin account ready: {email} (id {cur.fetchone()[0]})")


if __name__ == "__main__":
    common.run_migrations(log)
    ensure_admin()
