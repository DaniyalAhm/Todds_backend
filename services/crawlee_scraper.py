import asyncio
import os
import tempfile
from datetime import timedelta
from typing import Dict, Optional


LOADING_SELECTORS = [
    "[aria-busy='true']",
    ".loading",
    "#loading",
    ".loader",
    "#loader",
    "[class*='spinner']",
    "[id*='spinner']",
    "[class*='skeleton']",
    "[id*='skeleton']",
    "[role='progressbar']",
]


async def _wait_for_content_ready(page, timeout_seconds: float) -> None:
    """Wait for common loading indicators to disappear before scraping content."""
    if timeout_seconds <= 0:
        return

    try:
        await page.wait_for_load_state("networkidle", timeout=timeout_seconds * 1000)
    except Exception:
        pass

    combined = ", ".join(LOADING_SELECTORS)
    try:
        loader = page.locator(combined).first
        if await loader.count() > 0:
            await loader.wait_for(state="hidden", timeout=max(1, timeout_seconds) * 1000)
    except Exception:
        pass


async def _fetch_with_crawlee_async(url: str, scrape_timeout: float = 30.0) -> Dict:
    from crawlee.crawlers import PlaywrightCrawler, PlaywrightCrawlingContext

    result = {
        "url": url,
        "final_url": url,
        "title": "",
        "html": "",
        "metadata": {},
        "status_code": None,
        "body_length": 0,
        "handler_ran": False,
        "error": None,
    }

    storage_dir = tempfile.mkdtemp(prefix="crawlee-", dir="/tmp")
    os.environ.setdefault("CRAWLEE_STORAGE_DIR", storage_dir)

    max_concurrency = int(os.environ.get("CRAWLEE_MAX_CONCURRENCY", "4"))

    crawler = PlaywrightCrawler(
        headless=True,
        browser_type="chromium",
        max_requests_per_crawl=1,
        max_concurrency=max_concurrency,
        request_handler_timeout=timedelta(seconds=scrape_timeout),
        browser_launch_options={
            "args": ["--no-sandbox", "--disable-setuid-sandbox"],
        },
    )

    @crawler.router.default_handler
    async def request_handler(context: PlaywrightCrawlingContext) -> None:
        result["handler_ran"] = True
        response = await context.page.goto(url, wait_until="domcontentloaded", timeout=scrape_timeout * 1000)
        if response is not None:
            result["status_code"] = response.status
        await context.page.wait_for_load_state("domcontentloaded")

        await _wait_for_content_ready(context.page, scrape_timeout)

        result["title"] = await context.page.title()
        result["final_url"] = context.page.url
        result["html"] = await context.page.content()
        result["body_length"] = len(result["html"] or "")
        result["metadata"] = await context.page.evaluate(
            """() => {
                const meta = (selector) => document.querySelector(selector)?.content?.trim() || '';
                const text = (selector) => document.querySelector(selector)?.textContent?.trim() || '';
                return {
                    title: document.title || '',
                    canonical_url: document.querySelector('link[rel="canonical"]')?.href || '',
                    site_name: meta('meta[property="og:site_name"]') || meta('meta[name="application-name"]'),
                    description: meta('meta[property="og:description"]') || meta('meta[name="description"]'),
                    author: meta('meta[name="author"]') || meta('meta[property="article:author"]') || text('[rel="author"]'),
                    published_raw:
                        meta('meta[property="article:published_time"]') ||
                        meta('meta[name="date"]') ||
                        document.querySelector('time')?.getAttribute('datetime') ||
                        '',
                    image: meta('meta[property="og:image"]') || meta('meta[name="twitter:image"]'),
                    language: document.documentElement?.lang || '',
                };
            }"""
        )

    try:
        await crawler.run([url])
    except Exception as exc:
        result["error"] = str(exc)

    if not result["error"]:
        if not result["handler_ran"]:
            result["error"] = "Crawlee handler did not execute"
        elif not result["html"]:
            status = result.get("status_code")
            if status:
                result["error"] = f"Crawlee navigation returned HTTP {status} with empty body"
            else:
                result["error"] = "Crawlee returned empty HTML"
        elif result["body_length"] < 200:
            result["error"] = f"Crawlee body too small ({result['body_length']} bytes)"

    return result


def fetch_with_crawlee(url: str, scrape_timeout: Optional[float] = None) -> Dict:
    return asyncio.run(_fetch_with_crawlee_async(url, scrape_timeout or 30.0))
