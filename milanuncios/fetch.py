"""Milanuncios transport: plain curl_cffi with chrome TLS on the JSON
gateways the site's own pages call. No browser, no login, no cookie and no
token. One session per request thread on the exit config.MILANUNCIOS_EXIT
names (the Spanish gateway exit in production: a fresh address per
request); a retryable failure drops the session, and a call's last attempt
rides config.MILANUNCIOS_FALLBACK_EXIT.

Six upstream hosts, all GET, all answering JSON (2026-12-05):

  searchapi.gw.milanuncios.com
    /v4/classifieds?<filters>&limit&offset   a search page: ads, their
                  photos / reserve status / car financing in side lists
                  joined by ad id, and a total that stops at "10,000+".
                  limit above 100 answers 30 rows; offset above 8,200
                  answers the FIRST page again; nextToken is ignored.
    /v3/classifieds?ids=a,b,c&limit=100      the same rows for up to 100
                  ids (unknown ids are left out; without limit only 30).
    /v3/classifieds?userId=<id>&limit&offset the ads of one user.
    /v3/search/count?<filters>&exactCount=true  the exact total of a search.
    /v2/search-urls<path and query of a site link>  what a search page's
                  link means: its filters and sort. An unknown path
                  answers 422 with `invalidFilters`.
    /v2/form/search?formVersion=10&categoryId=  the filter form of a category.
    /v1/dictionaries/suggestions?searchTerm=    keyword suggestions.
    /v1/dictionaries/locations?searchTerm=      towns and provinces by name.
    /v1/dictionaries/locations/{regions|provinces|localities}/<id>
                  the name of a place id; an unknown id answers 404.
  addetail.gw.milanuncios.com
    /v3/classifieds/<id>      one ad in full with its author, shop, stats,
                  carriers and price indicator. Unknown id: 404, empty body.
  userprofiles.gw.milanuncios.com
    /v1/users/<id>/profiles/public   a user's public profile. Unknown: 404.
                  Refused (HTTP 403, a challenge page) outside Spain.
  trust.gw.milanuncios.com/api
    /v1/users/<id>/trust-signals, /v1/users/<id>/sales   badge and sales count
    /v1/rating/public/users/sdrn:milanuncios:user:<id>/receivedFeedback?limit=300
                  the reviews a user received (a plain list).
  stores.gw.milanuncios.com
    /v2/stores/<id>           a store's record. Unknown: 404.
    /v2/stores?userId=<id>    the shop of a user, with its phone numbers.
                  A user without a store: 404.
    /v3/stores/<id>/ads?offset&limit   the store's ads (an unknown store
                  answers an empty list without a pagination block).
  classifieds.gw.milanuncios.com/api
    /v1/category-trees/search  the whole category tree.

Every call goes out with the headers the site's own page sends to these
hosts (GATEWAY_HEADERS); the session adds the browser's own.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  MilanunciosUpstreamError  transport failure / 5xx / unexpected body   retryable
  MilanunciosBlocked        401 / 403 / 429 / a page where JSON was due  retryable
  MilanunciosBadRequest     the site rejected the parameters (400 / 422) never retried
  MilanunciosNotFound       unknown ad / user / store / place            never retried
"""
import threading
from urllib.parse import quote, urlencode

import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from milanuncios.refs import MAX_BULK_ADS, MAX_REVIEWS, PAGE_SIZE, SITE, user_urn
from scraper_utils import retry, sessions

IMPERSONATE = "chrome"
API_TIMEOUT = 20            # the gateway exit gives a request 29 s; a hung one is retried sooner

SEARCH = "https://searchapi.gw.milanuncios.com"
DETAIL = "https://addetail.gw.milanuncios.com"
PROFILES = "https://userprofiles.gw.milanuncios.com"
TRUST = "https://trust.gw.milanuncios.com/api"
STORES = "https://stores.gw.milanuncios.com"
CLASSIFIEDS = "https://classifieds.gw.milanuncios.com/api"

