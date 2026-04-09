"""
Blinkit Product Scraper using Playwright.

Strategy:
1. Launch headless Chromium.
2. Navigate to blinkit.com and set delivery location via PIN code.
3. Intercept internal API responses to extract product data.
4. Fall back to DOM scraping if API interception yields nothing.
"""

import asyncio
import json
import random
import re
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
    BLINKIT_SEARCH_URL = "https://blinkit.com/s/?q={query}"

    # Internal API paths to intercept
    API_PATTERNS = [
        "/v1/layout/search",
        "/v1/layout/listing_widgets",
        "/v1/layout/feed",
        "/v2/listing_widgets",
    ]

    def __init__(self, pincode: str, headless: bool = True, max_products: int = 50):
        self.pincode = pincode
        self.headless = headless
        self.max_products = max_products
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
        """Attempt to set the delivery pincode on Blinkit."""
        try:
            # Wait for page to load
            await page.wait_for_load_state("networkidle", timeout=15000)

            # Check if location modal is present
            selectors_to_try = [
                'input[placeholder*="pincode" i]',
                'input[placeholder*="pin" i]',
                'input[placeholder*="location" i]',
                'input[type="text"]',
            ]

            pincode_input = None
            for selector in selectors_to_try:
                try:
                    el = page.locator(selector).first
                    if await el.is_visible(timeout=2000):
                        pincode_input = el
                        break
                except Exception:
                    continue

            if pincode_input:
                await pincode_input.click()
                await asyncio.sleep(0.5)
                await pincode_input.type(self.pincode, delay=80)
                await asyncio.sleep(1)

                # Try pressing Enter or clicking the first suggestion
                await page.keyboard.press("Enter")
                await asyncio.sleep(2)

                logger.info(f"PIN code {self.pincode} entered")
                self._location_set = True
                return True

            # Try clicking "Select manually" in modal
            for text in ["Select manually", "Enter manually", "Change"]:
                try:
                    btn = page.get_by_text(text, exact=False).first
                    if await btn.is_visible(timeout=1500):
                        await btn.click()
                        await asyncio.sleep(1)
                        # Retry with input
                        return await self._set_pincode(page)
                except Exception:
                    continue

            logger.warning("Could not find PIN code input — proceeding without location")
            return False

        except Exception as e:
            logger.warning(f"Error setting pincode: {e}")
            return False

    # ------------------------------------------------------------------
    # DOM fallback scraping
    # ------------------------------------------------------------------

    async def _scrape_dom(self, page: Page, category: str) -> list[dict]:
        """Fallback: extract products from rendered DOM."""
        products = []
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)

            # Scroll to trigger lazy loading
            for _ in range(3):
                await page.evaluate("window.scrollBy(0, window.innerHeight)")
                await asyncio.sleep(1)

            # Try various product card selectors used by Blinkit
            card_selectors = [
                '[data-testid="product-card"]',
                '.product-card',
                '.ProductCard',
                '[class*="product-card"]',
                '[class*="ProductCard"]',
                'div[class*="plp-product"]',
            ]

            cards = []
            for sel in card_selectors:
                cards = await page.query_selector_all(sel)
                if cards:
                    logger.info(f"DOM fallback: found {len(cards)} cards with selector '{sel}'")
                    break

            for card in cards[:self.max_products]:
                try:
                    name = await card.eval_on_selector_all(
                        '[class*="name"], [class*="Name"], h3, h4',
                        "els => els[0]?.innerText?.trim() || ''"
                    )
                    price_text = await card.eval_on_selector_all(
                        '[class*="price"], [class*="Price"]',
                        "els => els[0]?.innerText?.trim() || ''"
                    )
                    img_src = await card.eval_on_selector_all(
                        'img',
                        "els => els[0]?.src || ''"
                    )
                    price = _parse_price(re.sub(r"[^\d.]", "", price_text) if price_text else None)

                    if name:
                        products.append({
                            "id": "",
                            "name": name,
                            "brand": "",
                            "category": category,
                            "price": price,
                            "mrp": None,
                            "unit": "",
                            "in_stock": True,
                            "image_url": img_src,
                        })
                except Exception:
                    continue

        except Exception as e:
            logger.warning(f"DOM scraping error: {e}")

        return products

    # ------------------------------------------------------------------
    # Public scrape methods
    # ------------------------------------------------------------------

    async def scrape_search(self, query: str) -> list[dict]:
        """Scrape products by search query."""
        url = self.BLINKIT_SEARCH_URL.format(query=query)
        return await self._run_scrape(url, category=query)

    async def scrape_category(self, category_url: str, category_name: str) -> list[dict]:
        """Scrape products from a category page."""
        return await self._run_scrape(category_url, category=category_name)

    async def scrape_homepage(self) -> list[dict]:
        """Scrape featured products from the homepage."""
        return await self._run_scrape(self.BLINKIT_URL, category="homepage")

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
                await asyncio.sleep(2)

                # Step 3: Navigate to target URL (if different from homepage)
                if url != self.BLINKIT_URL:
                    logger.info(f"Navigating to: {url}")
                    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    await asyncio.sleep(random.uniform(2, 4))

                # Step 4: Scroll to trigger lazy-loaded content + more API calls
                for scroll_n in range(5):
                    await page.evaluate("window.scrollBy(0, window.innerHeight * 1.5)")
                    await asyncio.sleep(random.uniform(1.0, 2.0))

                # Step 5: Wait for intercepted data
                await asyncio.sleep(2)

            except Exception as e:
                logger.error(f"Scraping error for {url}: {e}")
            finally:
                await browser.close()

        # If API interception yielded data, use it; else try DOM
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
            return unique[: self.max_products]

        logger.warning("API interception yielded 0 products — falling back to DOM scraping")
        # DOM fallback requires a fresh browser session
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=self.headless,
                                               args=["--no-sandbox", "--disable-dev-shm-usage"])
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                )
            )
            page = await context.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(2)
                await self._set_pincode(page)
                await asyncio.sleep(2)
                dom_products = await self._scrape_dom(page, category)
            except Exception as e:
                logger.error(f"DOM fallback error: {e}")
                dom_products = []
            finally:
                await browser.close()

        return dom_products[: self.max_products]
