CREATE TABLE IF NOT EXISTS products_table (
    id TEXT,
    name TEXT NOT NULL,
    brand TEXT,
    category TEXT,
    price DOUBLE PRECISION,
    mrp DOUBLE PRECISION,
    unit TEXT,
    in_stock BOOLEAN NOT NULL DEFAULT TRUE,
    image_url TEXT,
    scraped_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (name, price)
);
