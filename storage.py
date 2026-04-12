import json
import psycopg
from datetime import datetime, timezone


from models import Product

DEFAULT_DATABASE_URL = "postgresql://postgres:admin@localhost:5432/scraper_db"


def get_connection():
    return psycopg.connect(DEFAULT_DATABASE_URL)


def _normalize_scraped_at(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _row_to_product_dict(row: tuple) -> dict:
    return {
        "id": row[0],
        "name": row[1],
        "brand": row[2],
        "category": row[3],
        "price": row[4],
        "mrp": row[5],
        "unit": row[6],
        "in_stock": row[7],
        "image_url": row[8],
        "scraped_at": row[9].isoformat(),
    }


def load_products() -> list[dict]:
    """Load products from PostgreSQL."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT id, name, brand, category, price, mrp, unit, in_stock, image_url, scraped_at
                FROM products_table
                ORDER BY scraped_at DESC, name ASC
                """
            )
            rows = cur.fetchall()
    return [_row_to_product_dict(row) for row in rows]


def save_products(products: list[Product]) -> int:
    """Insert products into PostgreSQL. Returns number of newly inserted rows."""
    
    inserted = 0
    with get_connection() as conn:
        with conn.cursor() as cur:
            for product in products:
                payload = product.model_dump()
                cur.execute(
                    f"""
                    INSERT INTO products_table
                        (id, name, brand, category, price, mrp, unit, in_stock, image_url, scraped_at)
                    VALUES
                        (%(id)s, %(name)s, %(brand)s, %(category)s, %(price)s, %(mrp)s, %(unit)s, %(in_stock)s, %(image_url)s, %(scraped_at)s)
                    ON CONFLICT (name, price) DO NOTHING
                    """,
                    {
                        **payload,
                        "scraped_at": _normalize_scraped_at(payload["scraped_at"]),
                    },
                )
                inserted += cur.rowcount
        conn.commit()
    return inserted


def clear_products() -> None:
    """Delete all products from PostgreSQL."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"TRUNCATE TABLE products_table")
        conn.commit()


def export_products_json() -> str:
    """Return all products as a JSON string."""
    return json.dumps(load_products(), indent=2, ensure_ascii=False)


def get_stats() -> dict:
    """Get PostgreSQL storage stats."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT COUNT(*), MAX(scraped_at)
                FROM products_table
                """
            )
            total_products, last_updated = cur.fetchone()

    return {
        "total_products": total_products,
        "storage": "postgresql",
        "table_name": "products_table",
        "last_updated": last_updated.isoformat() if last_updated else None,
    }
