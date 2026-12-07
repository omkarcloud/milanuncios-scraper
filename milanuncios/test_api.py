"""Offline tests for milanuncios/api.py: what the site answers silently is
said aloud (404 for an unknown category / place / user / store, an empty
page with the real total past the end, 400 for a sort the search ignores).
The fetchers are replaced by the fixtures; the cache is bypassed.

    python -m pytest milanuncios/test_api.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cache import DontCache  # noqa: E402
from milanuncios import api, schemas  # noqa: E402
from milanuncios.fetch import MilanunciosNotFound, MilanunciosUpstreamError  # noqa: E402
from schema_fields import load_query  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def load(name):
    path = os.path.join(FIXTURES, name)
    if name.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def search(**query):
    data, error = load_query(schemas.AdsSearchSchema, {k: str(v) for k, v in query.items()})
    assert error is None, error
    return api.ads_search(**data)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No cache, no network: every fetcher raises unless a test replaces it."""
    def uncached(namespace, data, fn, ttl):
        result = fn(**data)
        return result.data if isinstance(result, DontCache) else result
    monkeypatch.setattr(api, "cached_call", uncached)
    for name in dir(api):
        if name.startswith("fetch_"):
            def refuse(*args, _name=name, **kwargs):
                raise AssertionError(f"{_name} was called: {args} {kwargs}")
            monkeypatch.setattr(api, name, refuse)
    monkeypatch.setattr(api, "fetch_category_tree", lambda: load("category_tree.json.gz"))
    for switch in ("MILANUNCIOS_STORE_PHONE", "MILANUNCIOS_SELLER_LOCATION", "MILANUNCIOS_RESUME"):
        monkeypatch.setattr(api.config, switch, True, raising=False)
    monkeypatch.setattr(api.config, "MILANUNCIOS_REVIEWER_IDS", False, raising=False)


@pytest.fixture
def rows(monkeypatch):
    """A cache that keeps its rows, as cache.cached_call does: {(namespace, params): result}."""
    kept = {}

    def cached(namespace, data, fn, ttl):
        key = (namespace, json.dumps(data, sort_keys=True))
        if key not in kept:
            result = fn(**data)
            if isinstance(result, DontCache):
                return result.data
            kept[key] = json.dumps(result)
        return json.loads(kept[key])
    monkeypatch.setattr(api, "cached_call", cached)
    return kept


# ---- ads/search ----------------------------------------------------------------------

