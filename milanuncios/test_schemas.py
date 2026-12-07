"""Offline tests for the /milanuncios/* request schemas, the reference
resolvers and the request -> search-call mapping.

    python -m pytest milanuncios/test_schemas.py -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from milanuncios import refs, schemas  # noqa: E402
from schema_fields import load_query  # noqa: E402

AD_LINK = "https://www.milanuncios.com/volkswagen-de-segunda-mano/volkswagen-golf-sportsvan-624153949.htm"
SELLER_LINK = "https://www.milanuncios.com/anuncios-usuario/celia-de-la-morena-48030732.htm"
STORE_LINK = "https://www.milanuncios.com/tiendas-profesionales/virmocion-504102"
SEARCH_LINK = "https://www.milanuncios.com/coches-de-segunda-mano-en-madrid/?desde=1000&hasta=9000&orden=baratos"


def error_of(schema, query):
    data, body = load_query(schema, query)
    assert data is None, data
    return body["error"]


# ---- refs --------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("624153949", "624153949"),
    (" 624153949 ", "624153949"),
    (AD_LINK, "624153949"),
    (AD_LINK + "?stc=cx#fotos", "624153949"),
    ("www.milanuncios.com/iphone/iphone-14-256gb-615274244.htm", "615274244"),
    ("//www.milanuncios.com/iphone/iphone-14-256gb-615274244.htm", "615274244"),
    ("http://milanuncios.com/iphone/iphone-14-256gb-615274244.htm", "615274244"),
    ("/iphone/iphone-14-256gb-615274244.htm", "615274244"),
    ("https://www.milanuncios.com/venta-de-pisos-en-madrid-madrid/madrid-capital-626000251.htm", "626000251"),
])
def test_resolve_ad(value, expected):
    assert refs.resolve_ad(value) == expected


@pytest.mark.parametrize("value", [
    "", "abc", "62415394x", "1234567890123", "624153949,628637042", "https://example.com/a-624153949.htm",
    "https://www.milanuncios.com/coches-de-segunda-mano/", SELLER_LINK.replace("48030732", "x"), STORE_LINK,
    "https://www.milanuncios.com/iphone/iphone-12345.htm",          # five digits: no ad id is that short
    AD_LINK + "?" + "x" * 300,
])
def test_resolve_ad_rejects(value):
    with pytest.raises(ValueError) as e:
        refs.resolve_ad(value)
    assert "ad id" in str(e.value) or "milanuncios.com link" in str(e.value) or "maximum length" in str(e.value)


def test_resolve_ads():
    assert refs.resolve_ads(f"624153949, {AD_LINK} ,628637042,,") == ["624153949", "628637042"]
    with pytest.raises(ValueError):
        refs.resolve_ads(" , ")
    with pytest.raises(ValueError):
        refs.resolve_ads("624153949,not an ad")
    ids = ",".join(str(600000000 + n) for n in range(refs.MAX_BULK_ADS))
    assert len(refs.resolve_ads(ids)) == 100
    with pytest.raises(ValueError) as e:
        refs.resolve_ads(ids + ",999999999")
    assert str(e.value) == "At most 100 ads per call."


@pytest.mark.parametrize("value, expected", [
    ("48030732", "48030732"),
    (SELLER_LINK, "48030732"),
    (SELLER_LINK + "?fromSearch=1", "48030732"),
    ("https://www.milanuncios.com/anuncios-usuario/48030732.htm", "48030732"),
    ("www.milanuncios.com/anuncios-usuario/aciertocasa-api-231785050.htm", "231785050"),
    ("/anuncios-usuario/usuario-2631194.htm", "2631194"),
])
def test_resolve_seller(value, expected):
    assert refs.resolve_seller(value) == expected


@pytest.mark.parametrize("value", ["", "celia", "4803073x", AD_LINK, STORE_LINK,
                                   "https://example.com/anuncios-usuario/celia-48030732.htm",
                                   "https://www.milanuncios.com/anuncios-usuario/"])
def test_resolve_seller_rejects(value):
    with pytest.raises(ValueError) as e:
        refs.resolve_seller(value)
    assert "user id" in str(e.value) or "milanuncios.com link" in str(e.value)


@pytest.mark.parametrize("value, expected", [
    ("504102", "504102"),
    (STORE_LINK, "504102"),
    (STORE_LINK + "/", "504102"),
    ("www.milanuncios.com/tiendas-profesionales/aciertocasa-api-446275?pagina=2", "446275"),
    ("/tiendas-profesionales/446275", "446275"),
])
def test_resolve_store(value, expected):
    assert refs.resolve_store(value) == expected


@pytest.mark.parametrize("value", ["", "virmocion", AD_LINK, SELLER_LINK,
                                   "https://example.com/tiendas-profesionales/virmocion-504102",
                                   "https://www.milanuncios.com/tiendas-profesionales/"])
def test_resolve_store_rejects(value):
    with pytest.raises(ValueError) as e:
        refs.resolve_store(value)
    assert "store id" in str(e.value) or "milanuncios.com link" in str(e.value)


@pytest.mark.parametrize("value, expected", [
    ("13", {"id": "13"}),
    ("coches-de-segunda-mano", {"slug": "coches-de-segunda-mano"}),
    ("Coches-De-Segunda-Mano", {"slug": "coches-de-segunda-mano"}),
    ("https://www.milanuncios.com/coches-de-segunda-mano/", {"path": "/coches-de-segunda-mano/"}),
    ("https://www.milanuncios.com/venta-de-pisos-en-madrid/?desde=1000", {"path": "/venta-de-pisos-en-madrid/"}),
    ("www.milanuncios.com/audi-a3-de-segunda-mano", {"path": "/audi-a3-de-segunda-mano/"}),
    ("/motor/", {"path": "/motor/"}),
])
def test_resolve_category(value, expected):
    assert refs.resolve_category(value) == expected


@pytest.mark.parametrize("value", ["", "a b", "coches!", AD_LINK, "https://www.milanuncios.com/",
                                   "https://www.milanuncios.com/anuncios/", "https://example.com/motor/", "x"])
def test_resolve_category_rejects(value):
    with pytest.raises(ValueError) as e:
        refs.resolve_category(value)
    assert "category" in str(e.value) or "milanuncios.com link" in str(e.value)


def test_resolve_query():
    assert refs.resolve_query("  iphone 13 ") == {"text": "iphone 13"}
    assert refs.resolve_query("coches-de-segunda-mano") == {"text": "coches-de-segunda-mano"}
    assert refs.resolve_query(SEARCH_LINK) == {
        "link": "/coches-de-segunda-mano-en-madrid/?desde=1000&hasta=9000&orden=baratos"}
    assert refs.resolve_query("www.milanuncios.com/anuncios/?s=iphone") == {"link": "/anuncios/?s=iphone"}
    assert refs.resolve_query("https://www.milanuncios.com/motor/") == {"link": "/motor/"}
    # a path pasted percent-encoded is read as written on the site (the fetcher encodes it once, itself)
    assert refs.resolve_query("https://www.milanuncios.com/anuncios-en-santa-maria-del-cami-%28isla-de-mallorca%29/"
                              "?s=silla%20de%20montar") == {
        "link": "/anuncios-en-santa-maria-del-cami-(isla-de-mallorca)/?s=silla%20de%20montar"}
    for link in (AD_LINK, SELLER_LINK, STORE_LINK):
        with pytest.raises(ValueError) as e:
            refs.resolve_query(link)
        assert "give keywords or a search link" in str(e.value)
    with pytest.raises(ValueError) as e:
        refs.resolve_query("https://www.wallapop.com/search?kw=iphone")
    assert str(e.value) == "Must be a milanuncios.com link."
    with pytest.raises(ValueError) as e:
        refs.resolve_query("x" * 501)
    assert str(e.value) == "Longer than maximum length 500."
    assert refs.resolve_query("x" * 500) == {"text": "x" * 500}


def test_links():
    assert refs.site_link("/iphone/x-1.htm") == "https://www.milanuncios.com/iphone/x-1.htm"
    assert refs.site_link("tiendas-profesionales/a-1") == "https://www.milanuncios.com/tiendas-profesionales/a-1"
    assert refs.site_link("https://www.milanuncios.com/x") == "https://www.milanuncios.com/x"
    assert refs.site_link("") is None and refs.site_link(None) is None
    assert refs.photo_link("images.milanuncios.com/api/v1/a") == "https://images.milanuncios.com/api/v1/a"
    assert refs.photo_link("//images.milanuncios.com/a") == "https://images.milanuncios.com/a"
    assert refs.photo_link("https://images-re.milanuncios.com/a") == "https://images-re.milanuncios.com/a"
    assert refs.photo_link(None) is None and refs.photo_link(" ") is None
    assert refs.seller_link("239040254", "VIRMOCIÓN") == \
        "https://www.milanuncios.com/anuncios-usuario/virmocion-239040254.htm"
    assert refs.seller_link("231785050", "ACiertocasa (API)") == \
        "https://www.milanuncios.com/anuncios-usuario/aciertocasa-api-231785050.htm"
    assert refs.seller_link("9", None) == "https://www.milanuncios.com/anuncios-usuario/usuario-9.htm"
    assert refs.seller_link(None, "x") is None
    assert refs.user_urn("48030732") == "sdrn:milanuncios:user:48030732"
    assert refs.urn_user_id("sdrn:milanuncios:user:2631194") == "2631194"
    assert refs.urn_user_id("sdrn:milanuncios:user:") is None and refs.urn_user_id(None) is None


# ---- ads/search --------------------------------------------------------------------

def test_search_defaults():
    data, error = load_query(schemas.AdsSearchSchema, {})
    assert error is None
    assert data.pop("page") == 1
    assert set(data.values()) == {None}
    assert refs.search_params(data) == {}


def test_search_full():
    data, error = load_query(schemas.AdsSearchSchema, {
        "query": "  golf  gti ", "category": "13", "region": "55", "province": "28", "city": "44",
        "latitude": "40.4168", "longitude": "-3.7038", "radius_km": "2.5", "price_min": "1000", "price_max": "9000",
        "seller_type": "private", "ad_type": "wanted", "shipping_only": "true", "price_dropped_only": "1",
        "condition": "new, good", "published_within_days": "7", "sort": "mileage_asc", "brand": "Volkswagen",
        "model": "Golf", "year_min": "2015", "year_max": "2020", "mileage_min": "10000", "mileage_max": "90000",
        "power_min": "100", "power_max": "250", "fuel": "diesel,lpg", "transmission": "automatic", "doors": "5",
        "seats": "5,7", "color": "black", "eco_label": "zero,eco", "has_warranty": "yes", "certified_only": "false",
        "bedrooms_min": "2", "bedrooms_max": "4", "bathrooms_min": "1", "bathrooms_max": "2", "surface_min": "60",
        "surface_max": "120", "floor": "ground,floor_3", "extras": "elevator,garage", "beach_distance_max": "500",
        "page": "2"})
    assert error is None
    assert data["query"] == {"text": "golf gti"} and data["category"] == {"id": "13"} and data["page"] == 2
    assert data["sort"] == "mileage_asc" and data["has_warranty"] is True and data["certified_only"] is False
    assert refs.search_params(data) == {
        "region": "55", "province": "28", "city": "44", "priceFrom": 1000, "priceTo": 9000, "sellerType": "private",
        "transaction": "demand", "itemCondition": "BRAND_NEW,GOOD_CONDITION", "publicationDateFrom": 7,
        "brand": "Volkswagen", "model": "Golf", "yearFrom": 2015, "yearTo": 2020, "kilometersFrom": 10000,
        "kilometersTo": 90000, "hpFrom": 100, "hpTo": 250, "fuels": "diesel,glp", "transmission": "automatic",
        "doors": "5", "seats": "FIVE_SEATS,SEVEN_SEATS", "color": "negro", "environmentalLabel": "0,ECO",
        "bedroomsFrom": 2, "bedroomsTo": 4, "bathroomsFrom": 1, "bathroomsTo": 2, "surfaceFrom": 60,
        "surfaceTo": 120, "floor": "GROUND,FLOOR_3", "reExtras": "ELEVATOR,GARAGE", "beachDistanceTo": 500,
        "isShippable": "true", "isPriceDropped": "true", "hasWarranty": "true",
        "latitude": 40.4168, "longitude": -3.7038, "distance": 2500}


def test_search_by_link():
    data, error = load_query(schemas.AdsSearchSchema, {"query": SEARCH_LINK, "page": "3"})
    assert error is None
    assert data["query"] == {"link": "/coches-de-segunda-mano-en-madrid/?desde=1000&hasta=9000&orden=baratos"}
    # a link may carry its own point: the distance sort is checked once the link is read
    assert load_query(schemas.AdsSearchSchema, {"query": SEARCH_LINK, "sort": "distance"})[1] is None


def test_every_sort_names_a_site_order():
    assert list(refs.SORTS) == ["relevance", "newest", "price_asc", "price_desc", "distance", "year_desc",
                                "year_asc", "mileage_asc", "surface_desc"]
    assert refs.SORTS["newest"] is None and refs.SORTS["price_asc"] == "cheap" and refs.SORTS["year_desc"] == "newest"
    for name in refs.SORTS:
        assert load_query(schemas.AdsSearchSchema, {"sort": name, "latitude": "1", "longitude": "1"})[1] is None
    assert set(refs.LINK_SORTS.values()) == set(refs.SORTS)


def test_the_radius_is_sent_in_metres():
    assert refs.search_params({"latitude": 40.4, "longitude": -3.7, "radius_km": 0.5})["distance"] == 500
    assert "distance" not in refs.search_params({"latitude": 40.4, "longitude": -3.7})
    assert refs.search_params({"radius_km": 5}) == {}


@pytest.mark.parametrize("query, message", [
    ({"province": "abc"}, "province: Must be a place id (a number) from locations/search."),
    ({"city": "0"}, "city: Must be a place id (a number) from locations/search."),
    ({"region": "-5"}, "region: Must be a place id (a number) from locations/search."),
    ({"latitude": "40"}, "longitude: latitude and longitude go together."),
    ({"longitude": "-3"}, "latitude: latitude and longitude go together."),
    ({"radius_km": "5"}, "radius_km: Needs latitude and longitude."),
    ({"sort": "distance"}, "sort: distance needs latitude and longitude."),
    ({"model": "A3"}, "model: Needs brand."),
    ({"price_min": "9", "price_max": "1"}, "price_max: Must not be below price_min."),
    ({"year_min": "2020", "year_max": "2010"}, "year_max: Must not be below year_min."),
    ({"surface_min": "90", "surface_max": "50"}, "surface_max: Must not be below surface_min."),
    ({"sort": "cheap"}, "sort: Must be one of: relevance, newest, price_asc, price_desc, distance, year_desc, "
                        "year_asc, mileage_asc, surface_desc."),
    ({"page": "84"}, "page: Must be greater than or equal to 1 and less than or equal to 83."),
    ({"page": "0"}, "page: Must be greater than or equal to 1 and less than or equal to 83."),
    ({"seller_type": "dealer"}, "seller_type: Must be one of: private, professional."),
    ({"ad_type": "supply"}, "ad_type: Must be one of: offer, wanted."),
    ({"condition": "new,broken"}, "condition: 'broken' is not one of: new, like_new, good, acceptable, poor."),
    ({"doors": "6"}, "doors: Must be one of: 2, 3, 4, 5."),
    ({"latitude": "91", "longitude": "0"},
     "latitude: Must be greater than or equal to -90 and less than or equal to 90."),
    ({"radius_km": "2000", "latitude": "1", "longitude": "1"},
     "radius_km: Must be greater than or equal to 0.1 and less than or equal to 1000."),
    ({"published_within_days": "400"},
     "published_within_days: Must be greater than or equal to 1 and less than or equal to 365."),
    ({"query": "x" * 501}, "query: Longer than maximum length 500."),
    ({"query": AD_LINK}, "query: This is the link of an ad, a profile or a store: give keywords or a search link "
                         "(https://www.milanuncios.com/anuncios/?s=iphone)."),
    ({"query": "https://example.com/anuncios/?s=x"}, "query: Must be a milanuncios.com link."),
    ({"brand": "x" * 61}, "brand: Longer than maximum length 60."),
    ({"shipping_only": "maybe"}, "shipping_only: Must be true or false."),
    ({"limit": "10"}, "limit: Unknown field."),
])
def test_search_rejects(query, message):
    assert error_of(schemas.AdsSearchSchema, query) == "Invalid parameters: " + message


def test_search_category_help():
    assert error_of(schemas.AdsSearchSchema, {"category": "a b"}) == (
        "Invalid parameters: category: Must be a category id (13), a category slug (coches-de-segunda-mano) or a "
        "milanuncios.com category link (https://www.milanuncios.com/coches-de-segunda-mano/).")


# ---- ads/details, ads/bulk ---------------------------------------------------------

def test_ad_details():
    assert load_query(schemas.AdDetailsSchema, {"ad": "624153949"})[0] == {"ad": "624153949"}
    assert load_query(schemas.AdDetailsSchema, {"ad": AD_LINK + "?x=1"})[0] == {"ad": "624153949"}
    assert error_of(schemas.AdDetailsSchema, {}) == "Invalid parameters: ad: Missing data for required field."
    assert error_of(schemas.AdDetailsSchema, {"ad": " "}) == "Invalid parameters: ad: Must not be empty."
    assert error_of(schemas.AdDetailsSchema, {"ad": "abc"}) == (
        "Invalid parameters: ad: Must be a Milanuncios ad id (624153949) or an ad link "
        "(https://www.milanuncios.com/.../volkswagen-golf-624153949.htm).")
    assert error_of(schemas.AdDetailsSchema, {"ad": "624153949", "url": AD_LINK}) == \
        "Invalid parameters: url: Unknown field."


def test_ads_bulk():
    data, _ = load_query(schemas.AdsBulkSchema, {"ads": f"624153949, {AD_LINK},628637042"})
    assert data == {"ads": ["624153949", "628637042"]}
    ids = ",".join(str(600000000 + n) for n in range(101))
    assert error_of(schemas.AdsBulkSchema, {"ads": ids}) == "Invalid parameters: ads: At most 100 ads per call."
    assert "ad id" in error_of(schemas.AdsBulkSchema, {"ads": "624153949,x"})
    assert error_of(schemas.AdsBulkSchema, {}) == "Invalid parameters: ads: Missing data for required field."


# ---- sellers, stores ---------------------------------------------------------------

def test_seller():
    assert load_query(schemas.SellerSchema, {"seller": SELLER_LINK})[0] == {"seller": "48030732"}
    assert load_query(schemas.SellerAdsSchema, {"seller": "48030732"})[0] == {"seller": "48030732", "page": 1}
    assert load_query(schemas.SellerAdsSchema, {"seller": "48030732", "page": "83"})[0]["page"] == 83
    assert error_of(schemas.SellerSchema, {"seller": "celia"}) == (
        "Invalid parameters: seller: Must be a Milanuncios user id (48030732) or a profile link "
        "(https://www.milanuncios.com/anuncios-usuario/name-48030732.htm).")
    assert error_of(schemas.SellerSchema, {"seller": "48030732", "page": "2"}) == \
        "Invalid parameters: page: Unknown field."
    assert "page:" in error_of(schemas.SellerAdsSchema, {"seller": "48030732", "page": "84"})


def test_store():
    assert load_query(schemas.StoreSchema, {"store": STORE_LINK})[0] == {"store": "504102"}
    assert load_query(schemas.StoreAdsSchema, {"store": "504102", "page": "2"})[0] == {"store": "504102", "page": 2}
    assert error_of(schemas.StoreSchema, {"store": SELLER_LINK}) == (
        "Invalid parameters: store: Must be a Milanuncios store id (504102) or a store link "
        "(https://www.milanuncios.com/tiendas-profesionales/name-504102).")
    assert error_of(schemas.StoreSchema, {}) == "Invalid parameters: store: Missing data for required field."


# ---- dictionaries ------------------------------------------------------------------

def test_suggestions_and_locations():
    assert load_query(schemas.SuggestionsSchema, {"query": " iph "})[0] == {"query": "iph"}
    assert load_query(schemas.LocationsSearchSchema, {"query": "mad"})[0] == {"query": "mad"}
    for schema in (schemas.SuggestionsSchema, schemas.LocationsSearchSchema):
        assert error_of(schema, {}) == "Invalid parameters: query: Missing data for required field."
        assert error_of(schema, {"query": "x" * 101}) == "Invalid parameters: query: Length must be between 1 and 100."


def test_categories():
    assert load_query(schemas.CategoriesListSchema, {})[0] == {"category": None}
    assert load_query(schemas.CategoriesListSchema, {"category": "13"})[0] == {"category": {"id": "13"}}
    assert load_query(schemas.CategoryFiltersSchema, {})[0] == {"category": None}
    assert load_query(schemas.CategoryFiltersSchema, {"category": "coches-de-segunda-mano"})[0] == {
        "category": {"slug": "coches-de-segunda-mano"}}
    assert "category:" in error_of(schemas.CategoryFiltersSchema, {"category": "a b"})


def test_every_param_is_documented():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and schema is not schemas.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name} has no description"


def test_the_filter_form_maps_only_to_params_the_search_takes():
    search_fields = set(schemas.AdsSearchSchema().fields)
    for field_id, (params, _) in refs.FORM_PARAMS.items():
        assert set(params) <= search_fields, field_id
    assert set(refs.SEARCH_PARAMS) | set(refs.SEARCH_SWITCHES) <= search_fields


# ---- empty params (a form or an automation that sends every field) -------------------

from marshmallow import Schema as _Schema  # noqa: E402
from schema_fields import load_query as _load_query  # noqa: E402

_REQUIRED = {"ad": "624153949",
             "ads": "624153949,624153950",
             "query": "silla",
             "seller": "12345678",
             "store": "12345"}
# what a schema needs besides the values above before it loads at all
_ALSO = {}
_EVERY_SCHEMA = [value for value in vars(schemas).values()
                 if isinstance(value, type) and issubclass(value, _Schema) and value.__module__ == schemas.__name__
                 and value is not schemas.BaseSchema and not value.__name__.startswith("_")]


@pytest.mark.parametrize("schema", _EVERY_SCHEMA, ids=lambda s: s.__name__)
def test_an_empty_optional_param_is_the_absent_param(schema):
    # `page=` was refused as not a valid integer, `sort=` lost its default, a text with a length check was a 500
    fields = {field.data_key or name: field for name, field in schema().fields.items()}
    also = _ALSO.get(schema.__name__, {})
    base = {**{key: _REQUIRED[key] for key, field in fields.items() if field.required}, **also}
    expected, error = _load_query(schema, base)
    assert error is None, error
    for key, field in fields.items():
        for empty in ("", "  "):
            data, error = _load_query(schema, dict(base, **{key: empty}))
            if field.required:
                assert data is None and key in error["errors"], key
            elif key not in also:
                assert error is None and data == expected, key
    everything = {key: "" for key in fields if key not in base}
    assert _load_query(schema, dict(base, **everything)) == (expected, None)
