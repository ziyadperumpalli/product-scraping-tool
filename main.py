"""
Blinkit Product Scraper — FastAPI Application
"""

import logging
import time
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from models import Product, ScrapeRequest, ScrapeResponse, ProductsResponse
from storage import (
    clear_products,
    export_products_json,
    get_stats,
    load_products,
    save_products,
)
from scraper.blinkit import BlinkitScraper

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Blinkit Product Scraper API",
    description=(
        "A FastAPI-powered scraper that extracts product data from Blinkit "
        "using Playwright (headless Chromium). Products are stored in a PostgreSQL database.\n\n"
        "⚠️ **For educational/research use only.** Respect Blinkit's Terms of Service."
    ),
    version="1.0.0",
    contact={
        "name": "Scraper API",
        "url": "http://localhost:8000/docs",
    },
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# In-memory scrape state
# ---------------------------------------------------------------------------
_scrape_state: dict = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "error": None,
    "last_count": 0,
}

# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/", tags=["Info"])
async def root():
    """API overview and quick links."""
    return {
        "name": "Blinkit Product Scraper API",
        "version": "1.0.0",
        "docs": "/docs",
        "endpoints": {
            "scrape_products": "POST /scrape",
            "list_products": "GET /products",
            "scrape_status": "GET /scrape/status",
            "download_export": "GET /products/download",
            "clear_products": "DELETE /products",
            "health": "GET /health",
            "stats": "GET /stats",
        },
    }


@app.get("/health", tags=["Info"])
async def health():
    """Health check endpoint."""
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}


@app.get("/stats", tags=["Info"])
async def stats():
    """Return storage stats (product count, file size, last updated)."""
    return get_stats()


@app.post("/scrape", response_model=ScrapeResponse, tags=["Scraper"])
async def scrape(req: ScrapeRequest):
    """
    Trigger a product scraping job.

    - **pincode**: Indian pincode for delivery location (required), e.g. `673001` (Kozhikode)
    - **query**: Product search keyword or category name, e.g. `milk`, `bread`, `chips`, `fruits`, `vegetables` (optional — scrapes homepage if omitted)
    - **headless**: Run browser headless (default true)

    The scrape runs **asynchronously** in the background. Poll `/scrape/status` to track progress.
    """
    if _scrape_state["running"]:
        raise HTTPException(
            status_code=409,
            detail="A scrape is already running. Check /scrape/status for progress.",
        )

    start = time.time()

    # Run synchronously for simplicity (so user gets result immediately for small scrapes)
    try:
        scraper = BlinkitScraper(
            pincode=req.pincode,
            headless=req.headless
        )

        _scrape_state["running"] = True
        _scrape_state["started_at"] = datetime.utcnow().isoformat()
        _scrape_state["error"] = None


        raw_products = await scraper.scrape_category(req.query)

        products = [Product(**p) for p in raw_products]
        new_count = save_products(products)
        total = get_stats()["total_products"]
        duration = round(time.time() - start, 2)

        _scrape_state["last_count"] = new_count
        _scrape_state["running"] = False
        _scrape_state["finished_at"] = datetime.utcnow().isoformat()

        return ScrapeResponse(
            status="completed",
            message=f"Scraped {len(products)} products ({new_count} new). Total stored: {total}.",
            products_count=new_count,
            storage="postgresql",
            duration_seconds=duration,
        )

    except Exception as e:
        _scrape_state["running"] = False
        _scrape_state["error"] = str(e)
        _scrape_state["finished_at"] = datetime.utcnow().isoformat()
        logger.error(f"/scrape error: {e}")
        raise HTTPException(status_code=500, detail=f"Scraping failed: {str(e)}")


@app.get("/scrape/status", tags=["Scraper"])
async def scrape_status():
    """Check the status of the current or last scrape job."""
    return _scrape_state


@app.get("/products", response_model=ProductsResponse, tags=["Products"])
async def get_products(
    search: Optional[str] = Query(None, description="Filter by product name"),
    category: Optional[str] = Query(None, description="Filter by category"),
    brand: Optional[str] = Query(None, description="Filter by brand"),
    in_stock: Optional[bool] = Query(None, description="Filter by availability"),
    min_price: Optional[float] = Query(None, description="Minimum price"),
    max_price: Optional[float] = Query(None, description="Maximum price"),
    limit: int = Query(100, ge=1, le=1000, description="Number of results to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
):
    """
    List all scraped products with optional filters.

    Supported filters: `search`, `category`, `brand`, `in_stock`, `min_price`, `max_price`.
    Pagination: `limit` + `offset`.
    """
    raw = load_products()
    products = [Product(**p) for p in raw]

    # Apply filters
    if search:
        q = search.lower()
        products = [p for p in products if q in (p.name or "").lower()]
    if category:
        q = category.lower()
        products = [p for p in products if q in (p.category or "").lower()]
    if brand:
        q = brand.lower()
        products = [p for p in products if q in (p.brand or "").lower()]
    if in_stock is not None:
        products = [p for p in products if p.in_stock == in_stock]
    if min_price is not None:
        products = [p for p in products if p.price is not None and p.price >= min_price]
    if max_price is not None:
        products = [p for p in products if p.price is not None and p.price <= max_price]

    total = len(products)
    paginated = products[offset: offset + limit]

    return ProductsResponse(total=total, products=paginated)


@app.get("/products/download", tags=["Products"])
async def download_products():
    """Download all stored products as a JSON export from PostgreSQL."""
    products_json = export_products_json()
    if products_json == "[]":
        raise HTTPException(status_code=404, detail="No products found in PostgreSQL. Run /scrape first.")
    return Response(
        content=products_json,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="blinkit_products.json"'},
    )


@app.delete("/products", tags=["Products"])
async def delete_products():
    """Clear all stored products from PostgreSQL."""
    clear_products()
    return {"status": "cleared", "message": "All products have been deleted from PostgreSQL"}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
