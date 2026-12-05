"""`python -m app.seed`: load demo categories and products. Safe to run again
(existing SKUs are left alone, so admin edits to stock/prices are kept)."""
import json
from pathlib import Path

import psycopg

from . import common

log = common.setup_logging()

if __name__ == "__main__":
    data = json.loads((Path(__file__).parent / "seed_data.json").read_text())
    with psycopg.connect(common.db_conninfo(), autocommit=True) as conn:
        for c in data["categories"]:
            conn.execute("INSERT INTO categories (slug, name) VALUES (%s, %s) ON CONFLICT (slug) DO NOTHING",
                         (c["slug"], c["name"]))
        added = 0
        for p in data["products"]:
            cur = conn.execute(
                "INSERT INTO products (sku, name, description, price_cents, category_id, stock) "
                "SELECT %s, %s, %s, %s, id, %s FROM categories WHERE slug = %s "
                "ON CONFLICT (sku) DO NOTHING",
                (p["sku"], p["name"], p["description"], p["price_cents"], p["stock"], p["category"]))
            added += cur.rowcount
    log.info(f"seed done: {added} new products, {len(data['products']) - added} already present")
