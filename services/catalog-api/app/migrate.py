"""`python -m app.migrate`: apply catalog-api's database migrations.
Run once per release, before the new pods start (e.g. a Kubernetes Job)."""
from . import common

log = common.setup_logging()

if __name__ == "__main__":
    common.run_migrations(log)