FORM_VERSION = 10           # the filter form's version, as the page asks for it

# What the site's page sends to its gateways (the search page's form call,
# 2026-12-05). The session adds user-agent, the client hints,
# accept-language and accept-encoding.
GATEWAY_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "origin": SITE,
    "priority": "u=1, i",
    "referer": SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-site",
    "x-adevinta-channel": "web-desktop",
    "x-adevinta-skip-csrf": "true",
    "x-ma-client": "WEB",
}

PLACE_KINDS = {"region": "regions", "province": "provinces", "city": "localities"}


class MilanunciosUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class MilanunciosBlocked(MilanunciosUpstreamError, Blocked):
    """401 / 403 / 429, or a page where JSON was expected — retryable."""


class MilanunciosBadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400 / 422) — never retried."""


class MilanunciosNotFound(NotFound):
    """No such ad, user, store or place — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). The calls are stateless: no cookie or token is carried.
_local = threading.local()


def _exit():
    """The exit this attempt rides: config.MILANUNCIOS_EXIT, and
    config.MILANUNCIOS_FALLBACK_EXIT (when one is set) on a call's last attempt."""
    fallback = config.MILANUNCIOS_FALLBACK_EXIT
    if fallback and getattr(_local, "last_try", False):
        return fallback
    return config.MILANUNCIOS_EXIT


