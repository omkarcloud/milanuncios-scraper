"""The /milanuncios/* endpoint functions (route_glue's route_table calls
them with the schema's loaded kwargs).

Caching (cache.cached_call) sits here, on the upstream pieces as well as
on the answers, so endpoints that read the same thing pay one fetch:

  milanuncios.profile      a user's public profile: sellers/details, the
                           header of sellers/reviews, the "does this user
                           exist" check of sellers/ads
  milanuncios.user_shop    the shop of a user (with its phone numbers):
                           ads/details, sellers/details, stores/details
  milanuncios.store        a store's record: stores/details, the "does
                           this store exist" check of stores/ads
  milanuncios.tree         the parsed category tree: categories/list and
                           every `category` param
  milanuncios.category     a category the tree does not name (a brand
                           page, a slug or a link): its id, name and path
  milanuncios.place        the name of a region / province / city id
  milanuncios.count        the exact total of a search (the search page
                           itself stops counting at 10,000), shared by
                           every page of that search

An answer that follows a config switch (a store's phone, a seller's
location, a resume, a reviewer's id) is cached under a namespace that
carries the switch's state (_ns), so a value switched off stops going out
at once, not when its row expires. An answer that went out without an
optional piece because that lookup failed is not cached (DontCache): the
next ask tries the lookup again.

What the site answers silently is said aloud here: an unknown category,
place, user or store is a 404 (the site answers an empty list), and a page
past the site's depth is an empty page (the site answers page 1 again).
"""
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import config
from cache import DontCache, cached_call
from milanuncios import cache_config as ttl
from milanuncios import parsers
from milanuncios import refs
from milanuncios.fetch import (MilanunciosNotFound, MilanunciosUpstreamError, fetch_ad, fetch_ads,
                               fetch_category_tree, fetch_count, fetch_filters_form, fetch_locations, fetch_place,
                               fetch_profile, fetch_reviews, fetch_sales, fetch_search, fetch_search_first, fetch_search_link,
                               fetch_seller_ads, fetch_seller_ads_count, fetch_store, fetch_store_ads,
                               fetch_store_ads_count, fetch_suggestions, fetch_trust_signals, fetch_user_shop)
from scraper_utils import fanout
from scraper_utils.text import clean

SIDE_WORKERS = 8        # a seller or a store answer reads up to 5 small calls side by side

_PLACE_KINDS = ("region", "province", "city")
_PLACE_PARAMS = ("region", "province", "city", "zone")
_POINT_PARAMS = ("latitude", "longitude", "distance")

_side_pool = None
_side_pool_lock = threading.Lock()


def _pool():
    """The long-lived workers for the side calls of one answer. Long-lived,
    so each worker keeps its own HTTP session between calls."""
    global _side_pool
    with _side_pool_lock:
        if _side_pool is None:
            _side_pool = ThreadPoolExecutor(max_workers=SIDE_WORKERS, thread_name_prefix="milanuncios-side")
        return _side_pool


def _optional(fn, failed=None):
    """A lookup that only adds to an answer: when it fails, the answer goes
    out without it. A failure of the site (not a "no such thing") is noted in
    the `failed` list, so the caller keeps that answer out of the cache."""
    def run():
        try:
            return fn()
        except (MilanunciosUpstreamError, MilanunciosNotFound) as e:
            print(f"milanuncios: optional lookup skipped: {type(e).__name__}: {e}")
            if failed is not None and isinstance(e, MilanunciosUpstreamError):
                failed.append(e)
            return None
    return run


def _ns(namespace, *switches):
    """The cache namespace of rows whose content follows config switches
    (named without their MILANUNCIOS_ prefix): the state of each is part of
    the name, so a row stored under one setting is never served under another."""
    return namespace + "".join(f"|{name.lower()}={int(bool(getattr(config, 'MILANUNCIOS_' + name)))}"
                               for name in switches)


def _with_resume():
    return bool(config.MILANUNCIOS_RESUME)


# ---- categories (shared) -------------------------------------------------------------

def _fetch_tree():
    return parsers.parse_category_tree(fetch_category_tree())


