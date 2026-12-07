"""Configuration for the Milanuncios Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT                port the API listens on (default 8000)
    MILANUNCIOS_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                        (default: none, requests go out from your own connection)
    CACHE               0 fetches anew on every call (default 1: an answer is kept in memory for
                        a while)

Milanuncios answers ads, search, stores and categories from your own connection. Its seller
profiles answer Spanish addresses only: for Seller Details and Seller Reviews from outside
Spain, set MILANUNCIOS_PROXY to a Spanish datacenter proxy.

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

MILANUNCIOS_PROXY = os.environ.get("MILANUNCIOS_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
MILANUNCIOS_EXIT = MILANUNCIOS_PROXY      # the exit every session leaves through: your proxy, or direct
MILANUNCIOS_FALLBACK_EXIT = None          # no exit behind yours: set MILANUNCIOS_PROXY to change where requests leave from
MILANUNCIOS_RESUME = True
MILANUNCIOS_REVIEWER_IDS = False
MILANUNCIOS_SELLER_LOCATION = True
MILANUNCIOS_STORE_PHONE = True
RETRY_BACKOFF = 2
