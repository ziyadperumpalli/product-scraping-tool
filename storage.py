import json
import os
from datetime import datetime
from typing import Optional
from models import Product

PRODUCTS_FILE = "products.json"


def load_products(file_path: str = PRODUCTS_FILE) -> list[dict]:
    """Load products from the JSON file."""
    if not os.path.exists(file_path):
        return []
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, IOError):
        return []


def save_products(products: list[Product], file_path: str = PRODUCTS_FILE, append: bool = False) -> int:
    """Save products to a JSON file. Returns count saved."""
    existing: list[dict] = load_products(file_path) if append else []

    # Deduplicate by product name + price
    seen = {(p["name"], p.get("price")) for p in existing}
    new_products = []
    for p in products:
        key = (p.name, p.price)
        if key not in seen:
            seen.add(key)
            new_products.append(p.model_dump())

    all_products = existing + new_products

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(all_products, f, indent=2, ensure_ascii=False)

    return len(new_products)


def clear_products(file_path: str = PRODUCTS_FILE) -> None:
    """Clear all products from the JSON file."""
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump([], f)


def get_stats(file_path: str = PRODUCTS_FILE) -> dict:
    """Get storage stats."""
    products = load_products(file_path)
    last_updated = None
    if os.path.exists(file_path):
        mtime = os.path.getmtime(file_path)
        last_updated = datetime.utcfromtimestamp(mtime).isoformat()
    return {
        "total_products": len(products),
        "file_path": file_path,
        "last_updated": last_updated,
        "file_size_kb": round(os.path.getsize(file_path) / 1024, 2) if os.path.exists(file_path) else 0,
    }
