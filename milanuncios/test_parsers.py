"""Offline tests for milanuncios/parsers.py against the raw captures in
fixtures/ (taken 2026-12-05, as the site sent them), plus the transport's
reading of the site's statuses and the link reader's answers.

    python -m pytest milanuncios/test_parsers.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from milanuncios import fetch, parsers, refs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

ROW_KEYS = ["id", "title", "link", "ad_type", "seller_type", "description", "price", "price_rating", "financing",
            "categories", "attributes", "extras", "photos_count", "photos", "location", "distance_meters", "seller",
            "contact_methods", "shipping", "reserve_status", "resume", "origin", "is_highlighted", "is_new",
            "published_at", "updated_at", "renewed_at"]


def load(name):
    path = os.path.join(FIXTURES, name)
    if name.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def attribute(row, name, where="attributes"):
    return next((a for a in row[where] if a["name"] == name), None)


# ---- search pages --------------------------------------------------------------------

def test_search_page_rows_and_capped_total():
    listing = parsers.parse_listing(load("search_iphone.json"), 1)
    assert listing["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 83, "total_count": 10000}
    assert [r["id"] for r in listing["ads"]] == ["615274244", "618633573", "593703845", "593529484", "617156330",
                                                 "591444718"]
    row = listing["ads"][0]
    assert list(row) == ROW_KEYS
    assert row["title"] == "IPHONE 14 256gb"
    assert row["link"] == "https://www.milanuncios.com/iphone/iphone-14-256gb-615274244.htm"
    assert row["ad_type"] == "offer" and row["seller_type"] == "professional"
    assert row["description"].startswith("IPHONE 14 256gb\nSmartphone IPHONE 14\n")
    assert row["price"] == {"amount": 385, "currency": "EUR", "includes_taxes": None, "previous_amount": None,
                            "drop_percentage": None, "financed_amount": None}
    assert row["categories"][0] == {"id": "83", "name": "Telefonía", "slug": "telefonia"}
    assert row["photos_count"] == 4 == len(row["photos"])
    assert all(p.startswith("https://images.milanuncios.com/") for p in row["photos"])
    assert row["location"]["city"] == {"id": "2889", "name": "Torrevieja", "slug": "torrevieja"}
    assert row["location"]["province"] == {"id": "3", "name": "Alicante", "slug": "alicante"}
    assert row["seller"] == {"id": "229090808", "name": "ATOCATEJA",
                             "link": "https://www.milanuncios.com/anuncios-usuario/atocateja-229090808.htm"}
    assert row["contact_methods"] == {"has_chat": False, "has_form": True, "has_phone": True, "has_whatsapp": False}
    assert row["shipping"] is None and row["resume"] is None and row["financing"] is None
    assert row["reserve_status"] == "released"
    assert row["origin"] == {"name": "outer", "provider": "milanuncios_pro"}
    assert row["is_highlighted"] is True and row["is_new"] is False
    assert row["published_at"] == "2026-09-17T10:55:53Z" and row["renewed_at"] == "2026-12-05T12:01:50Z"


def test_the_exact_total_replaces_the_capped_one():
    payload = load("search_iphone.json")
    assert parsers.parse_total(payload) == (10000, False)
    listing = parsers.parse_listing(payload, 1, total=11790)
    assert listing["pagination"]["total_count"] == 11790
    assert listing["pagination"]["total_pages"] == refs.MAX_PAGE       # the site serves 83 pages, whatever the total


def test_exact_total_of_a_small_search():
    payload = load("search_price_dropped.json")
    assert parsers.parse_total(payload) == (1636, True)
    assert parsers.parse_listing(payload, 1)["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 17,
                                                               "total_count": 1636}


def test_car_rows_carry_attributes_and_the_price_rating():
    row = parsers.parse_listing(load("search_cars.json"), 1)["ads"][0]
    assert row["id"] == "628504994" and row["price_rating"] == "fair_price"
    assert row["price"]["amount"] == 66900 and row["price"]["includes_taxes"] is True
    assert row["price"]["financed_amount"] == 66900
    assert attribute(row, "kilometers") == {"name": "kilometers", "label": "kilómetros", "value": 15000,
                                            "text": "15.000 kms"}
    assert attribute(row, "year")["value"] == 2026
    assert [c["id"] for c in row["categories"]][:2] == ["1", "13"]
    assert row["origin"] == {"name": "inner", "provider": "was"}


def test_certified_cars_carry_the_lenders_offer():
    listing = parsers.parse_listing(load("search_cars_financed.json"), 1)
    assert listing["pagination"]["total_count"] == 79 and listing["pagination"]["total_pages"] == 1
    kia, _, jaguar = listing["ads"]
    assert kia["price"]["amount"] == 25775 and kia["price"]["financed_amount"] == 23780
    offer = kia["financing"]
    assert offer["lender"] == "santander" and offer["lender_logo"].endswith("/santander.svg")
    assert offer["monthly_payment"] == 379.03 and offer["first_payment"] == 395.2 and offer["months"] == 96
    assert offer["down_payment"] == 0 and offer["financed_price"] == 23780 and offer["capital"] == 23780
    assert offer["loan_amount"] == 26103.18 and offer["total_due"] == 36402.99
    assert offer["opening_fee"] == 0 and offer["life_insurance"] == 2323.18
    assert offer["nominal_rate"] == 8.75 and offer["annual_rate"] == 12.0875
    assert offer["has_online_financing"] is False and offer["currency"] == "EUR"
    assert offer["legal_conditions"].startswith("*Ejemplo con Seguro de Vida Opcional Financiado")
    assert "<" not in offer["legal_conditions"]
    assert jaguar["financing"] is None and jaguar["price_rating"] is None


def test_property_rows_carry_extras():
    row = parsers.parse_listing(load("search_flats.json"), 1)["ads"][0]
    assert row["id"] == "612992547" and row["price"]["amount"] == 276200
    assert attribute(row, "bedrooms")["value"] == 2 and attribute(row, "bathrooms")["value"] == 1
    assert attribute(row, "elevator", "extras") == {"name": "elevator", "label": "Ascensor", "value": "yes",
                                                    "text": "Sí"}
    assert row["photos"][0].startswith("https://images-re.milanuncios.com/images/ads/")
    assert row["origin"]["provider"] == "fotocasa_pro"


def test_wanted_rows_have_no_price_and_a_resume():
    rows = parsers.parse_listing(load("search_jobs_wanted.json"), 1)["ads"]
    first = rows[0]
    assert first["ad_type"] == "wanted" and first["seller_type"] == "private"
    assert first["price"]["amount"] is None                          # the site stores 0
    assert first["photos"] == [] and first["photos_count"] == 0
    assert first["reserve_status"] == "non_reservable"
    assert first["resume"] == {"experience": [], "education": [], "languages": []}
    with_history = next(r for r in rows if r["id"] == "620832866")
    assert len(with_history["resume"]["experience"]) == 1
    hidden = parsers.parse_listing(load("search_jobs_wanted.json"), 1, with_resume=False)["ads"]
    assert all(r["resume"] is None for r in hidden)


def test_price_drop():
    row = parsers.parse_listing(load("search_price_dropped.json"), 1)["ads"][0]
    assert row["price"] == {"amount": 40000, "currency": "EUR", "includes_taxes": False, "previous_amount": 42500,
                            "drop_percentage": 6, "financed_amount": None}
    assert attribute(row, "seats")["value"] == "six_seats" and attribute(row, "fuel")["value"] == "diesel"


def test_shippable_row():
    row = parsers.parse_listing(load("search_shippable.json"), 1)["ads"][0]
    assert row["shipping"] == {"is_shippable": True, "type": "maexpress", "package_weight": "up_to_2kg",
                               "checkout_link": None}
    assert row["is_new"] is True
    assert attribute(row, "itemCondition")["value"] in refs.CONDITION_NAMES


def test_search_around_a_point_says_the_distance_in_metres():
    listing = parsers.parse_listing(load("search_near_madrid.json"), 1)
    assert listing["pagination"]["total_count"] == 115 and listing["pagination"]["total_pages"] == 2
    distances = [r["distance_meters"] for r in listing["ads"]]
    assert distances[0] == 3 and distances == sorted(distances) and max(distances) <= 1000


def test_no_result():
    listing = parsers.parse_listing(load("search_no_result.json"), 1)
    assert listing == {"ads": [], "pagination": {"page": 1, "items_per_page": 100, "total_pages": 0,
                                                 "total_count": 0}}


def test_page_past_the_end_is_empty_and_takes_the_total_it_is_given():
    payload = load("search_past_end.json")
    assert parsers.answered_page(payload) == 4 and parsers.parse_total(payload) == (0, True)
    listing = parsers.parse_listing(payload, 4, total=115)
    assert listing["ads"] == []
    assert listing["pagination"] == {"page": 4, "items_per_page": 100, "total_pages": 2, "total_count": 115}


def test_page_past_the_sites_depth_is_empty_not_page_one_again():
    payload = load("search_past_cap.json.gz")
    assert parsers.answered_page(payload) == 1 and len(payload["ads"]) == 30     # the site answers page 1
    listing = parsers.parse_listing(payload, 84)
    assert listing["ads"] == []
    assert listing["pagination"] == {"page": 84, "items_per_page": 100, "total_pages": 83, "total_count": 10000}


def test_dirty_and_empty_attribute_values():
    rows = parsers.parse_attributes([
        {"field": {"formatted": "color", "raw": "color"}, "value": {"formatted": "negro", "raw": "negronull"}},
        {"field": {"formatted": "cambio", "raw": "transmission"}, "value": {"formatted": "MANUAL", "raw": "MANUAL"}},
        {"field": {"formatted": "plazas", "raw": "seats"}, "value": {"formatted": "", "raw": "NONE_SELECTED"}},
        {"field": {"formatted": "peso", "raw": "weight"}, "value": {"formatted": "", "raw": "none"}},
        {"field": {"formatted": "CV", "raw": "hp"}, "value": {"formatted": "130 CV", "raw": "130"}},
        {"field": {"formatted": "x", "raw": None}, "value": {"formatted": "x", "raw": "x"}},
        "junk",
    ])
    assert [(r["name"], r["value"]) for r in rows] == [("color", "negro"), ("transmission", "manual"), ("hp", 130)]


def test_listing_tolerates_missing_pieces():
    assert parsers.parse_listing({}, 1) == {"ads": [], "pagination": {"page": 1, "items_per_page": 100,
                                                                      "total_pages": 0, "total_count": 0}}
    row = parsers.parse_ads({"ads": [{"id": 5}, {"title": "no id"}, None], "status": []})[0]
    assert list(row) == ROW_KEYS and row["id"] == "5" and row["title"] is None and row["link"] is None
    assert row["price"]["amount"] is None and row["photos"] == [] and row["location"]["city"] is None
    assert row["seller"] == {"id": None, "name": None, "link": None}


# ---- rows by id, by user, by store ---------------------------------------------------

def test_bulk_keeps_the_asked_order_and_names_the_missing():
    batch = parsers.parse_bulk(load("ads_two_one_missing.json"), ["999999999", "628637042", "624153949"])
    assert [r["id"] for r in batch["ads"]] == ["628637042", "624153949"]
    assert batch["not_found"] == ["999999999"]
    assert batch["ads"][1]["title"].startswith("VOLKSWAGEN Golf Sportsvan")
    # the by-id answer's status list is one row for the whole id list: no reserve status
    assert all("reserve_status" not in r for r in batch["ads"])
    # nor what a search page alone says of a row
    assert [k for k in ROW_KEYS if k not in ("reserve_status", *parsers.SEARCH_ONLY)] == list(batch["ads"][0])


def test_bulk_with_no_known_id():
    assert parsers.parse_bulk(load("ads_none.json"), ["999999999"]) == {"ads": [], "not_found": ["999999999"]}


def test_seller_ads():
    listing = parsers.parse_listing(load("seller_ads.json"), 1, from_search=False)
    assert [k for k in ROW_KEYS if k not in parsers.SEARCH_ONLY] == list(listing["ads"][0])
    assert listing["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 3, "total_count": 206}
    assert {r["seller"]["id"] for r in listing["ads"]} == {"13384453"}
    assert listing["ads"][0]["seller"]["link"] == "https://www.milanuncios.com/anuncios-usuario/renuevamovil-13384453.htm"
    assert listing["ads"][0]["published_at"] == "2014-09-04T14:46:50Z"
    assert listing["ads"][0]["reserve_status"] == "released"


def test_unknown_seller_answers_an_empty_list():
    assert parsers.parse_listing(load("seller_ads_unknown.json"), 1)["pagination"]["total_count"] == 0


def test_store_ads_have_no_status_list():
    listing = parsers.parse_listing(load("store_ads.json"), 1, from_search=False)
    assert [k for k in ROW_KEYS if k not in ("reserve_status", *parsers.SEARCH_ONLY)] == list(listing["ads"][0])
    assert listing["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 1, "total_count": 7}
    assert len(listing["ads"]) == 7 and listing["ads"][0]["price"]["amount"] == 895000
    assert all("reserve_status" not in r for r in listing["ads"])
    dropped = next(r for r in listing["ads"] if r["price"]["previous_amount"])
    assert dropped["price"]["previous_amount"] == 220000 and dropped["price"]["drop_percentage"] == 1


def test_unknown_store_answers_no_pagination_block():
    payload = load("store_ads_unknown.json")
    assert parsers.answered_page(payload) is None
    assert parsers.parse_listing(payload, 1) == {"ads": [], "pagination": {"page": 1, "items_per_page": 100,
                                                                           "total_pages": 0, "total_count": 0}}


# ---- one ad in full ------------------------------------------------------------------

def test_dealer_car_in_full():
    ad = parsers.parse_ad(load("ad_car_professional.json"), load("user_shop_dealer.json"), load("store_dealer.json"))
    assert ad["id"] == "624153949" and ad["title"].startswith("VOLKSWAGEN Golf Sportsvan Advance")
    assert ad["price"]["amount"] == 16899 and ad["price"]["includes_taxes"] is True
    assert ad["price_rating"] == "very_high_price"
    assert ad["price_indicator"] == {"rating": "very_high_price", "rank": 1, "average_amount": 14600,
                                     "difference_amount": 2299, "range_from": 14600, "range_to": 14600,
                                     "currency": "EUR"}
    assert ad["vehicle"] == {"brand": "VOLKSWAGEN", "model": "Golf Sportsvan", "year": 2018, "mileage_km": 143335,
                             "fuel": "gasoline", "transmission": "manual", "doors": 5, "engine": "130 CV"}
    assert attribute(ad, "hp")["value"] == 130 and attribute(ad, "transmission")["value"] == "manual"
    assert ad["photos_count"] == 39 and [c["id"] for c in ad["categories"]] == ["1", "13", "855"]
    seller = ad["seller"]
    assert seller["id"] == "239040254" and seller["name"] == "VIRMOCIÓN"
    assert seller["link"] == "https://www.milanuncios.com/anuncios-usuario/virmocion-239040254.htm"
    assert seller["seller_type"] == "professional"          # the profile says "private"; the store proves otherwise
    assert seller["member_since"] == "2026-06-11T13:50:39Z"
    assert ad["store"] == {
        "id": "504102", "name": "VIRMOCIÓN",
        "link": "https://www.milanuncios.com/tiendas-profesionales/virmocion-504102",
        "description": None, "logo": None, "phone": "623286581", "phone_2": None,
        "address": {"street": "Avd. de Covelo, 15 (Samieira - Poio)", "city": "Raxo (San Gregorio)",
                    "province": "Pontevedra", "postcode": "36992", "text": "36992, Pontevedra (Raxo (San Gregorio))"},
        "ads_provinces": ["Pontevedra"], "platform": "cnet_pro", "plan": "expert", "has_profile_page": True,
        "seller_id": "239040254", "created_at": "2024-06-07T11:23:54Z",
    }
    assert ad["shipping"] == {"is_shippable": False, "type": None, "package_weight": None, "checkout_link": None,
                              "carriers": []}
    assert ad["is_reserved"] is False and ad["reserve_status"] == "released"
    assert ad["favorites_count"] == 1 and ad["shares_count"] == 0
    assert "financing" not in ad and "distance_meters" not in ad


def test_ad_without_the_store_lookups_and_with_the_switches_off():
    ad = parsers.parse_ad(load("ad_car_professional.json"))
    assert ad["store"]["id"] == "504102" and ad["store"]["phone"] is None and ad["store"]["seller_id"] is None
    assert ad["store"]["address"]["postcode"] == "36992"
    hidden = parsers.parse_ad(load("ad_car_professional.json"), load("user_shop_dealer.json"), with_phone=False,
                              with_seller_location=False)
    assert hidden["store"]["phone"] is None
    assert hidden["seller"]["location"] == {"city": "Raxo (San Gregorio)", "province": "Pontevedra",
                                            "postcode": None, "latitude": None, "longitude": None}
    assert hidden["seller"]["member_since"] == "2026"


def test_private_ad_in_full():
    ad = parsers.parse_ad(load("ad_private.json"))
    assert ad["id"] == "628637042" and ad["seller_type"] == "private" and ad["price"]["amount"] == 1100
    assert ad["store"] is None and ad["price_indicator"] is None and ad["vehicle"] is None
    assert ad["seller"]["seller_type"] == "private" and ad["seller"]["is_email_verified"] is True
    assert ad["seller"]["avatar"].endswith("?rule=thumb")
    assert ad["seller"]["location"]["latitude"] == 28.4745 and ad["seller"]["location"]["longitude"] == -16.2465
    assert attribute(ad, "itemCondition")["value"] == "almost_new"
    assert ad["location"]["region"] == {"id": "62", "name": "Canarias", "slug": "canarias"}
    assert ad["contact_methods"]["has_chat"] is True and ad["contact_methods"]["has_phone"] is False


def test_job_seeker_ad_carries_the_resume():
    ad = parsers.parse_ad(load("ad_job_wanted.json"))
    assert ad["ad_type"] == "wanted" and ad["price"]["amount"] is None
    assert ad["reserve_status"] == "non_reservable" and ad["favorites_count"] == 2
    resume = ad["resume"]
    assert resume["experience"][0] == {"description": "Community Manager (Palace of the Nail)", "from": "2026-07-01",
                                       "to": None, "is_current": True}
    assert len(resume["experience"]) == 5 and len(resume["education"]) == 2
    assert resume["languages"] == [
        {"name": "Inglés", "code": "english", "proficiency": "advanced", "proficiency_label": "Avanzado"},
        {"name": "Catalán", "code": "catalan", "proficiency": "basic", "proficiency_label": "Básico"}]
    assert parsers.parse_ad(load("ad_job_wanted.json"), with_resume=False)["resume"] is None


def test_flat_in_full():
    ad = parsers.parse_ad(load("ad_flat.json"), load("user_shop_agency.json"), load("store_agency.json"))
    assert ad["price"]["amount"] == 240000
    assert ad["location"]["latitude"] == 40.382522 and ad["location"]["longitude"] == -3.7286658
    assert attribute(ad, "squareMeters")["value"] == 75 and attribute(ad, "floor")["value"] == "floor_3"
    assert attribute(ad, "squareMeterPrice")["value"] == 3200
    assert ad["extras"] == [{"name": "furnished", "label": "Amueblado", "value": "yes", "text": "Sí"}]
    assert ad["store"]["name"] == "ACiertocasa (API)" and ad["store"]["phone"] == "915255411"
    assert ad["store"]["platform"] == "fotocasa_pro" and ad["store"]["plan"] is None
    assert ad["store"]["ads_provinces"] == [] and ad["store"]["seller_id"] == "231785050"
    assert ad["seller"]["seller_type"] == "professional"


def test_shippable_ad_lists_the_carriers():
    ad = parsers.parse_ad(load("ad_shippable.json"))
    shipping = ad["shipping"]
    assert shipping["is_shippable"] is True and shipping["package_weight"] == "up_to_5kg"
    assert shipping["carriers"][0] == {
        "id": "seur", "name": "Seur", "service": "door_to_door", "price": 1.99, "original_price": 1.99,
        "currency": "EUR",
        "logo": "https://scm-milanuncios-frontend-pro.milanuncios.com/statics/images/shipping/seur.png"}
    assert [c["id"] for c in shipping["carriers"]] == ["seur", "correos"]
    assert shipping["carriers"][1]["service"] == "shop_to_door" and shipping["carriers"][1]["price"] == 0


def test_price_dropped_ad_and_a_vehicle_with_gaps():
    ad = parsers.parse_ad(load("ad_price_dropped.json"))
    assert ad["price"]["previous_amount"] == 42500 and ad["price"]["drop_percentage"] == 6
    assert ad["vehicle"] == {"brand": "CAMION CARAVANA", "model": "caballos/ caravana", "year": None,
                             "mileage_km": None, "fuel": "diesel", "transmission": None, "doors": None,
                             "engine": None}
    assert ad["is_highlighted"] is True and ad["favorites_count"] == 9


def test_ad_tolerates_missing_pieces():
    ad = parsers.parse_ad({"ad": {"id": 7, "authorId": 9, "authorName": "Ana"}})
    assert ad["id"] == "7" and ad["store"] is None and ad["price_indicator"] is None
    assert ad["seller"] == {"id": "9", "name": "Ana", "link": "https://www.milanuncios.com/anuncios-usuario/ana-9.htm"}
    assert ad["shipping"]["carriers"] == [] and ad["favorites_count"] is None and ad["is_reserved"] is False


# ---- sellers -------------------------------------------------------------------------

def test_profile():
    profile = parsers.parse_profile(load("profile_reviewed.json"))
    assert profile == {
        "id": "48030732", "name": "Celia de la Morena",
        "link": "https://www.milanuncios.com/anuncios-usuario/celia-de-la-morena-48030732.htm",
        "seller_type": "private", "avatar": None, "rating": 5, "reviews_count": 1, "is_email_verified": True,
        "member_since": "2016-05-25T00:04:54Z",
        "location": {"city": "Leganés", "province": "Madrid", "postcode": "28914", "latitude": 40.3245,
                     "longitude": -3.7815},
    }


def test_profile_without_reviews_and_with_many():
    private = parsers.parse_profile(load("profile_private.json"))
    assert private["rating"] is None and private["reviews_count"] == 0 and private["location"]["postcode"] is None
    busy = parsers.parse_profile(load("profile_many_reviews.json"))
    assert busy["name"] == "GAMES PRIME" and busy["rating"] == 4.85 and busy["reviews_count"] == 139
    assert busy["member_since"] == "2021-01-21T17:47:35Z"


def test_profile_with_the_location_switch_off():
    profile = parsers.parse_profile(load("profile_reviewed.json"), with_location=False)
    assert profile["member_since"] == "2016"
    assert profile["location"] == {"city": "Leganés", "province": "Madrid", "postcode": None, "latitude": None,
                                   "longitude": None}


def test_a_dealers_profile_says_private():
    assert parsers.parse_profile(load("profile_dealer.json"))["seller_type"] == "private"


def test_no_profile():
    assert parsers.parse_profile(None) is None and parsers.parse_profile({}) is None


def test_trust_service():
    assert parsers.parse_trust_signals(load("trust_signals.json")) is False
    assert parsers.parse_sales(load("sales.json")) == 0
    unknown = {"errors": [{"code": "SystemProblemsException"}]}            # HTTP 500 for a user it has no record of
    assert parsers.parse_trust_signals(unknown) is None and parsers.parse_sales(unknown) is None


def test_one_review():
    reviews = parsers.parse_reviews(load("reviews_one.json"))
    assert reviews == [{
        "id": "97264344", "rating": 5, "text": "estupenda compradora", "tags": [], "date": "2023-01-10T08:10:01Z",
        "reviewer_role": "seller",
        "reviewer": {"id": None, "name": "ana velez higuera", "link": None,
                     "avatar": "https://images.milanuncios.com/api/v1/ma-user-profile-pro/images/"
                               "aeb9f957-eb5c-4e34-9444-c5374d5766cd?rule=thumb",
                     "rating": 5, "reviews_count": 1, "is_professional": False, "is_verified": False},
        "item": {"title": "CINTA DE CORRER BH COLUMBIA",
                 "photo": "https://images.milanuncios.com/api/v1/ma-ad-media-pro/images/"
                          "ec7bf90b-f998-4d8e-aee8-69d6479d5438?rule=hw545"},
        "reply": None, "is_automatic": False, "source": "member",
    }]


def test_reviewer_ids_only_with_the_switch():
    reviewer = parsers.parse_reviews(load("reviews_one.json"), with_reviewer_id=True)[0]["reviewer"]
    assert reviewer["id"] == "2631194"
    assert reviewer["link"] == "https://www.milanuncios.com/anuncios-usuario/ana-velez-higuera-2631194.htm"


def test_many_reviews():
    reviews = parsers.parse_reviews(load("reviews_many.json.gz"))
    assert len(reviews) == 139
    dates = [r["date"] for r in reviews]
    assert dates == sorted(dates, reverse=True) and dates[0] == "2026-11-05T05:38:11Z"
    assert {r["rating"] for r in reviews} == {1, 2, 3, 4, 5}
    assert sum(1 for r in reviews if r["rating"] == 5) == 128
    assert sum(1 for r in reviews if r["reviewer_role"] == "buyer") == 137
    assert sum(1 for r in reviews if r["text"]) == 87
    assert reviews[0]["text"] is None
    assert reviews[0]["tags"] == [{"id": "well-packaged", "label": "Bien empaquetado"},
                                  {"id": "trustworthy", "label": "Es de fiar"},
                                  {"id": "product-as-description", "label": "Producto como en la descripción"}]
    assert sum(1 for r in reviews if r["item"]["title"]) == 24
    assert all(r["reviewer"]["id"] is None and r["reviewer"]["link"] is None for r in reviews)


def test_no_reviews_and_a_review_not_yet_given():
    assert parsers.parse_reviews(load("reviews_none.json")) == []
    assert parsers.parse_reviews([{"name": "x", "feedback": {"feedbackId": 1, "givenAt": ""}}, {"name": "y"}]) == []


def test_review_reply_as_the_sites_page_reads_it():
    row = {"name": "x", "role": "BUYER", "feedback": {
        "feedbackId": 1, "score": 0.8, "givenAt": "2026-01-02T03:04:05.123Z",
        "reply": {"id": 4, "text": " gracias ", "givenAt": "2026-01-03T00:00:00Z", "authorName": "Tienda"}}}
    review = parsers.parse_reviews([row])[0]
    assert review["rating"] == 4
    assert review["reply"] == {"text": "gracias", "date": "2026-01-03T00:00:00Z", "author_name": "Tienda"}


# ---- stores --------------------------------------------------------------------------

def test_store_from_its_record_alone():
    store = parsers.parse_shop(None, load("store_dealer.json"), with_phone=False)
    assert store["id"] == "504102" and store["name"] == "VIRMOCIÓN" and store["link"] is None
    assert store["address"]["text"] == "36992, Pontevedra (Raxo (San Gregorio))" and store["address"]["street"] is None
    assert store["platform"] == "cnet_pro" and store["seller_id"] == "239040254"


def test_store_phone_switch():
    shop = load("user_shop_dealer.json")["shop"]
    assert parsers.parse_shop(shop)["phone"] == "623286581"
    assert parsers.parse_shop(shop, with_phone=False)["phone"] is None


def test_no_store():
    assert parsers.parse_shop(None) is None and parsers.parse_shop({}, {}) is None


# ---- dictionaries --------------------------------------------------------------------

def test_suggestions():
    rows = parsers.parse_suggestions(load("suggestions_iph.json"))
    assert len(rows) == 10
    assert rows[0] == {
        "keyword": "iphone", "score": 0.6917635, "category": {"id": "1270", "name": "iPhone", "slug": "iphone"},
        "category_path": [{"id": "83", "name": "Telefonía", "slug": "telefonia"},
                          {"id": "111", "name": "Móviles", "slug": "moviles"},
                          {"id": "112", "name": "Teléfonos móviles", "slug": "telefonos-moviles"},
                          {"id": "1270", "name": "iPhone", "slug": "iphone"}]}
    assert parsers.parse_suggestions(load("suggestions_none.json")) == []


def test_locations():
    rows = parsers.parse_locations(load("locations_mad.json"))
    assert len(rows) == 24
    assert rows[0] == {"type": "city", "id": "44", "name": "Madrid", "label": "Madrid (Localidad)", "slug": "madrid",
                       "city_id": "44", "province_id": "28", "region_id": "28"}
    assert rows[1] == {"type": "province", "id": "28", "name": "Madrid", "label": "Madrid (Provincia)",
                       "slug": "madrid", "city_id": None, "province_id": "28", "region_id": "28"}
    assert rows[2]["name"] == "Madoz/Madotz, Navarra" and rows[2]["province_id"] == "31"


def test_no_location_match_is_empty_not_all_of_spain():
    assert load("locations_none.json")["datalist"][0]["text"] == "Toda España"
    assert parsers.parse_locations(load("locations_none.json")) == []


@pytest.mark.parametrize("fixture, kind, expected", [
    ("place_province_28.json", "province", {"type": "province", "id": "28", "name": "Madrid"}),
    ("place_region_55.json", "region", {"type": "region", "id": "55", "name": "Andalucía"}),
    ("place_city_44.json", "city", {"type": "city", "id": "44", "name": "Madrid"}),
])
def test_place_names(fixture, kind, expected):
    assert parsers.parse_place(load(fixture), kind) == expected


def test_category_tree():
    tree = parsers.parse_category_tree(load("category_tree.json.gz"))
    assert len(tree) == 17 and parsers.count_categories(tree) == 1118
    motor = tree[0]
    assert (motor["id"], motor["name"], motor["slug"], motor["parent_id"]) == ("1", "Motor", "motor", None)
    assert motor["link"] == "https://www.milanuncios.com/motor/" and len(motor["subcategories"]) == 20
    index = parsers.category_index(tree)
    assert len(index) == 1118
    assert index["13"] == {
        "id": "13", "name": "Coches", "slug": "coches-de-segunda-mano",
        "link": "https://www.milanuncios.com/coches-de-segunda-mano/", "parent_id": "1", "alias_of": None,
        "path": [{"id": "1", "name": "Motor", "slug": "motor"},
                 {"id": "13", "name": "Coches", "slug": "coches-de-segunda-mano"}]}
    assert [c["id"] for c in index["131"]["path"]] == ["32", "156", "122", "131"]
    alias = index["1890"]
    assert alias["alias_of"] == "50" and alias["slug"] is None and alias["link"] is None
    assert sum(1 for node in index.values() if node["alias_of"]) == 46
    assert "855" not in index            # a brand page is a category of the search, not of the tree


def test_filters_of_every_category():
    form = parsers.parse_filters(load("form_all.json"))
    assert form["form"] == "milanuncios-filters-form-allCategories"
    assert [(f["id"], f["type"], f["params"]) for f in form["filters"]] == [
        ("isShippable", "switch", ["shipping_only"]), ("price", "range", ["price_min", "price_max"]),
        ("isPriceDropped", "switch", ["price_dropped_only"]), ("vendedor", "picker", ["seller_type"]),
        ("demanda", "picker", ["ad_type"])]
    seller = form["filters"][3]
    assert seller["label"] == "Tipo de vendedor"
    assert seller["options"] == [{"value": "private", "label": "Particular"},
                                 {"value": "professional", "label": "Profesional"}]
    assert form["filters"][4]["options"] == [{"value": "offer", "label": "Oferta"},
                                             {"value": "wanted", "label": "Demanda"}]


def test_filters_of_cars_speak_this_apis_values():
    filters = {f["id"]: f for f in parsers.parse_filters(load("form_cars.json"))["filters"]}
    assert len(filters) == 18
    assert filters["carMake"]["params"] == ["brand"] and len(filters["carMake"]["options"]) == 120
    assert filters["carMake"]["options"][2] == {"value": "ALFA ROMEO", "label": "ALFA ROMEO"}
    assert filters["kms"]["params"] == ["mileage_min", "mileage_max"]
    assert [o["value"] for o in filters["cajacambio"]["options"]] == ["manual", "automatic"]
    assert [o["value"] for o in filters["environmentalLabel"]["options"]] == ["zero", "eco", "c", "b"]
    assert [o["value"] for o in filters["seats"]["options"]] == ["2", "3", "4", "5", "6", "7", "8"]
    assert {o["value"] for o in filters["fuels"]["options"]} == set(refs.FUELS)
    assert {o["value"] for o in filters["color"]["options"]} == set(refs.COLORS)
    assert [o["value"] for o in filters["numpuertas"]["options"]] == list(refs.DOORS)
    assert filters["financedPrice"]["params"] == []         # a field of the site's form this API has no param for
    assert not {"palabras", "cat", "location", "orden"} & set(filters)


def test_filters_of_flats():
    filters = {f["id"]: f for f in parsers.parse_filters(load("form_flats.json"))["filters"]}
    assert filters["squareMeters"]["params"] == ["surface_min", "surface_max"]
    assert {o["value"] for o in filters["floor"]["options"]} == set(refs.FLOORS)
    assert {o["value"] for o in filters["reExtras"]["options"]} == set(refs.PROPERTY_EXTRAS)
    assert filters["beach"]["params"] == ["beach_distance_max"] and len(filters["beach"]["options"]) == 10


def test_filters_of_nothing():
    assert parsers.parse_filters({}) == {"form": None, "filters": []}


# ---- what a search link means ----------------------------------------------------------

def test_search_link_with_filters():
    search = load("search_link_cars.json")["search"]
    params, unknown = refs.link_search_params(search["filters"])
    assert params == {"priceFrom": 1000, "priceTo": 9000, "sellerType": "private", "transaction": "supply",
                      "category": "13", "yearFrom": 2015, "fuels": "diesel,electric", "province": "28"}
    assert unknown == [] and refs.link_sort(search["sort"]) == "price_asc"


def test_search_link_with_keywords():
    search = load("search_link_keyword.json")["search"]
    assert refs.link_search_params(search["filters"]) == ({"text": "iphone"}, [])
    assert refs.link_sort(search["sort"]) == "relevance"


def test_search_link_of_a_make_and_model_page():
    search = load("search_link_brand.json")["search"]
    assert refs.link_search_params(search["filters"])[0] == {"category": "13", "brand": "Audi", "model": "A3",
                                                             "transaction": "supply"}
    assert refs.link_sort(search["sort"]) == "mileage_asc"


def test_search_link_the_site_does_not_know():
    assert load("search_link_unknown.json")["search"]["invalidFilters"] == {"category": "zzzz-no-such-path"}


def test_link_filters_this_reader_does_not_know_are_named():
    params, unknown = refs.link_search_params({"keywords": {"value": "x"}, "somethingNew": {"a": 1},
                                               "isShippable": True, "isPriceDropped": False,
                                               "km": {"from": 10, "to": None},
                                               "location": {"geolocation": {"latitude": 40.4, "longitude": -3.7,
                                                                            "distance": 5000},
                                                            "city": {"id": 44}, "region": {"id": 28}}})
    assert params == {"text": "x", "isShippable": "true", "kilometersFrom": 10, "latitude": 40.4, "longitude": -3.7,
                      "distance": 5000, "region": "28", "city": "44"}
    assert unknown == ["somethingNew"]
    assert refs.link_sort({"criteria": "new", "direction": "asc"}) is None and refs.link_sort(None) is None


# ---- the transport's reading of the site ---------------------------------------------

class _Resp:
    def __init__(self, status, text=""):
        self.status_code = status
        self.text = text


@pytest.mark.parametrize("status, error", [
    (404, fetch.MilanunciosNotFound), (400, fetch.MilanunciosBadRequest), (422, fetch.MilanunciosBadRequest),
    (401, fetch.MilanunciosBlocked), (403, fetch.MilanunciosBlocked), (429, fetch.MilanunciosBlocked),
    (500, fetch.MilanunciosUpstreamError), (502, fetch.MilanunciosUpstreamError),
])
def test_statuses(status, error):
    with pytest.raises(error):
        fetch._classify(_Resp(status, "<html>"), "ad 1")
    assert fetch._classify(_Resp(200), "ad 1") is None


def test_only_upstream_failures_are_retried():
    assert issubclass(fetch.MilanunciosBlocked, fetch.MilanunciosUpstreamError)
    assert not issubclass(fetch.MilanunciosNotFound, fetch.MilanunciosUpstreamError)
    assert not issubclass(fetch.MilanunciosBadRequest, fetch.MilanunciosUpstreamError)


def test_query_string_as_the_site_writes_one():
    assert fetch.query_string({"text": "iphone 13", "fuels": ["diesel", "electric"], "isShippable": True,
                               "sort": None, "brand": "", "ids": "1,2", "offset": 0}) == \
        "text=iphone%2013&fuels=diesel,electric&isShippable=true&ids=1,2&offset=0"
    assert fetch.query_string(None) == "" and fetch.query_string({}) == ""


def test_the_last_attempt_rides_the_fallback_exit(monkeypatch):
    monkeypatch.setattr(fetch.config, "MILANUNCIOS_EXIT", "gateway:es")
    monkeypatch.setattr(fetch.config, "MILANUNCIOS_FALLBACK_EXIT", "datacenter:es")
    fetch._local.last_try = False
    assert fetch._exit() == "gateway:es"
    fetch._local.last_try = True
    try:
        assert fetch._exit() == "datacenter:es"
        monkeypatch.setattr(fetch.config, "MILANUNCIOS_FALLBACK_EXIT", None)
        assert fetch._exit() == "gateway:es"
    finally:
        fetch._local.last_try = False


def test_fetchers_send_what_the_site_takes(monkeypatch):
    calls = []

    def fake_get(url, label, params=None, passing=()):
        calls.append((url, params, passing))
        if "search-urls" in url:
            return {"search": {}}
        if url.endswith("/count"):
            return {"totalHits": {"value": 11790, "relation": "eq"}}
        return {"ads": []}

    monkeypatch.setattr(fetch, "_get", fake_get)
    fetch.fetch_search({"text": "iphone", "sort": "cheap"}, 3)
    assert calls[-1] == ("https://searchapi.gw.milanuncios.com/v4/classifieds",
                         {"text": "iphone", "sort": "cheap", "limit": 100, "offset": 200}, ())
    assert fetch.fetch_count({"text": "iphone"}) == 11790
    assert calls[-1][1] == {"text": "iphone", "exactCount": "true"}
    fetch.fetch_ads(["1", "2"])
    assert calls[-1][1] == {"ids": ["1", "2"], "limit": 100}
    fetch.fetch_seller_ads("13384453", 2)
    assert calls[-1][1] == {"userId": "13384453", "limit": 100, "offset": 100}
    fetch.fetch_store_ads("446275", 1)
    assert calls[-1][:2] == ("https://stores.gw.milanuncios.com/v3/stores/446275/ads", {"offset": 0, "limit": 100})
    fetch.fetch_search_link("/coches-de-segunda-mano-en-madrid/?desde=1000&orden=baratos")
    assert calls[-1] == ("https://searchapi.gw.milanuncios.com/v2/search-urls/coches-de-segunda-mano-en-madrid/"
                         "?desde=1000&orden=baratos", None, (422,))


def test_count_fixture_is_what_fetch_count_reads():
    assert load("count_iphone.json") == {"totalHits": {"value": 11790, "relation": "eq"}}