def test_search_by_keywords_asks_the_exact_total(monkeypatch):
    sent = []
    monkeypatch.setattr(api, "fetch_search", lambda filters, page: sent.append((filters, page)) or
                        load("search_iphone.json"))
    monkeypatch.setattr(api, "fetch_count", lambda filters: 11790)
    answer = search(query="iphone")
    assert sent == [({"text": "iphone", "sort": "relevance"}, 1)]
    assert answer["query"] == "iphone" and answer["sort"] == "relevance"
    assert answer["category"] is None and answer["locations"] == []
    assert answer["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 83, "total_count": 11790}
    assert len(answer["ads"]) == 6


def test_search_without_keywords_lists_newest_first(monkeypatch):
    sent = []
    monkeypatch.setattr(api, "fetch_search", lambda filters, page: sent.append(filters) or
                        load("search_price_dropped.json"))
    monkeypatch.setattr(api, "fetch_place", lambda kind, place_id: load("place_province_28.json"))
    answer = search(category="13", province="28", price_dropped_only="true")
    assert sent == [{"category": "13", "province": "28", "isPriceDropped": "true"}]       # no sort token = newest
    assert answer["sort"] == "newest" and answer["query"] is None
    assert answer["category"] == {"id": "13", "name": "Coches", "slug": "coches-de-segunda-mano"}
    assert answer["locations"] == [{"type": "province", "id": "28", "name": "Madrid"}]
    assert answer["pagination"]["total_count"] == 1636          # exact on the page: no count call


def test_relevance_without_keywords_is_refused():
    with pytest.raises(ValueError) as e:
        search(category="13", sort="relevance")
    assert str(e.value).startswith("sort: relevance needs keywords")


def test_search_by_link_reads_the_links_filters_and_sort(monkeypatch):
    sent = []
    monkeypatch.setattr(api, "fetch_search_link", lambda link: load("search_link_cars.json"))
    monkeypatch.setattr(api, "fetch_search", lambda filters, page: sent.append((filters, page)) or
                        load("search_price_dropped.json"))
    monkeypatch.setattr(api, "fetch_place", lambda kind, place_id: load("place_province_28.json"))
    answer = search(query="https://www.milanuncios.com/coches-de-segunda-mano-en-madrid/?desde=1000&orden=baratos",
                    page=2, price_max=5000)
    filters, page = sent[0]
    assert page == 2 and filters["sort"] == "cheap" and filters["category"] == "13" and filters["province"] == "28"
    assert filters["priceFrom"] == 1000 and filters["priceTo"] == 5000          # the request's own param wins
    assert filters["fuels"] == "diesel,electric" and filters["sellerType"] == "private"
    assert answer["sort"] == "price_asc" and answer["category"]["id"] == "13"
    assert answer["locations"] == [{"type": "province", "id": "28", "name": "Madrid"}]


def test_a_link_without_keywords_is_not_sorted_by_relevance(monkeypatch):
    sent = []
    monkeypatch.setattr(api, "fetch_search_link", lambda link: {"search": {
        "filters": {"category": {"id": "13"}}, "sort": {"criteria": "relevance", "direction": "desc"}}})
    monkeypatch.setattr(api, "fetch_search", lambda filters, page: sent.append(filters) or
                        load("search_price_dropped.json"))
    assert search(query="https://www.milanuncios.com/coches-de-segunda-mano/")["sort"] == "newest"
    assert sent == [{"category": "13"}]


def test_a_link_the_site_does_not_know_is_a_400(monkeypatch):
    monkeypatch.setattr(api, "fetch_search_link", lambda link: load("search_link_unknown.json"))
    with pytest.raises(ValueError) as e:
        search(query="https://www.milanuncios.com/zzzz-no-such-path/")
    assert str(e.value) == "query: milanuncios.com has no search page at this link."


def test_a_link_filter_this_api_does_not_read_is_a_400(monkeypatch):
    monkeypatch.setattr(api, "fetch_search_link", lambda link: {"search": {"filters": {"brandNew": {"x": 1}}}})
    with pytest.raises(ValueError) as e:
        search(query="https://www.milanuncios.com/anuncios/?x=1")
    assert "brandNew" in str(e.value)


def test_unknown_category_is_a_404(monkeypatch):
    monkeypatch.setattr(api, "fetch_search_first", lambda filters: load("search_no_result.json"))
    with pytest.raises(MilanunciosNotFound) as e:
        search(query="iphone", category="99999999")
    assert str(e.value) == "category 99999999 not found"


def test_a_brand_page_is_a_category_outside_the_tree(monkeypatch):
    cars = load("search_cars.json")
    brand = cars["ads"][0]["categories"][-1]
    monkeypatch.setattr(api, "fetch_search_first", lambda filters: cars)
    monkeypatch.setattr(api, "fetch_search", lambda filters, page: load("search_price_dropped.json"))
    answer = search(category=brand["id"])
    assert answer["category"] == {"id": str(brand["id"]), "name": brand["name"], "slug": brand["slug"]}
    record = api._category({"id": str(brand["id"])})
    assert [c["id"] for c in record["path"]] == ["1", "13", str(brand["id"])] and record["parent_id"] == "13"
    assert record["link"] == f"https://www.milanuncios.com/{brand['slug']}/"


def test_unknown_place_is_a_404(monkeypatch):
    def gone(kind, place_id):
        raise MilanunciosNotFound("place not found")
    monkeypatch.setattr(api, "fetch_place", gone)
    with pytest.raises(MilanunciosNotFound) as e:
        search(query="iphone", province="999")
    assert str(e.value) == "province 999 not found"


def test_page_past_the_end_is_empty_with_the_real_total(monkeypatch):
    monkeypatch.setattr(api, "fetch_search", lambda filters, page: load("search_past_end.json"))
    monkeypatch.setattr(api, "fetch_count", lambda filters: 115)
    answer = search(query="iphone", latitude=40.4168, longitude=-3.7038, radius_km=1, page=4)
    assert answer["ads"] == []
    assert answer["pagination"] == {"page": 4, "items_per_page": 100, "total_pages": 2, "total_count": 115}


# ---- ads/details, ads/bulk -----------------------------------------------------------

def test_ad_details_merges_the_store_lookups(monkeypatch):
    monkeypatch.setattr(api, "fetch_ad", lambda ad: load("ad_car_professional.json"))
    monkeypatch.setattr(api, "fetch_user_shop", lambda user_id: load("user_shop_dealer.json"))
    monkeypatch.setattr(api, "fetch_store", lambda store_id: load("store_dealer.json"))
    ad = api.ads_details(ad="624153949")
    assert ad["store"]["phone"] == "623286581" and ad["store"]["platform"] == "cnet_pro"
    assert ad["seller"]["seller_type"] == "professional"


def test_ad_details_survives_failing_store_lookups(monkeypatch):
    def down(*args, **kwargs):
        raise MilanunciosUpstreamError("HTTP 503")
    monkeypatch.setattr(api, "fetch_ad", lambda ad: load("ad_car_professional.json"))
    monkeypatch.setattr(api, "fetch_user_shop", down)
    monkeypatch.setattr(api, "fetch_store", down)
    ad = api.ads_details(ad="624153949")
    assert ad["store"]["id"] == "504102" and ad["store"]["phone"] is None and ad["store"]["platform"] is None


def test_private_ad_makes_no_store_lookup(monkeypatch):
    monkeypatch.setattr(api, "fetch_ad", lambda ad: load("ad_private.json"))
    assert api.ads_details(ad="628637042")["store"] is None


def test_unknown_ad_is_a_404(monkeypatch):
    def gone(ad):
        raise MilanunciosNotFound("ad 999999999 not found")
    monkeypatch.setattr(api, "fetch_ad", gone)
    with pytest.raises(MilanunciosNotFound) as e:
        api.ads_details(ad="999999999")
    assert str(e.value) == "ad 999999999 not found"


def test_ads_bulk(monkeypatch):
    monkeypatch.setattr(api, "fetch_ads", lambda ads: load("ads_two_one_missing.json"))
    answer = api.ads_bulk(ads=["624153949", "999999999", "628637042"])
    assert answer["requested_count"] == 3 and answer["found_count"] == 2 and answer["not_found"] == ["999999999"]
    assert [a["id"] for a in answer["ads"]] == ["624153949", "628637042"]


def test_an_answer_missing_a_piece_whose_lookup_failed_is_not_cached(monkeypatch, rows):
    def down(*args, **kwargs):
        raise MilanunciosUpstreamError("HTTP 503")
    monkeypatch.setattr(api, "fetch_ad", lambda ad: load("ad_car_professional.json"))
    monkeypatch.setattr(api, "fetch_store", lambda store_id: load("store_dealer.json"))
    monkeypatch.setattr(api, "fetch_user_shop", down)
    assert api.ads_details(ad="624153949")["store"]["phone"] is None
    assert not [namespace for namespace, _ in rows if namespace.startswith("milanuncios.details")]
    monkeypatch.setattr(api, "fetch_user_shop", lambda user_id: load("user_shop_dealer.json"))
    assert api.ads_details(ad="624153949")["store"]["phone"] == "623286581"      # asked again, and kept this time
    assert [namespace for namespace, _ in rows if namespace.startswith("milanuncios.details")]

    monkeypatch.setattr(api, "fetch_profile", lambda user_id: load("profile_dealer.json"))
    monkeypatch.setattr(api, "fetch_trust_signals", lambda user_id: load("trust_signals.json"))
    monkeypatch.setattr(api, "fetch_sales", down)
    monkeypatch.setattr(api, "fetch_seller_ads_count", lambda user_id: load("seller_ads.json"))
    assert api.sellers_details(seller="239040254")["sales_count"] is None
    monkeypatch.setattr(api, "fetch_sales", lambda user_id: load("sales.json"))
    assert api.sellers_details(seller="239040254")["sales_count"] == 0

    monkeypatch.setattr(api, "fetch_store_ads_count", down)
    assert api.stores_details(store="504102")["ads_count"] is None
    monkeypatch.setattr(api, "fetch_store_ads_count", lambda store_id: load("store_ads.json"))
    assert api.stores_details(store="504102")["ads_count"] == 7


def test_a_store_the_site_no_longer_has_is_no_failure(monkeypatch, rows):
    def gone(store_id):
        raise MilanunciosNotFound("no store")
    monkeypatch.setattr(api, "fetch_ad", lambda ad: load("ad_car_professional.json"))
    monkeypatch.setattr(api, "fetch_user_shop", lambda user_id: load("user_shop_dealer.json"))
    monkeypatch.setattr(api, "fetch_store", gone)
    assert api.ads_details(ad="624153949")["store"]["platform"] is None
    assert [namespace for namespace, _ in rows if namespace.startswith("milanuncios.details")]      # cached as it is


def test_a_value_switched_off_does_not_come_back_from_the_cache(monkeypatch, rows):
    monkeypatch.setattr(api, "fetch_ad", lambda ad: load("ad_job_wanted.json" if ad == "578057227"
                                                          else "ad_car_professional.json"))
    monkeypatch.setattr(api, "fetch_user_shop", lambda user_id: load("user_shop_dealer.json"))
    monkeypatch.setattr(api, "fetch_store", lambda store_id: load("store_dealer.json"))
    monkeypatch.setattr(api, "fetch_store_ads_count", lambda store_id: load("store_ads.json"))
    monkeypatch.setattr(api, "fetch_profile", lambda user_id: load("profile_reviewed.json"))
    monkeypatch.setattr(api, "fetch_trust_signals", lambda user_id: load("trust_signals.json"))
    monkeypatch.setattr(api, "fetch_sales", lambda user_id: load("sales.json"))
    monkeypatch.setattr(api, "fetch_seller_ads_count", lambda user_id: load("seller_ads.json"))
    monkeypatch.setattr(api, "fetch_reviews", lambda user_id: load("reviews_one.json"))
    monkeypatch.setattr(api, "fetch_search", lambda filters, page: load("search_jobs_wanted.json"))
    monkeypatch.setattr(api, "fetch_count", lambda filters: 12000)
    monkeypatch.setattr(api.config, "MILANUNCIOS_REVIEWER_IDS", True, raising=False)

    def answers():
        return (api.ads_details(ad="624153949"), api.ads_details(ad="578057227"),
                api.sellers_details(seller="48030732"), api.sellers_reviews(seller="48030732"),
                api.stores_details(store="504102"), search(category="13"))

    ad, job, seller, reviews, store, listing = answers()                # every row is cached with the switches on
    assert ad["store"]["phone"] == store["phone"] == seller["store"]["phone"] == "623286581"
    assert ad["seller"]["location"]["latitude"] == 42.4215 and seller["location"]["postcode"] == "28914"
    assert job["resume"]["experience"] and listing["ads"][3]["resume"]["experience"]
    assert reviews["reviews"][0]["reviewer"]["id"] == "2631194"

    for switch in ("MILANUNCIOS_STORE_PHONE", "MILANUNCIOS_SELLER_LOCATION", "MILANUNCIOS_RESUME",
                   "MILANUNCIOS_REVIEWER_IDS"):
        monkeypatch.setattr(api.config, switch, False, raising=False)
    ad, job, seller, reviews, store, listing = answers()
    assert ad["store"]["phone"] is None and store["phone"] is None and seller["store"]["phone"] is None
    assert ad["seller"]["location"]["latitude"] is None and ad["seller"]["member_since"] == "2026"
    assert seller["location"] == {"city": "Leganés", "province": "Madrid", "postcode": None, "latitude": None,
                                  "longitude": None} and seller["member_since"] == "2016"
    assert job["resume"] is None and all(row["resume"] is None for row in listing["ads"])
    assert reviews["reviews"][0]["reviewer"]["id"] is None and reviews["reviews"][0]["reviewer"]["link"] is None


# ---- sellers -------------------------------------------------------------------------

def test_seller_details(monkeypatch):
    monkeypatch.setattr(api, "fetch_profile", lambda user_id: load("profile_dealer.json"))
    monkeypatch.setattr(api, "fetch_trust_signals", lambda user_id: load("trust_signals.json"))
    monkeypatch.setattr(api, "fetch_sales", lambda user_id: load("sales.json"))
    monkeypatch.setattr(api, "fetch_user_shop", lambda user_id: load("user_shop_dealer.json"))
    monkeypatch.setattr(api, "fetch_store", lambda store_id: load("store_dealer.json"))
    monkeypatch.setattr(api, "fetch_seller_ads_count", lambda user_id: load("seller_ads.json"))
    seller = api.sellers_details(seller="239040254")
    assert list(seller) == ["id", "name", "link", "seller_type", "avatar", "rating", "reviews_count", "ads_count",
                            "sales_count", "has_trusted_badge", "is_email_verified", "member_since", "location",
                            "store"]
    assert seller["seller_type"] == "professional" and seller["ads_count"] == 206
    assert seller["sales_count"] == 0 and seller["has_trusted_badge"] is False
    assert seller["store"]["id"] == "504102" and seller["store"]["created_at"] == "2024-06-07T11:23:54Z"


def test_private_seller_without_a_store_or_a_trust_record(monkeypatch):
    def gone(user_id):
        raise MilanunciosNotFound("no store")
    unknown = {"errors": [{"code": "SystemProblemsException"}]}
    monkeypatch.setattr(api, "fetch_profile", lambda user_id: load("profile_private.json"))
    monkeypatch.setattr(api, "fetch_trust_signals", lambda user_id: unknown)
    monkeypatch.setattr(api, "fetch_sales", lambda user_id: unknown)
    monkeypatch.setattr(api, "fetch_user_shop", gone)
    monkeypatch.setattr(api, "fetch_seller_ads_count", lambda user_id: load("seller_ads_unknown.json"))
    seller = api.sellers_details(seller="237728366")
    assert seller["seller_type"] == "private" and seller["store"] is None
    assert seller["has_trusted_badge"] is None and seller["sales_count"] is None and seller["ads_count"] == 0


def test_unknown_seller_is_a_404_everywhere(monkeypatch):
    def gone(user_id):
        raise MilanunciosNotFound("user not found")
    monkeypatch.setattr(api, "fetch_profile", gone)
    monkeypatch.setattr(api, "fetch_seller_ads", lambda user_id, page: load("seller_ads_unknown.json"))
    for call in (api.sellers_details, api.sellers_reviews):
        with pytest.raises(MilanunciosNotFound) as e:
            call(seller="999999999999")
        assert str(e.value) == "seller 999999999999 not found"
    with pytest.raises(MilanunciosNotFound):
        api.sellers_ads(seller="999999999999", page=1)


def test_seller_ads(monkeypatch):
    monkeypatch.setattr(api, "fetch_seller_ads", lambda user_id, page: load("seller_ads.json"))
    answer = api.sellers_ads(seller="13384453", page=1)
    assert answer["seller"] == {"id": "13384453", "name": "Renuevamovil",
                                "link": "https://www.milanuncios.com/anuncios-usuario/renuevamovil-13384453.htm"}
    assert answer["pagination"]["total_count"] == 206 and len(answer["ads"]) == 5
    assert "distance_meters" not in answer["ads"][0] and "reserve_status" in answer["ads"][0]


def test_seller_reviews(monkeypatch):
    monkeypatch.setattr(api, "fetch_profile", lambda user_id: load("profile_many_reviews.json"))
    monkeypatch.setattr(api, "fetch_reviews", lambda user_id: load("reviews_many.json.gz"))
    answer = api.sellers_reviews(seller="212400240")
    assert answer["seller"] == {"id": "212400240", "name": "GAMES PRIME",
                                "link": "https://www.milanuncios.com/anuncios-usuario/games-prime-212400240.htm",
                                "rating": 4.85, "reviews_count": 139}
    assert answer["count"] == 139 == len(answer["reviews"])
    assert answer["reviews"][0]["reviewer"]["id"] is None


# ---- stores --------------------------------------------------------------------------

def test_store_details(monkeypatch):
    monkeypatch.setattr(api, "fetch_store", lambda store_id: load("store_agency.json"))
    monkeypatch.setattr(api, "fetch_user_shop", lambda user_id: load("user_shop_agency.json"))
    monkeypatch.setattr(api, "fetch_store_ads_count", lambda store_id: load("store_ads.json"))
    store = api.stores_details(store="446275")
    assert store["id"] == "446275" and store["name"] == "ACiertocasa (API)" and store["ads_count"] == 7
    assert store["phone"] == "915255411" and store["platform"] == "fotocasa_pro"
    assert store["link"] == "https://www.milanuncios.com/tiendas-profesionales/aciertocasa-api-446275"


def test_store_ads_and_an_unknown_store(monkeypatch):
    monkeypatch.setattr(api, "fetch_store", lambda store_id: load("store_agency.json"))
    monkeypatch.setattr(api, "fetch_user_shop", lambda user_id: load("user_shop_agency.json"))
    monkeypatch.setattr(api, "fetch_store_ads", lambda store_id, page: load("store_ads.json"))
    answer = api.stores_ads(store="446275", page=1)
    assert answer["store"] == {"id": "446275", "name": "ACiertocasa (API)",
                               "link": "https://www.milanuncios.com/tiendas-profesionales/aciertocasa-api-446275"}
    assert len(answer["ads"]) == 7 and "reserve_status" not in answer["ads"][0]

    def gone(store_id):
        raise MilanunciosNotFound("no store")
    monkeypatch.setattr(api, "fetch_store", gone)
    for call, extra in ((api.stores_details, {}), (api.stores_ads, {"page": 1})):
        with pytest.raises(MilanunciosNotFound) as e:
            call(store="999999999", **extra)
        assert str(e.value) == "store 999999999 not found"


# ---- dictionaries --------------------------------------------------------------------

def test_suggestions_and_locations(monkeypatch):
    monkeypatch.setattr(api, "fetch_suggestions", lambda term: load("suggestions_iph.json"))
    monkeypatch.setattr(api, "fetch_locations", lambda term: load("locations_none.json"))
    assert api.search_suggestions(query="iph")["count"] == 10
    assert api.locations_search(query="zzqq") == {"query": "zzqq", "count": 0, "locations": []}


def test_categories_list():
    whole = api.categories_list()
    assert whole["categories_count"] == 1118 and len(whole["categories"]) == 17
    motor = api.categories_list(category={"slug": "motor"})
    assert motor["id"] == "1" and motor["subcategories_count"] == sum(
        1 for _ in _walk(motor["subcategories"])) and len(motor["subcategories"]) == 20
    leaf = api.categories_list(category={"id": "131"})
    assert leaf["name"] == "Venta de pisos" and leaf["subcategories"] == [] and leaf["parent_id"] == "122"
    with pytest.raises(MilanunciosNotFound) as e:
        api.categories_list(category={"id": "99999999"})
    assert str(e.value) == "category 99999999 is not in the category tree"


def _walk(nodes):
    for node in nodes:
        yield node
        yield from _walk(node["subcategories"])


def test_categories_filters(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_filters_form", lambda category_id=None: asked.append(category_id) or
                        load("form_cars.json" if category_id else "form_all.json"))
    cars = api.categories_filters(category={"slug": "coches-de-segunda-mano"})
    assert cars["category"] == {"id": "13", "name": "Coches", "slug": "coches-de-segunda-mano"}
    assert cars["form"] == "milanuncios-filters-form-car" and cars["count"] == 18 == len(cars["filters"])
    every = api.categories_filters(category=None)
    assert every["category"] is None and every["count"] == 5
    assert asked == ["13", None]