def _tree():
    return cached_call("milanuncios.tree", {}, _fetch_tree, ttl.CATEGORIES_CACHE)


def _fetch_category_ref(kind, value):
    """A category the tree does not name -> {id, name, slug, path}, or
    None when the site has no such category. An id is checked against the
    search (a brand page such as 855 = Volkswagen is a category with ads
    and no tree node; its rows list their categories from the root down);
    a slug or a link's path is read by the site's link reader."""
    if kind == "id":
        rows = fetch_search_first({"category": value}).get("ads") or []
        if not rows:
            return None
        path = [{"id": str(c.get("id")), "name": clean(c.get("name")), "slug": clean(c.get("slug"))}
                for c in rows[0].get("categories") or [] if isinstance(c, dict) and c.get("id") is not None]
        at = next((i for i, c in enumerate(path) if c["id"] == value), None)
        if at is None:
            return {"id": value, "name": None, "slug": None, "path": []}
        return {**path[at], "path": path[:at + 1]}
    answer = fetch_search_link(value if kind == "path" else f"/{value}/")
    search = answer.get("search") or {}
    if search.get("invalidFilters"):
        return None
    category = (search.get("filters") or {}).get("category") or {}
    if not category.get("id"):
        return None
    return {"id": str(category["id"]), "name": clean(category.get("name")), "slug": clean(category.get("slug")),
            "path": []}


def _category(ref, tree_only=False):
    """A `category` param -> {id, name, slug, link, parent_id, alias_of,
    path}. Unknown -> NotFound. A category outside the tree (a brand page)
    is named, and placed under its parent, by the site's own answers."""
    index = parsers.category_index(_tree())
    kind, value = next(iter(ref.items()))
    if kind == "id" and value in index:
        return index[value]
    if kind == "slug":
        match = next((node for node in index.values() if node["slug"] == value and not node["alias_of"]), None) \
            or next((node for node in index.values() if node["slug"] == value), None)
        if match:
            return match
    shown = value.strip("/") if kind == "path" else value
    if tree_only and kind == "id":
        raise MilanunciosNotFound(f"category {shown} is not in the category tree")
    found = cached_call("milanuncios.category", {"kind": kind, "value": value}, _fetch_category_ref,
                        ttl.CATEGORIES_CACHE)
    if not found:
        raise MilanunciosNotFound(f"category {shown} not found")
    if found["id"] in index:
        return index[found["id"]]
    if tree_only:
        raise MilanunciosNotFound(f"category {shown} is not in the category tree")
    slug, path = found["slug"], found["path"]
    return {"id": found["id"], "name": found["name"], "slug": slug, "link": f"{refs.SITE}/{slug}/" if slug else None,
            "parent_id": path[-2]["id"] if len(path) > 1 else None, "alias_of": None, "path": path}


def _category_stub(category):
    return {k: category[k] for k in ("id", "name", "slug")} if category else None


# ---- places (shared) -----------------------------------------------------------------

def _fetch_place(kind, place_id):
    return parsers.parse_place(fetch_place(kind, place_id), kind)


def _place(kind, place_id):
    """The name of a region / province / city id (cached). Unknown id -> NotFound."""
    try:
        return cached_call("milanuncios.place", {"kind": kind, "place_id": place_id}, _fetch_place, ttl.PLACE_CACHE)
    except MilanunciosNotFound:
        raise MilanunciosNotFound(f"{kind} {place_id} not found")


# ---- ads/search ----------------------------------------------------------------------

def _fetch_search_link(link):
    return fetch_search_link(link)


def _link_search(link):
    """A search link -> (the search call's params it stands for, its sort in this API's names)."""
    answer = cached_call("milanuncios.search_link", {"link": link}, _fetch_search_link, ttl.SEARCH_LINK_CACHE)
    search = answer.get("search") or {}
    if search.get("invalidFilters"):
        raise ValueError("query: milanuncios.com has no search page at this link.")
    params, unknown = refs.link_search_params(search.get("filters"))
    if unknown:
        raise ValueError(f"query: this link carries a filter this API does not read: {', '.join(sorted(unknown))}.")
    return params, refs.link_sort(search.get("sort"))