def _session():
    wanted = _exit()
    if getattr(_local, "exit", None) != wanted:
        sessions.drop(_local)
        _local.exit = wanted
    return sessions.thread_session(_local, lambda: egress.exit_session(wanted, impersonate=IMPERSONATE))


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only MilanunciosUpstreamError
    (Blocked included) is retried; NotFound and BadRequest surface at once.
    The last attempt is flagged (`_local.last_try`), so its session rides
    the fallback exit."""
    return retry.run_flagged(fn, config, MilanunciosUpstreamError, lambda e: _drop_session(), _local,
                             flag="last_try")


# ---- one request ---------------------------------------------------------------------

def query_string(params):
    """Params -> a query string as the site writes one: a list is one
    comma-separated value and the commas stay as they are."""
    pairs = []
    for name, value in (params or {}).items():
        if value is None or value == "":
            continue
        if isinstance(value, (list, tuple)):
            value = ",".join(str(v) for v in value)
        elif value is True:
            value = "true"
        elif value is False:
            value = "false"
        pairs.append((name, value))
    return urlencode(pairs, safe=",:", quote_via=quote)


def _json(resp, label):
    try:
        return resp.json()
    except Exception:
        raise MilanunciosBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")


def _classify(resp, label):
    """A 200 passes. 404 -> NotFound (the gateways answer it with an empty
    body); 400 / 422 -> BadRequest; 401 / 403 / 429 -> Blocked (the site's
    bot check answers 403 with a page); anything else -> upstream error."""
    status = resp.status_code
    if status == 200:
        return
    if status == 404:
        raise MilanunciosNotFound(f"{label} not found")
    if status in (400, 422):
        raise MilanunciosBadRequest(f"the site rejected {label}: {resp.text[:200]}")
    if status in (401, 403, 429):
        raise MilanunciosBlocked(f"HTTP {status} for {label}")
    raise MilanunciosUpstreamError(f"HTTP {status} for {label}")


def _get(url, label, params=None, passing=()):
    """GET -> the decoded JSON. A status listed in `passing` is read like a
    200 (the link reader says 422 with a JSON body for a path it does not know)."""
    query = query_string(params)
    full = f"{url}?{query}" if query else url

    def once():
        try:
            resp = _session().get(full, headers=GATEWAY_HEADERS, timeout=API_TIMEOUT)
        except Exception as e:
            raise MilanunciosUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        if resp.status_code not in passing:
            _classify(resp, label)
        return _json(resp, label)
    return _retrying(once)


def _listing(payload, label):
    if not isinstance(payload, dict) or not isinstance(payload.get("ads"), list):
        raise MilanunciosUpstreamError(f"{label} answered no ad list: {str(payload)[:120]!r}")
    return payload


# ---- search --------------------------------------------------------------------------

def fetch_search(filters, page):
    """One search page of PAGE_SIZE rows (page is 1-based; the site pages by offset)."""
    params = {**filters, "limit": PAGE_SIZE, "offset": (page - 1) * PAGE_SIZE}
    return _listing(_get(f"{SEARCH}/v4/classifieds", "search", params), "search")


def fetch_search_first(filters):
    """The first row of a search (one row asked for): whether a category
    the tree does not name has ads, and what its rows call it."""
    return _listing(_get(f"{SEARCH}/v4/classifieds", "search", {**filters, "limit": 1}), "search")


def fetch_count(filters):
    """The exact number of ads a search matches (the search page itself stops at 10,000)."""
    payload = _get(f"{SEARCH}/v3/search/count", "search count", {**filters, "exactCount": "true"})
    total = ((payload or {}).get("totalHits") or {}).get("value") if isinstance(payload, dict) else None
    if not isinstance(total, int):
        raise MilanunciosUpstreamError(f"search count answered no total: {str(payload)[:120]!r}")
    return total


def fetch_search_link(path_and_query):
    """What a search page's link means -> the link reader's answer
    ({search: {filters, sort, invalidFilters}, ...}). A path the site does
    not know comes back with `invalidFilters` (HTTP 422)."""
    path, _, query = path_and_query.partition("?")
    url = SEARCH + "/v2/search-urls" + quote(path if path.startswith("/") else "/" + path, safe="/-_.~()|,")
    if query:
        url += "?" + query
    payload = _get(url, f"search link {path}", passing=(422,))
    if not isinstance(payload, dict) or not isinstance(payload.get("search"), dict):
        raise MilanunciosUpstreamError(f"search link {path} answered no search: {str(payload)[:120]!r}")
    return payload


def fetch_ads(ad_ids):
    """Search rows for up to 100 ad ids in one call (unknown ids are left out)."""
    ids = list(ad_ids)[:MAX_BULK_ADS]
    return _listing(_get(f"{SEARCH}/v3/classifieds", "ads", {"ids": ids, "limit": MAX_BULK_ADS}), "ads")


def fetch_seller_ads(user_id, page):
    """One page of a user's ads (an unknown user answers an empty list)."""
    params = {"userId": user_id, "limit": PAGE_SIZE, "offset": (page - 1) * PAGE_SIZE}
    return _listing(_get(f"{SEARCH}/v3/classifieds", f"ads of user {user_id}", params), f"ads of user {user_id}")


def fetch_seller_ads_count(user_id):
    """How many ads a user has online (one row asked for, the total read)."""
    label = f"ad count of user {user_id}"
    return _listing(_get(f"{SEARCH}/v3/classifieds", label, {"userId": user_id, "limit": 1}), label)


# ---- an ad ---------------------------------------------------------------------------

def fetch_ad(ad_id):
    """One ad in full. Unknown id -> NotFound."""
    payload = _get(f"{DETAIL}/v3/classifieds/{ad_id}", f"ad {ad_id}")
    if not isinstance(payload, dict) or not isinstance(payload.get("ad"), dict):
        raise MilanunciosUpstreamError(f"ad {ad_id} answered no ad: {str(payload)[:120]!r}")
    return payload


# ---- sellers -------------------------------------------------------------------------

def fetch_profile(user_id):
    """A user's public profile. Unknown id -> NotFound."""
    payload = _get(f"{PROFILES}/v1/users/{user_id}/profiles/public", f"user {user_id}")
    if not isinstance(payload, dict) or "id" not in payload:
        raise MilanunciosUpstreamError(f"user {user_id} answered no profile: {str(payload)[:120]!r}")
    return payload


