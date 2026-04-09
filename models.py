from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class Product(BaseModel):
    id: Optional[str] = None
    name: str
    brand: Optional[str] = None
    category: Optional[str] = None
    price: Optional[float] = None
    mrp: Optional[float] = None
    unit: Optional[str] = None
    in_stock: bool = True
    image_url: Optional[str] = None
    scraped_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class ScrapeRequest(BaseModel):
    pincode: str = Field(..., description="Indian PIN code for delivery location, e.g. 110001")
    query: Optional[str] = Field(None, description="Search query, e.g. 'milk', 'bread'")
    max_products: int = Field(50, description="Maximum number of products to scrape", ge=1, le=500)
    headless: bool = Field(True, description="Run browser in headless mode")


class ScrapeResponse(BaseModel):
    status: str
    message: str
    products_count: int = 0
    file_path: str = "products.json"
    duration_seconds: Optional[float] = None


class ProductsResponse(BaseModel):
    total: int
    products: list[Product]
