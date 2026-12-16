CREATE TABLE IF NOT EXISTS categories (
    id    bigserial PRIMARY KEY,
    slug  text NOT NULL UNIQUE,
    name  text NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id           bigserial PRIMARY KEY,
    sku          text NOT NULL UNIQUE,
    name         text NOT NULL,
    description  text NOT NULL DEFAULT '',
    price_cents  integer NOT NULL CHECK (price_cents >= 0),
    currency     text NOT NULL DEFAULT 'TJS',
    category_id  bigint REFERENCES categories(id),
    stock        integer NOT NULL DEFAULT 0 CHECK (stock >= 0),
    image_key    text,
    active       boolean NOT NULL DEFAULT true,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS products_category_idx ON products (category_id) WHERE active;
CREATE INDEX IF NOT EXISTS products_name_idx ON products (lower(name));