def _count(filters):
    return cached_call("milanuncios.count", {"filters": filters}, fetch_count, ttl.COUNT_CACHE)


def _ads_search(**data):
    query = data.get("query") or {}
    filters, sort = {}, data.get("sort")
    if query.get("link"):
        filters, link_sort = _link_search(query["link"])
        if not sort and not (link_sort == "relevance" and not filters.get("text")):
            sort = link_sort            # a link without keywords says "relevance" and lists newest first
    elif query.get("text"):
        filters["text"] = query["text"]

    category = None
    if data.get("category"):
        category = _category(data["category"])
        filters["category"] = category["id"]
    elif filters.get("category"):
        category = _category({"id": str(filters["category"])})

    places = [_place(kind, data[kind]) for kind in _PLACE_KINDS if data.get(kind)]
    own = refs.search_params(data)
    if any(kind in own for kind in _PLACE_KINDS):          # the request's place replaces the link's
        for name in _PLACE_PARAMS:
            filters.pop(name, None)
    if "latitude" in own:
        for name in _POINT_PARAMS:
            filters.pop(name, None)
    filters.update(own)
    if not places:
        places = [_place(kind, str(filters[kind])) for kind in _PLACE_KINDS if filters.get(kind)]

    sort = sort or ("relevance" if filters.get("text") else "newest")
    if sort == "relevance" and not filters.get("text"):
        raise ValueError("sort: relevance needs keywords in `query`; without them the site lists newest first.")
    if sort == "distance" and "latitude" not in filters:
        raise ValueError("sort: distance needs latitude and longitude.")

    page = data["page"]
    token = refs.SORTS[sort]
    payload = fetch_search({**filters, **({"sort": token} if token else {})}, page)
    total, exact = parsers.parse_total(payload)
    if not exact or (page > 1 and not payload.get("ads")):
        total = _count(filters)         # "10,000 or more", and a page past the end (the site says 0 there)
    listing = parsers.parse_listing(payload, page, total, with_resume=_with_resume())
    return {
        "query": filters.get("text"),
        "category": _category_stub(category),
        "locations": places,
        "sort": sort,
        **listing,
    }


def ads_search(**data):
    return cached_call(_ns("milanuncios.search", "RESUME"), data, _ads_search, ttl.LISTING_CACHE)


# ---- ads/details, ads/bulk -----------------------------------------------------------

def _fetch_user_shop(user_id):
    try:
        return fetch_user_shop(user_id)
    except MilanunciosNotFound:
        return {}


def _user_shop(user_id):
    """The shop of a user ({"shop": {...}}, with its phone numbers); {} for a user without a store."""
    return cached_call("milanuncios.user_shop", {"user_id": user_id}, _fetch_user_shop, ttl.STORE_CACHE)


def _ads_details(ad):
    try:
        payload = fetch_ad(ad)
    except MilanunciosNotFound:
        raise MilanunciosNotFound(f"ad {ad} not found")
    shop_record = store_record = None
    failed = []
    shop = payload.get("shop") or {}
    author_id = (payload.get("ad") or {}).get("authorId")
    if shop:
        # the ad's own shop block has no phone, owner or platform: the shop of
        # the ad's user and the store's record do (both cached for every ad of the store)
        shop_record, store_record = fanout.on_pool_caller_first(_pool(), [
            _optional(partial(_user_shop, str(author_id)), failed) if author_id and config.MILANUNCIOS_STORE_PHONE
            else (lambda: None),
            _optional(partial(_store_record, str(shop["storeId"])), failed) if shop.get("storeId")
            else (lambda: None),
        ])
    ad = parsers.parse_ad(payload, shop_record, store_record, with_phone=bool(config.MILANUNCIOS_STORE_PHONE),
                          with_seller_location=bool(config.MILANUNCIOS_SELLER_LOCATION),
                          with_resume=_with_resume())
    return DontCache(ad) if failed else ad      # without the store's phone or record: the next ask tries again


def ads_details(**data):
    return cached_call(_ns("milanuncios.details", "STORE_PHONE", "SELLER_LOCATION", "RESUME"), data, _ads_details,
                       ttl.AD_CACHE)