def fetch_trust_signals(user_id):
    """{"trustedUserBadge": bool}. A user the trust service has no record
    of answers HTTP 500 with an error list: that is read as it is (no
    retry), and carries no badge."""
    return _get(f"{TRUST}/v1/users/{user_id}/trust-signals", f"trust signals of {user_id}", passing=(500,))


def fetch_sales(user_id):
    """{"soldOnSite": int}: sales the user closed through the site's own
    checkout. HTTP 500 for a user the service does not know, as above."""
    return _get(f"{TRUST}/v1/users/{user_id}/sales", f"sales of {user_id}", passing=(500,))


def fetch_reviews(user_id):
    """The reviews a user received, newest first (a list; [] when there are none)."""
    url = f"{TRUST}/v1/rating/public/users/{user_urn(user_id)}/receivedFeedback"
    payload = _get(url, f"reviews of {user_id}", {"limit": MAX_REVIEWS})
    if not isinstance(payload, list):
        raise MilanunciosUpstreamError(f"reviews of {user_id} answered no list: {str(payload)[:120]!r}")
    return payload


# ---- stores --------------------------------------------------------------------------

def fetch_store(store_id):
    """A store's record. Unknown id -> NotFound."""
    payload = _get(f"{STORES}/v2/stores/{store_id}", f"store {store_id}")
    if not isinstance(payload, dict) or "id" not in payload:
        raise MilanunciosUpstreamError(f"store {store_id} answered no store: {str(payload)[:120]!r}")
    return payload


def fetch_user_shop(user_id):
    """The shop of a user ({"shop": {...}} with its phone numbers and
    address). A user without a store -> NotFound."""
    payload = _get(f"{STORES}/v2/stores", f"store of user {user_id}", {"userId": user_id})
    if not isinstance(payload, dict) or not isinstance(payload.get("shop"), dict):
        raise MilanunciosUpstreamError(f"store of user {user_id} answered no shop: {str(payload)[:120]!r}")
    return payload


def fetch_store_ads(store_id, page):
    """One page of a store's ads (an unknown store answers an empty list)."""
    params = {"offset": (page - 1) * PAGE_SIZE, "limit": PAGE_SIZE}
    label = f"ads of store {store_id}"
    return _listing(_get(f"{STORES}/v3/stores/{store_id}/ads", label, params), label)


def fetch_store_ads_count(store_id):
    """How many ads a store has online (one row asked for, the total read)."""
    label = f"ad count of store {store_id}"
    return _listing(_get(f"{STORES}/v3/stores/{store_id}/ads", label, {"offset": 0, "limit": 1}), label)


# ---- dictionaries --------------------------------------------------------------------

def fetch_suggestions(term):
    return _get(f"{SEARCH}/v1/dictionaries/suggestions", f"suggestions {term!r}", {"searchTerm": term})


def fetch_locations(term):
    return _get(f"{SEARCH}/v1/dictionaries/locations", f"locations {term!r}", {"searchTerm": term})


def fetch_place(kind, place_id):
    """The name of a region / province / city id ({"value", "text"}). Unknown id -> NotFound."""
    return _get(f"{SEARCH}/v1/dictionaries/locations/{PLACE_KINDS[kind]}/{place_id}", f"{kind} {place_id}")


def fetch_category_tree():
    payload = _get(f"{CLASSIFIEDS}/v1/category-trees/search", "category tree")
    if not isinstance(payload, list) or not payload:
        raise MilanunciosUpstreamError(f"category tree answered no list: {str(payload)[:120]!r}")
    return payload


def fetch_filters_form(category_id=None):
    """The filter form of a category (of the whole site without one)."""
    payload = _get(f"{SEARCH}/v2/form/search", "filter form", {"formVersion": FORM_VERSION, "categoryId": category_id})
    if not isinstance(payload, dict) or not isinstance(payload.get("form"), dict):
        raise MilanunciosUpstreamError(f"filter form answered no form: {str(payload)[:120]!r}")
    return payload
