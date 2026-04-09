# 🛒 Blinkit Product Scraper API

A **FastAPI + Playwright** application that scrapes product data from [Blinkit](https://blinkit.com) and stores results in a local `products.json` file.

> ⚠️ **For educational/research purposes only.** Please respect Blinkit's [Terms of Service](https://blinkit.com/terms) and `robots.txt`.

---

## 🚀 Quick Start

### 1. Clone / navigate to project

```bash
cd /path/to/project
```

### 2. Create virtual environment & install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate        # Linux/macOS
# .venv\Scripts\activate         # Windows

pip install -r requirements.txt
playwright install chromium
```

### 3. Start the server

```bash
uvicorn main:app --reload --port 8000
```

Open **http://localhost:8000/docs** for the interactive Swagger UI.

---

## 📁 Project Structure

```
.
├── main.py               # FastAPI application & all endpoints
├── models.py             # Pydantic data models
├── storage.py            # JSON file I/O with deduplication
├── requirements.txt      # Python dependencies
├── scraper/
│   ├── __init__.py
│   └── blinkit.py        # Playwright scraper (API interception + DOM fallback)
└── products.json         # Auto-generated output file
```

---

## 🔌 API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | API overview & endpoint index |
| `GET` | `/health` | Health check |
| `GET` | `/stats` | Storage stats (count, file size, last updated) |
| `POST` | `/scrape` | **Trigger a scrape job** |
| `GET` | `/scrape/status` | Check status of current/last scrape |
| `GET` | `/products` | List scraped products (with filters) |
| `GET` | `/products/download` | Download `products.json` |
| `DELETE` | `/products` | Clear all stored products |

---

## 🔍 How to Scrape

### Scrape by search query

```bash
curl -X POST http://localhost:8000/scrape \
  -H "Content-Type: application/json" \
  -d '{
    "pincode": "110001",
    "query": "milk",
    "max_products": 50,
    "headless": true
  }'
```

**Parameters:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `pincode` | string | ✅ | Indian PIN code for delivery location (e.g. `110001` for Delhi) |
| `query` | string | ❌ | Search keyword (`milk`, `bread`, `chips`) — scrapes homepage if omitted |
| `max_products` | int | ❌ | Max products to collect (default: 50, max: 500) |
| `headless` | bool | ❌ | Run browser headlessly (default: `true`) |

### Filter products

```bash
# Search by name
GET /products?search=amul

# Filter by category + price range
GET /products?category=dairy&min_price=20&max_price=100

# Only in-stock items, paginated
GET /products?in_stock=true&limit=20&offset=0
```

---

## 📦 Output Format (`products.json`)

```json
[
  {
    "id": "12345",
    "name": "Amul Full Cream Milk",
    "brand": "Amul",
    "category": "milk",
    "price": 68.0,
    "mrp": 72.0,
    "unit": "1L",
    "in_stock": true,
    "image_url": "https://cdn.blinkit.com/...",
    "scraped_at": "2026-04-09T06:30:00"
  }
]
```

---

## ⚙️ How It Works

1. **Playwright** launches headless Chromium — bypasses Blinkit's 403 on direct HTTP requests
2. Navigates to Blinkit and sets the delivery location using the provided PIN code
3. **API Interception** (primary): Intercepts Blinkit's internal JSON API responses (`/v1/layout/search`, `/v1/layout/listing_widgets`, `/v1/layout/feed`) directly — fast and reliable
4. **DOM Fallback**: If API interception yields no data, falls back to scraping the rendered HTML
5. Products are **deduplicated** by name+price and saved to `products.json`

---

## 🛠️ Tech Stack

- **[FastAPI](https://fastapi.tiangolo.com/)** — REST API framework
- **[Playwright](https://playwright.dev/python/)** — Headless browser automation
- **[Pydantic](https://docs.pydantic.dev/)** — Data validation
- **[Uvicorn](https://www.uvicorn.org/)** — ASGI server

---

## 📝 Notes

- A valid **Indian PIN code** is required. Blinkit is hyperlocal — products vary by area.
- If you're on a VPN or outside India, product availability may be limited.
- The scraper respects rate limits with randomized delays between scroll events.
- Run `GET /products/download` to get the `products.json` file directly via HTTP.
