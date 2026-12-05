# Bozor

An online store: catalog, search, accounts, admin. Built as microservices so it can be
deployed, scaled and reused in other projects.

| Service | Tech | Purpose |
| --- | --- | --- |
| `web` | nginx + plain JavaScript | storefront and admin page |
| `auth-api` | Python, FastAPI | sign-up, login, JWT tokens, roles |
| `catalog-api` | Python, FastAPI | categories, products, search, stock |

Release notes for operators: [`RELEASE-v1.md`](RELEASE-v1.md).

## Run it locally

```bash
cp .env.example .env          # set your own values
docker compose up --build
# open http://localhost:8080
```

## Run the tests

```bash
cd services/auth-api && pip install -r requirements-dev.txt && pytest
cd ../catalog-api   && pip install -r requirements-dev.txt && pytest
```
The unit tests need no database.

## Conventions every service follows

- Config only from environment variables
- JSON logs on stdout, with an `X-Request-ID` you can follow across services
- `/healthz` (alive), `/readyz` (database + migrations ready), `/api/<service>/version`
- Schema changes only through `python -m app.migrate` (safe to run twice)
- Runs as a non-root user

