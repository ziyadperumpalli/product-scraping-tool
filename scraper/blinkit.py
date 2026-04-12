"""
Blinkit Product Scraper using Playwright.

Strategy:
1. Launch headless Chromium.
2. Navigate to blinkit.com and set delivery location via PIN code.
3. Intercept internal API responses to extract product data.
4. Fall back to DOM scraping if API interception yields nothing.
"""

import asyncio
import logging
from typing import Optional
from playwright.async_api import async_playwright, Page, Response, BrowserContext

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_price(value) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(str(value).replace("₹", "").replace(",", "").strip())
    except (ValueError, TypeError):
        return None


def _extract_products_from_payload(payload: dict, category: str = "") -> list[dict]:
    """Recursively extract product objects from Blinkit JSON response payloads."""
    products = []

    def _walk(node):
        if isinstance(node, dict):
            # Look for a product-like object
            name_val = node.get("name") or node.get("product_name")
            if (
                isinstance(name_val, str)
                and name_val.strip()
                and ("price" in node or "mrp" in node or "selling_price" in node)
            ):
                product = {
                    "id": str(node.get("id") or node.get("product_id") or ""),
                    "name": name_val.strip(),
                    "brand": str(node.get("brand") or node.get("brand_name") or ""),
                    "category": str(node.get("category") or node.get("l2_category") or category),
                    "price": _parse_price(node.get("price") or node.get("selling_price")),
                    "mrp": _parse_price(node.get("mrp")),
                    "unit": str(node.get("unit") or node.get("unit_quantity") or ""),
                    "in_stock": bool(node.get("in_stock", True)),
                    "image_url": str(node.get("image_url") or node.get("thumbnail_url") or ""),
                }
                products.append(product)
            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(payload)
    return products


# ---------------------------------------------------------------------------
# Main Scraper Class
# ---------------------------------------------------------------------------

class BlinkitScraper:
    BLINKIT_URL = "https://blinkit.com"

    # Internal API paths to intercept
    API_PATTERNS = [
        "/v1/layout/listing_widgets",
        "/v1/layout/feed",
        "/v2/listing_widgets"
    ]

    def __init__(self, pincode: str, headless: bool = True, max_products: int = 50):
        self.pincode = pincode
        self.headless = headless
        self._intercepted_products: list[dict] = []
        self._location_set = False

    # ------------------------------------------------------------------
    # Response interception
    # ------------------------------------------------------------------

    async def _handle_response(self, response: Response, category: str = "") -> None:
        """Intercept API responses and extract product data."""
        url = response.url
        
        if not any(pat in url for pat in self.API_PATTERNS):
            return
        if response.status != 200:
            return

        content_type = response.headers.get("content-type", "")
        if "json" not in content_type:
            return

        try:
            body = await response.json()
            found = _extract_products_from_payload(body, category)
            if found:
                logger.info(f"Intercepted {len(found)} products from {url}")
                self._intercepted_products.extend(found)
        except Exception as e:
            logger.debug(f"Could not parse response from {url}: {e}")

    # ------------------------------------------------------------------
    # Location setup
    # ------------------------------------------------------------------

    async def _set_pincode(self, page: Page) -> bool:
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=15000)

            # Step 1: Find input box
            input_box = page.locator("input[type='text']").first

            await input_box.wait_for(state="visible", timeout=5000)

            await input_box.click()
            await input_box.fill("")
            await input_box.type(self.pincode, delay=100)

            # Step 2: Wait for suggestions list to appear
            await asyncio.sleep(2)

            # Find visible rows containing pincode text
            options = page.locator(f"text={self.pincode}")

            count = await options.count()

            if count == 0:
                raise Exception("No location suggestions found")

            # Click first visible suggestion
            for i in range(count):
                row = options.nth(i)

                if await row.is_visible():
                    await row.scroll_into_view_if_needed()
                    await row.click(force=True)
                    await asyncio.sleep(2)
                    return True

            raise Exception("Visible suggestion not found")

        except Exception as e:
            logger.warning(f"Pincode set failed: {e}")
            return False


    # ------------------------------------------------------------------
    # Public scrape methods
    # ------------------------------------------------------------------

    async def scrape_category(self,category:str):
        """Scrape products from a category page."""
        return await self._run_scrape(self.BLINKIT_URL,category)

    async def _run_scrape(self, url: str, category: str) -> list[dict]:
        """Core scrape routine: launch browser, set location, intercept API."""
        self._intercepted_products = []

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=self.headless,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                ],
            )
            context: BrowserContext = await browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                locale="en-IN",
                extra_http_headers={
                    "Accept-Language": "en-IN,en;q=0.9",
                },
            )

            page = await context.new_page()

            # Register response interceptor
            page.on("response", lambda r: asyncio.ensure_future(self._handle_response(r, category)))

            try:
                # Step 1: Load homepage first to set cookies/session
                logger.info("Loading Blinkit homepage...")
                await page.goto(self.BLINKIT_URL, wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(2)

                # Step 2: Set delivery pincode
                await self._set_pincode(page)
                await asyncio.sleep(3)

                # Scroll to bottom where categories exist
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await asyncio.sleep(2)

                # Click on the category
                await page.locator("a").filter(has_text=category).click()
                
                # Wait for side bar load
                await asyncio.sleep(6)

                # Get all visible sidebar items
                sidebar = page.locator("div[class*='NavContainer']")
                subcategories = sidebar.locator("[id^='category_']")
                count = await subcategories.count()

                logger.info(f"Found {count} subcategories")
                for i in range(count):
                    try:
                        # Re-fetch every time (VERY IMPORTANT)
                        sidebar = page.locator("div[class*='NavContainer']")
                        subcategories = sidebar.locator("[id^='category_']")

                        subcat = subcategories.nth(i)

                        name = await subcat.inner_text()
                        logger.info(f"Clicking: {name}")

                        await subcat.scroll_into_view_if_needed()
                        await subcat.click(force=True)

                        await asyncio.sleep(3)

                        # Scroll for API calls
                        for _ in range(6):
                            await page.evaluate("window.scrollBy(0, window.innerHeight)")
                            await asyncio.sleep(1.5)

                    except Exception as e:
                        logger.error(f"Error: {e}")

                if self._intercepted_products:
                    logger.info(f"API interception yielded {len(self._intercepted_products)} raw products")
                    # Deduplicate
                    seen = set()
                    unique = []
                    for p in self._intercepted_products:
                        key = str(p["name"]).strip()
                        if key and key not in seen:
                            seen.add(key)
                            unique.append(p)
                    return unique


                # Step 5: Wait for intercepted data
            except Exception as e:
                logger.error(f"Scraping error for {url}: {e}")
            finally:
                await browser.close()
