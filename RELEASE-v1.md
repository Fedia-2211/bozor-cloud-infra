# Bozor release v1: requirements for DevOps

**From:** Dev team  **To:** DevOps (Firdavs)  **Target:** Day 2 of the project plan

v1 is the storefront without a cart: customers browse, search and sign up; an admin
manages products and stock. Cart, checkout, RabbitMQ, Redis and S3 come in v2.

---

## 1. What we ship

| Component | Source | Container port | Runs as |
| --- | --- | --- | --- |
| `web` | `web/` | 8080 | uid 101 (nginx-unprivileged) |
| `auth-api` | `services/auth-api/` | 8000 | uid 10001 |
| `catalog-api` | `services/catalog-api/` | 8000 | uid 10001 |

Build each image from its folder and push it to **ECR**, one repository per service:
`bozor/web`, `bozor/auth-api`, `bozor/catalog-api`. Tag with the Git commit SHA; we will
always tell you which SHA a release is. Pass `--build-arg GIT_SHA=<sha>` so `/version` shows it.

## 2. Routing (your Ingress)

| Path | Goes to | Notes |
| --- | --- | --- |
| `/api/auth/*` | auth-api:8000 | **no path rewrite**: the API expects the full path |
| `/api/catalog/*` | catalog-api:8000 | **no path rewrite** |
| everything else | web:8080 | the web serves `index.html` for unknown paths |

- **HTTPS only**; plain HTTP must redirect to HTTPS.
- Pass the client IP in `X-Forwarded-For`. From v2, login rate limiting depends on it.
- API docs (for you and QA): `/api/auth/docs`, `/api/catalog/docs`.

## 3. Health endpoints

| Service | Liveness | Readiness | Readiness fails when |
| --- | --- | --- | --- |
| auth-api, catalog-api | `GET /healthz` (never touches the DB) | `GET /readyz` | DB unreachable, **or migrations not applied** (body says which) |
| web | `GET /healthz` | `GET /healthz` | nginx down |

A new API version stays **not ready** until its migrations have run. That is on purpose.

## 4. Database

- PostgreSQL 16, one database `bozor`. In the cluster for now; Amazon RDS from v3.
- One user that can create tables (migrations need it). Separate users per service: later.
- The schema is owned by migrations inside each image. **Never** create tables by hand.

## 5. One-off jobs (run them, in this order, for every release)

| Job | Image | Command | When |
| --- | --- | --- | --- |
| auth migrate | auth-api | `python -m app.migrate` | before new auth-api pods; also creates/updates the admin account |
| catalog migrate | catalog-api | `python -m app.migrate` | before new catalog-api pods |
| catalog seed | catalog-api | `python -m app.seed` | first install only (demo products). Safe to rerun |

Running a migration twice, or two copies at once, is safe (we use a database lock).

## 6. Configuration

All configuration is environment variables. **Secrets** must come from a Kubernetes
Secret (later: AWS Secrets Manager), never from Git or the image.

| Variable | auth-api | catalog-api | Secret? | Example / notes |
| --- | --- | --- | --- | --- |
| `DB_HOST` | yes | yes | no | the database Service name |
| `DB_PORT` | yes | yes | no | `5432` |
| `DB_NAME` | yes | yes | no | `bozor` |
| `DB_USER` | yes | yes | no | `bozor` |
| `DB_PASSWORD` | yes | yes | **yes** | |
| `DB_SSLMODE` | optional | optional | no | `prefer` now; `require` with RDS (v3) |
| `JWT_SECRET` | yes | yes | **yes** | **must be identical in both services**, 32+ random characters. Changing it logs everybody out |
| `JWT_TTL_MINUTES` | optional | — | no | default `60` |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | migrate Job only | — | **yes** (password) | do NOT give these to the running API |
| `LOG_LEVEL` | optional | optional | no | `INFO` |
| `APP_VERSION` | optional | optional | no | e.g. `v1.0.0`, shown at `/version` |
| `DB_POOL_SIZE` | optional | optional | no | default `5` connections per worker |

## 7. Capacity (measured by us; please measure again in the cluster)

| Service | Memory | CPU | Notes |
| --- | --- | --- | --- |
| auth-api | ~70 MiB per worker process (~150–200 MiB per pod with 2 workers) | login costs ~0.25 s of CPU (bcrypt is slow on purpose) | CPU-heavy under login load |
| catalog-api | ~70 MiB per worker process | light | |
| web | ~10 MiB | very light | |

- All three are **stateless**: run 2+ replicas of each for zero-downtime rollouts.
- Database connections: replicas × 2 workers × `DB_POOL_SIZE`. Check this fits the
  database's `max_connections` (RDS small instances have a low limit).

## 8. Security we expect from the platform

- HTTPS with a valid certificate; HTTP redirects.
- Containers stay non-root; `allowPrivilegeEscalation: false`. The APIs write nothing to
  disk, so a read-only root filesystem should work (give them an `emptyDir` at `/tmp`). Please test it.
- Only `web`, `auth-api` and `catalog-api` are reachable through the Ingress; the
  database is reachable only from the two APIs.
- Images pulled from ECR with scan-on-push. Tell us about CRITICAL findings.

## 9. Acceptance criteria (QA checks these on `https://shop.<your-domain>`)

1. The catalog shows 30 demo products in 6 categories; search "tea" finds 2.
2. A new customer can sign up and log in; logging in with a wrong password shows an error.
3. The admin can log in, sees **Admin** in the menu, changes the stock of a product, and the storefront shows the new stock.
4. A customer token cannot create products (403); `/api/auth/docs` and `/api/catalog/docs` open.
5. `kubectl rollout restart` of any service causes **no failed requests**.
6. Deleting the database pod loses no data.

## 10. Things we did not decide: ask us

We expect questions; good questions are part of the job. For example:
how many replicas, which resource limits, where logs go, how the admin password is
rotated. If something in this document is unclear or seems wrong, send us a question
before you deploy.

## 11. What we need back from you

- `k8s/` manifests (or Helm later) in **your** infra repo, not in this repo
- `DEPLOY.md`: how to deploy this release and how to roll it back
- `docs/connections.md`: the connection map for v1