def _ads_bulk(ads):
    batch = parsers.parse_bulk(fetch_ads(ads), ads, with_resume=_with_resume())
    return {
        "requested_count": len(ads),
        "found_count": len(batch["ads"]),
        "not_found": batch["not_found"],
        "ads": batch["ads"],
    }


def ads_bulk(**data):
    return cached_call(_ns("milanuncios.bulk", "RESUME"), data, _ads_bulk, ttl.BULK_CACHE)


# ---- sellers -------------------------------------------------------------------------

def _fetch_profile(user_id):
    return parsers.parse_profile(fetch_profile(user_id), with_location=bool(config.MILANUNCIOS_SELLER_LOCATION))


def _profile(user_id):
    """A user's public profile (cached). Unknown id -> NotFound."""
    try:
        profile = cached_call(_ns("milanuncios.profile", "SELLER_LOCATION"), {"user_id": user_id}, _fetch_profile,
                              ttl.PROFILE_CACHE)
    except MilanunciosNotFound:
        profile = None
    if not profile:
        raise MilanunciosNotFound(f"seller {user_id} not found")
    return profile


def _store_block(user_id=None, store_id=None, record=None, failed=None):
    """A store in full: the shop of its user merged with the store's own
    record. Give the user id, or the store's record (which names the user).
    `failed` is _optional's list: it hears of a record lookup that failed."""
    shop = (_user_shop(user_id) or {}).get("shop") if user_id else None
    if shop and record is None:
        store_id = store_id or shop.get("storeId")
        record = _optional(partial(_store_record, str(store_id)), failed)() if store_id else None
    return parsers.parse_shop(shop, record, with_phone=bool(config.MILANUNCIOS_STORE_PHONE))


def _sellers_details(seller):
    profile = _profile(seller)
    failed = []
    badge, sales, store, count = fanout.on_pool_caller_first(_pool(), [
        _optional(lambda: parsers.parse_trust_signals(fetch_trust_signals(seller)), failed),
        _optional(lambda: parsers.parse_sales(fetch_sales(seller)), failed),
        _optional(lambda: _store_block(user_id=seller, failed=failed), failed),
        _optional(lambda: parsers.parse_total(fetch_seller_ads_count(seller))[0], failed),
    ])
    out = {}
    for key, value in profile.items():
        if key == "seller_type":
            # a dealer's profile often says "private"; a user with a store is a professional
            out[key] = "professional" if store else value
        elif key == "reviews_count":
            out[key] = value
            out["ads_count"] = count
            out["sales_count"] = sales
            out["has_trusted_badge"] = badge
        elif key == "location":
            out[key] = value
            out["store"] = store
        else:
            out[key] = value
    return DontCache(out) if failed else out    # a piece is missing because its call failed: the next ask tries again


def sellers_details(**data):
    return cached_call(_ns("milanuncios.seller", "STORE_PHONE", "SELLER_LOCATION"), data, _sellers_details,
                       ttl.PROFILE_CACHE)


def _seller_stub(profile):
    return {k: profile[k] for k in ("id", "name", "link")}


def _past_end_total(payload, page, count):
    """The total of a list page. The site says 0 on a page past the end:
    there the total is asked for on its own (None = keep the page's)."""
    if page > 1 and not payload.get("ads"):
        return parsers.parse_total(count())[0]
    return None


def _sellers_ads(seller, page):
    payload = fetch_seller_ads(seller, page)
    total = _past_end_total(payload, page, partial(fetch_seller_ads_count, seller))
    listing = parsers.parse_listing(payload, page, total, with_resume=_with_resume(), from_search=False)
    if listing["ads"]:
        stub = listing["ads"][0]["seller"]
    else:
        stub = _seller_stub(_profile(seller))      # an unknown user answers an empty list: say 404
    return {"seller": stub, **listing}


def sellers_ads(**data):
    return cached_call(_ns("milanuncios.seller_ads", "RESUME"), data, _sellers_ads, ttl.LISTING_CACHE)


