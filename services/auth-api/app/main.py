"""auth-api: sign-up, login, who-am-I. Issues JWTs that the other services verify."""
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import common, security

log = common.setup_logging()

app = FastAPI(title="Bozor auth-api", version=common.env("APP_VERSION", "dev"),
              docs_url="/api/auth/docs", openapi_url="/api/auth/openapi.json", redoc_url=None)
common.add_request_logging(app, log)


def jwt_secret() -> str:
    return common.env("JWT_SECRET", required=True)


def ttl() -> int:
    return int(common.env("JWT_TTL_MINUTES", "60"))


# --- rate limit on login (active only when REDIS_URL is set; release v2) ----
_redis = None


def login_allowed(ip: str) -> bool:
    global _redis
    url = common.env("REDIS_URL")
    if not url:
        return True
    try:
        if _redis is None:
            import redis
            _redis = redis.Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
        key = f"auth:login-fail:{ip}"
        return int(_redis.get(key) or 0) < int(common.env("LOGIN_MAX_FAILURES", "10"))
    except Exception as exc:  # noqa: BLE001 - Redis down must not block logins
        log.warning(f"rate limiter unavailable, allowing login: {exc}")
        return True


def record_failure(ip: str) -> None:
    if _redis is None:
        return
    try:
        key = f"auth:login-fail:{ip}"
        pipe = _redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, int(common.env("LOGIN_BLOCK_SECONDS", "900")))
        pipe.execute()
    except Exception:  # noqa: BLE001
        pass


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


# --- probes -----------------------------------------------------------------
@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok"}


@app.get("/readyz", include_in_schema=False)
def readyz():
    ok, reason = common.check_ready()
    return JSONResponse({"status": "ready" if ok else "not ready", "reason": reason},
                        status_code=200 if ok else 503)


@app.get("/api/auth/version")
def version():
    return common.version_info()


# --- API --------------------------------------------------------------------
class Credentials(BaseModel):
    email: str
    password: str


@app.post("/api/auth/register", status_code=201)
def register(body: Credentials):
    email = body.email.strip().lower()
    if err := security.validate_credentials(email, body.password):
        raise HTTPException(400, err)
    hashed = security.hash_password(body.password)
    with common.pool().connection() as conn:
        row = conn.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, %s) "
            "ON CONFLICT (email) DO NOTHING RETURNING id, email, role", (email, hashed)).fetchone()
    if row is None:
        raise HTTPException(409, "an account with this email already exists")
    log.info("user registered", extra={"user_id": row[0]})
    return {"id": row[0], "email": row[1], "role": row[2]}


@app.post("/api/auth/login")
def login(body: Credentials, request: Request):
    ip = client_ip(request)
    if not login_allowed(ip):
        raise HTTPException(429, "too many failed logins, try again later")
    email = body.email.strip().lower()
    with common.pool().connection() as conn:
        row = conn.execute("SELECT id, email, password_hash, role FROM users WHERE email = %s",
                           (email,)).fetchone()
    if row is None or not security.verify_password(body.password, row[2]):
        record_failure(ip)
        raise HTTPException(401, "wrong email or password")   # same message either way
    token = security.make_token(row[0], row[1], row[3], jwt_secret(), ttl())
    return {"access_token": token, "token_type": "bearer", "expires_in": ttl() * 60,
            "user": {"id": row[0], "email": row[1], "role": row[3]}}


@app.get("/api/auth/me")
def me(authorization: str = Header(default="")):
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    try:
        claims = security.read_token(authorization[7:], jwt_secret())
    except Exception:  # noqa: BLE001
        raise HTTPException(401, "invalid or expired token") from None
    return {"id": int(claims["sub"]), "email": claims["email"], "role": claims["role"]}
