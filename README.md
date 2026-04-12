# Blinkit Product Scraper API

A FastAPI + Playwright application that scrapes Blinkit category products and stores them in PostgreSQL.



## Project Structure

```text
.
├── main.py
├── models.py
├── storage.py
├── schema.sql
├── requirements.txt
└── scraper/
    ├── __init__.py
    └── blinkit.py
```

## Requirements

- Python 3.10+
- PostgreSQL running locally
- Chromium installed through Playwright

## Database Setup

Create a PostgreSQL database named `scraper_db`, then apply the schema:

```bash
psql -U postgres -d scraper_db -f schema.sql
```

Current code uses this connection string inside `storage.py`:

```text
postgresql://postgres:admin@localhost:5432/scraper_db
```

If your local username, password, or database name is different, update `DEFAULT_DATABASE_URL` in [storage.py]

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## Run The API

```bash
uvicorn main:app --reload --port 8000
```

Open `http://localhost:8000/docs` to use Swagger UI.

## API Endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/` | API info and endpoint list |
| `GET` | `/health` | Health check |
| `GET` | `/stats` | Total stored products and last update time |
| `POST` | `/scrape` | Run a scrape and save new products |
| `GET` | `/scrape/status` | Current or last scrape status |
| `GET` | `/products` | List products with filters |
| `GET` | `/products/download` | Download all stored products as JSON |
| `DELETE` | `/products` | Remove all stored products |

## Scrape Request

Use `POST /scrape` with this JSON body:

```json
{
  "pincode": "673001",
  "query": "Dairy, Bread & Eggs",
  "headless": true
}
```

### Request Fields

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `pincode` | string | Yes | Delivery PIN code used to set Blinkit location |
| `query` | string | No | Category text to click on Blinkit; practically required with current scraper flow |
| `headless` | boolean | No | Whether Playwright runs headless |

Notes:
- `query` is passed to `scrape_category(...)`, so it should be a visible Blinkit category name.
- Although the API model allows `query` to be omitted, the current scraper implementation expects a category value.
- There is no `max_products` field in the current API model.

## Example Requests

Start a scrape:

```bash
curl -X POST http://localhost:8000/scrape \
  -H "Content-Type: application/json" \
  -d '{
    "pincode": "673001",
    "query": "Dairy, Bread & Eggs",
    "headless": true
  }'
```

Fetch stored products:

```bash
curl "http://localhost:8000/products?search=milk&in_stock=true&limit=20&offset=0"
```

Download all products:

```bash
curl -OJ http://localhost:8000/products/download
```

Clear all products:

```bash
curl -X DELETE http://localhost:8000/products
```

## Product Fields

Stored product objects include:

- `id`
- `name`
- `brand`
- `category`
- `price`
- `mrp`
- `unit`
- `in_stock`
- `image_url`
- `scraped_at`

## How Scraping Works

1. Playwright opens Blinkit in Chromium.
2. The scraper enters the requested PIN code.
3. It clicks the category matching `query`.
4. It walks sidebar subcategories and triggers product API calls by scrolling.
5. Product payloads are collected from intercepted Blinkit API responses.
6. Results are deduplicated and inserted into PostgreSQL with `ON CONFLICT (name, price) DO NOTHING`.

## Filtering Products

`GET /products` supports these query parameters:

- `search`
- `category`
- `brand`
- `in_stock`
- `min_price`
- `max_price`
- `limit`
- `offset`

Example:

```text
/products?category=dairy&brand=amul&min_price=20&max_price=120&in_stock=true
```

## Schema Notes

The database table is `products_table` and includes a uniqueness constraint on:

```text
(name, price)
```

Schema source: [schema.sql](/home/ziyad/Desktop/rexp/new/schema.sql:1)

## Important Notes

- The app currently uses a hardcoded database URL from `storage.py`.
- `GET /stats` returns PostgreSQL stats, not file-based storage details.
- `POST /scrape` is implemented as a direct request/response flow, even though the app also tracks scrape state in memory.
- Successful inserts count only newly added rows; duplicates are skipped by PostgreSQL.
