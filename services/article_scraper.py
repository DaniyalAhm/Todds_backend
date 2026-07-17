import os

import requests

from format import BROWSER_HEADERS, extract_article_content
from services.http_client import HTTP_SESSION


BROWSERLESS_URL = os.getenv("BROWSERLESS_URL", "http://browserless:3000")


def fetch_full_article(url, timeout=30):
    if not url:
        return {
            "text": "",
            "html": "",
            "status_code": 0,
            "error": "No URL provided",
        }

    downloaded = None
    status_code = 0
    error = None

    if BROWSERLESS_URL:
        try:
            response = HTTP_SESSION.post(
                f"{BROWSERLESS_URL}/content",
                json={
                    "url": url,
                    "waitUntil": "networkidle0",
                    "gotoOptions": {"timeout": timeout * 1000},
                },
                timeout=timeout,
            )
            if response.status_code == 200 and response.text:
                downloaded = response.text
                status_code = response.status_code
            elif response.status_code >= 400:
                error = f"Browserless HTTP {response.status_code}"
        except requests.RequestException as exc:
            error = f"Browserless failed: {exc}"

    if not downloaded:
        try:
            response = HTTP_SESSION.get(url, headers=BROWSER_HEADERS, timeout=timeout)
            response.raise_for_status()
            downloaded = response.text
            status_code = response.status_code
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            return {"text": "", "html": "", "status_code": status, "error": f"HTTP {status}"}
        except requests.ConnectionError:
            return {"text": "", "html": "", "status_code": 0, "error": "Connection failed"}
        except requests.Timeout:
            return {"text": "", "html": "", "status_code": 0, "error": "Request timed out"}
        except requests.RequestException as exc:
            return {"text": "", "html": "", "status_code": 0, "error": str(exc)}

    if not downloaded:
        return {"text": "", "html": "", "status_code": status_code, "error": error or "Empty response body"}

    extracted = extract_article_content(downloaded)
    return {
        "text": extracted["text"],
        "html": extracted["html"],
        "raw_html": downloaded,
        "extractor": extracted["extractor"],
        "status_code": status_code,
        "error": None,
    }
