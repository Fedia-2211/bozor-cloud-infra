"""catalog-api: categories, products, search, stock. Admin endpoints need an admin JWT from auth-api."""
import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import common

log = common.setup_logging()

app = FastAPI(title="Bozor catalog-api", version=common.env("APP_VERSION", "dev"),
              docs_url="/api/catalog/docs", openapi_url="/api/catalog/openapi.json", redoc_url=None)
common.add_request_logging(app, log)

PRODUCT_COLS = ("p.id, p.sku, p.name, p.description, p.price_cents, p.currency, p.stock, "
                "p.image_key, c.slug, c.name")


def product_row(r) -> dict:
    return {"id": r[0], "sku": r[1], "name": r[2], "description": r[3],
            "price": {"amount_cents": r[4], "currency": r[5]}, "stock": r[6],
            "in_stock": r[6] > 0, "image_url": None,   # images arrive with S3 in release v2
            "category": {"slug": r[8], "name": r[9]} if r[8] else None}


# --- auth: verify tokens issued by auth-api (shared JWT_SECRET) -------------
def require_admin(authorization: str = Header(default="")) -> dict:
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    try:
        claims = jwt.decode(authorization[7:], common.env("JWT_SECRET", required=True),
                            algorithms=["HS256"], issuer="bozor-auth",
                            options={"require": ["exp", "iss", "sub"]})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "invalid or expired token") from None
    if claims.get("role") != "admin":
        raise HTTPException(403, "admin only")
    return claims


# --- probes -----------------------------------------------------------------
@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok"}


@app.get("/readyz", include_in_schema=False)
def readyz():
    ok, reason = common.check_ready()
    return JSONResponse({"status": "ready" if ok else "not ready", "reason": reason},
                        status_code=200 if ok else 503)


@app.get("/api/catalog/version")
def version():
    return common.version_info()


# --- public API -------------------------------------------------------------
@app.get("/api/catalog/categories")
def categories():
    with common.pool().connection() as conn:
        rows = conn.execute(
            "SELECT c.slug, c.name, count(p.id) FILTER (WHERE p.active) FROM categories c "
            "LEFT JOIN products p ON p.category_id = c.id GROUP BY c.id ORDER BY c.name").fetchall()
    return [{"slug": r[0], "name": r[1], "products": r[2]} for r in rows]


@app.get("/api/catalog/products")
def list_products(q: str | None = Query(default=None, max_length=100),
                  category: str | None = Query(default=None, max_length=64),
                  page: int = Query(default=1, ge=1, le=1000),
                  page_size: int = Query(default=12, ge=1, le=60)):
    where, args = ["p.active"], []
    if q:
        where.append("(p.name ILIKE %s OR p.description ILIKE %s)")
        like = f"%{q}%"
        args += [like, like]
    if category:
        where.append("c.slug = %s")
        args.append(category)
    sql_where = " AND ".join(where)
    with common.pool().connection() as conn:
        total = conn.execute(f"SELECT count(*) FROM products p LEFT JOIN categories c ON c.id = p.category_id "
                             f"WHERE {sql_where}", args).fetchone()[0]
        rows = conn.execute(
            f"SELECT {PRODUCT_COLS} FROM products p LEFT JOIN categories c ON c.id = p.category_id "
            f"WHERE {sql_where} ORDER BY p.id LIMIT %s OFFSET %s",
            args + [page_size, (page - 1) * page_size]).fetchall()
    return {"items": [product_row(r) for r in rows], "page": page, "page_size": page_size, "total": total}


@app.get("/api/catalog/products/{product_id}")
def get_product(product_id: int):
    with common.pool().connection() as conn:
        r = conn.execute(f"SELECT {PRODUCT_COLS} FROM products p LEFT JOIN categories c "
                         "ON c.id = p.category_id WHERE p.id = %s AND p.active", (product_id,)).fetchone()
    if r is None:
        raise HTTPException(404, "product not found")
    return product_row(r)


# --- admin API --------------------------------------------------------------
class ProductIn(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    price_cents: int = Field(ge=0, le=100_000_000)
    category: str | None = Field(default=None, max_length=64)
    stock: int = Field(default=0, ge=0, le=1_000_000)


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    price_cents: int | None = Field(default=None, ge=0, le=100_000_000)
    stock: int | None = Field(default=None, ge=0, le=1_000_000)
    active: bool | None = None


@app.post("/api/catalog/products", status_code=201)
def create_product(body: ProductIn, admin: dict = Depends(require_admin)):
    with common.pool().connection() as conn:
        cat_id = None
        if body.category:
            row = conn.execute("SELECT id FROM categories WHERE slug = %s", (body.category,)).fetchone()
            if row is None:
                raise HTTPException(400, f"unknown category '{body.category}'")
            cat_id = row[0]
        row = conn.execute(
            "INSERT INTO products (sku, name, description, price_cents, category_id, stock) "
            "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (sku) DO NOTHING RETURNING id",
            (body.sku, body.name, body.description, body.price_cents, cat_id, body.stock)).fetchone()
    if row is None:
        raise HTTPException(409, "a product with this SKU already exists")
    log.info(f"product {row[0]} created by admin {admin['sub']}")
    return get_product(row[0])


@app.patch("/api/catalog/products/{product_id}")
def update_product(product_id: int, body: ProductPatch, admin: dict = Depends(require_admin)):
    changes = body.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(400, "nothing to change")
    sets = ", ".join(f"{k} = %s" for k in changes) + ", updated_at = now()"
    with common.pool().connection() as conn:
        row = conn.execute(f"UPDATE products SET {sets} WHERE id = %s RETURNING id",
                           list(changes.values()) + [product_id]).fetchone()
    if row is None:
        raise HTTPException(404, "product not found")
    log.info(f"product {product_id} updated by admin {admin['sub']}: {sorted(changes)}")
    if changes.get("active") is False:
        return {"id": product_id, "active": False}
    return get_product(product_id)
