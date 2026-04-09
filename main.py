"""
Blinkit Product Scraper — FastAPI Application
"""

import asyncio
import logging
import time
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, BackgroundTasks, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from models import Product, ScrapeRequest, ScrapeResponse, ProductsResponse
from storage import load_products, save_products, clear_products, get_stats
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
        "using Playwright (headless Chromium). Products are stored in a local JSON file.\n\n"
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
# Background scrape task
# ---------------------------------------------------------------------------

async def _run_scrape_task(req: ScrapeRequest) -> None:
    global _scrape_state
    _scrape_state["running"] = True
    _scrape_state["started_at"] = datetime.utcnow().isoformat()
    _scrape_state["error"] = None

    try:
        scraper = BlinkitScraper(
            pincode=req.pincode,
            headless=req.headless,
            max_products=req.max_products,
        )

        if req.query:
            raw_products = await scraper.scrape_search(req.query)
        else:
            raw_products = await scraper.scrape_homepage()

        products = [Product(**p) for p in raw_products]
        count = save_products(products, append=True)
        _scrape_state["last_count"] = count
        logger.info(f"Scrape complete: {count} new products saved.")

    except Exception as e:
        _scrape_state["error"] = str(e)
        logger.error(f"Scrape task failed: {e}")
    finally:
        _scrape_state["running"] = False
        _scrape_state["finished_at"] = datetime.utcnow().isoformat()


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
            "download_json": "GET /products/download",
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
async def scrape(req: ScrapeRequest, background_tasks: BackgroundTasks):
    """
    Trigger a product scraping job.

    - **pincode**: Indian pincode for delivery location (required), e.g. `110001` (Delhi)
    - **query**: Search keyword, e.g. `milk`, `bread`, `chips` (optional — scrapes homepage if omitted)
    - **max_products**: Cap on products to scrape (default 50, max 500)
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
            headless=req.headless,
            max_products=req.max_products,
        )

        _scrape_state["running"] = True
        _scrape_state["started_at"] = datetime.utcnow().isoformat()
        _scrape_state["error"] = None

        if req.query:
            raw_products = await scraper.scrape_search(req.query)
        else:
            raw_products = await scraper.scrape_homepage()

        products = [Product(**p) for p in raw_products]
        new_count = save_products(products, append=True)
        total = get_stats()["total_products"]
        duration = round(time.time() - start, 2)

        _scrape_state["last_count"] = new_count
        _scrape_state["running"] = False
        _scrape_state["finished_at"] = datetime.utcnow().isoformat()

        return ScrapeResponse(
            status="completed",
            message=f"Scraped {len(products)} products ({new_count} new). Total stored: {total}.",
            products_count=new_count,
            file_path="products.json",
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
    """Download the raw products.json file."""
    import os
    if not os.path.exists("products.json"):
        raise HTTPException(status_code=404, detail="products.json not found. Run /scrape first.")
    return FileResponse(
        "products.json",
        media_type="application/json",
        filename="blinkit_products.json",
    )


@app.delete("/products", tags=["Products"])
async def delete_products():
    """Clear all stored products from products.json."""
    clear_products()
    return {"status": "cleared", "message": "All products have been deleted from products.json"}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