def _sellers_reviews(seller):
    profile = _profile(seller)
    reviews = parsers.parse_reviews(fetch_reviews(seller), with_reviewer_id=bool(config.MILANUNCIOS_REVIEWER_IDS))
    return {
        "seller": {**_seller_stub(profile), "rating": profile["rating"], "reviews_count": profile["reviews_count"]},
        "count": len(reviews),
        "reviews": reviews,
    }


def sellers_reviews(**data):
    return cached_call(_ns("milanuncios.reviews", "REVIEWER_IDS"), data, _sellers_reviews, ttl.REVIEWS_CACHE)


# ---- stores --------------------------------------------------------------------------

def _store_record(store_id):
    """A store's own record (cached). Unknown id -> NotFound."""
    try:
        return cached_call("milanuncios.store", {"store_id": store_id}, fetch_store, ttl.STORE_CACHE)
    except MilanunciosNotFound:
        raise MilanunciosNotFound(f"store {store_id} not found")


def _stores_details(store):
    record = _store_record(store)
    user_id = str(record["userId"]) if record.get("userId") else None
    failed = []
    block, count = fanout.on_pool_caller_first(_pool(), [
        lambda: _store_block(user_id=user_id, store_id=store, record=record),
        _optional(lambda: parsers.parse_total(fetch_store_ads_count(store))[0], failed),
    ])
    out = {}
    for key, value in block.items():
        out[key] = value
        if key == "address":
            out["ads_count"] = count
    return DontCache(out) if failed else out    # without its ad count: the next ask tries again


def stores_details(**data):
    return cached_call(_ns("milanuncios.store_details", "STORE_PHONE"), data, _stores_details, ttl.STORE_CACHE)


def _stores_ads(store, page):
    record = _store_record(store)                   # an unknown store answers an empty list: say 404
    payload = fetch_store_ads(store, page)
    total = _past_end_total(payload, page, partial(fetch_store_ads_count, store))
    listing = parsers.parse_listing(payload, page, total, with_resume=_with_resume(), from_search=False)
    shop, failed = {}, []
    if record.get("userId"):
        shop = (_optional(partial(_user_shop, str(record["userId"])), failed)() or {}).get("shop") or {}
    answer = {
        "store": {"id": str(record.get("id") or store), "name": clean(record.get("name")),
                  "link": refs.site_link(shop.get("url"))},
        **listing,
    }
    return DontCache(answer) if failed else answer      # without the store's link: the next ask tries again


def stores_ads(**data):
    return cached_call(_ns("milanuncios.store_ads", "RESUME"), data, _stores_ads, ttl.LISTING_CACHE)


# ---- dictionaries --------------------------------------------------------------------

def _search_suggestions(query):
    rows = parsers.parse_suggestions(fetch_suggestions(query))
    return {"query": query, "count": len(rows), "suggestions": rows}


def search_suggestions(**data):
    return cached_call("milanuncios.suggestions", data, _search_suggestions, ttl.SUGGESTIONS_CACHE)


def _locations_search(query):
    rows = parsers.parse_locations(fetch_locations(query))
    return {"query": query, "count": len(rows), "locations": rows}


def locations_search(**data):
    return cached_call("milanuncios.locations", data, _locations_search, ttl.LOCATIONS_CACHE)


def _subtree(tree, category_id):
    for node in tree:
        if node["id"] == category_id:
            return node
        found = _subtree(node["subcategories"], category_id)
        if found:
            return found
    return None


def categories_list(category=None):
    tree = _tree()
    if not category:
        return {"categories_count": parsers.count_categories(tree), "categories": tree}
    record = _category(category, tree_only=True)
    node = _subtree(tree, record["id"])
    return {
        **record,
        "subcategories_count": parsers.count_categories(node["subcategories"]),
        "subcategories": node["subcategories"],
    }


def _categories_filters(category):
    record = _category(category) if category else None
    form = parsers.parse_filters(fetch_filters_form(record["id"] if record else None))
    return {
        "category": _category_stub(record),
        "form": form["form"],
        "count": len(form["filters"]),
        "filters": form["filters"],
    }


def categories_filters(**data):
    return cached_call("milanuncios.filters", data, _categories_filters, ttl.CATEGORIES_CACHE)
