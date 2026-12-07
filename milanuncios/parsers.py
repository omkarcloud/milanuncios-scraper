"""Raw JSON -> clean dicts for every /milanuncios/* endpoint. Pure
functions, no I/O: every parser takes what fetch.py returned and tolerates
missing pieces (a partial answer gives a partial result).

Fixtures (milanuncios/fixtures, captured 2026-12-05 through fetch.py on the
Spanish gateway exit, saved as the site sent them):
  search_*.json           search pages of 3-6 rows: keywords, cars (with the
                          price indicator), certified cars (a lender's
                          financing offer), flats (extras, coordinates),
                          job seekers (resume), price drops, shippable ads,
                          a search around a point, no result, a page past
                          the end, and the page the site answers past its
                          depth cap (the first page again, packed)
  count_iphone.json       the exact total of a search
  search_link_*.json      what the site's link reader says of a search link
  ads_*.json              rows by id (one id unknown; none known)
  ad_*.json               ads in full: a dealer's car, a private phone, a
                          job seeker, an agency's flat, a shippable item, a
                          price drop
  profile_*.json          public profiles: private, reviewed, a dealer
  trust_signals.json, sales.json, reviews_*.json   the trust service (one
                          review, none, and a seller's 139, packed)
  seller_ads*.json        a user's ads (and an unknown user's: empty)
  store_*.json, user_shop_*.json, store_ads*.json  stores
  suggestions_*, locations_*, place_*, category_tree, form_*   dictionaries

What the site's values look like: prices are whole euros (0 = no price);
a label holds a non-breaking space; an attribute's raw value is mixed-case
("MANUAL" / "manual") and now and then dirty ("negronull"); dates are ISO
in UTC; a search row's photos stand in a side list joined by ad id and
have no scheme; a distance is in metres.
"""
import re

from milanuncios import refs
from scraper_utils.dates import iso_datetime
from scraper_utils.text import clean, multiline
from scraper_utils.values import amount as money, as_dict, as_list, bool_or_none, g, number, to_int

CURRENCY = "EUR"            # the site lists in euros only
STARS = 5                   # the site shows a 0-1 score as stars out of 5 (its own config: NUM_OF_STARS)

# The price indicator of a car ad (the site's own five labels, 1 = worst).
PRICE_RATINGS = {1: "very_high_price", 2: "high_price", 3: "fair_price", 4: "good_price", 5: "super_price"}

_NO_VALUE = (None, "none", "none_selected")
_NUMBER_RE = re.compile(r"^-?[0-9]+(\.[0-9]+)?$")
_PERCENT_RE = re.compile(r"([0-9]+(?:[.,][0-9]+)?)\s*%")


# ---- small values --------------------------------------------------------------------

def _id(value):
    """An id as text ("13"); None for None and ''."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text or None


def _token(value):
    """A site token in lower case ("CNET_PRO" -> "cnet_pro"); None for None and ''."""
    text = clean(value) if isinstance(value, str) else None
    return text.lower() if text else None


def _amount(price):
    """{label, value} -> the amount (whole euros as an int, else to the cent); None when there is none."""
    value = g(price, "value", default=None)
    return money(value) if not isinstance(value, bool) else None


def _rate(price):
    """{label, value} of an interest rate -> the percentage, as the site computes it."""
    value = g(price, "value", default=None)
    return number(value) if not isinstance(value, bool) else None


def _stars(score):
    """A 0-1 score -> stars out of 5, one decimal kept; None when unrated."""
    value = number(score) if not isinstance(score, bool) else None
    if value is None:
        return None
    return number(round(value * STARS, 2))


def _attribute_value(raw):
    """An attribute's raw value: a number as a number, a token in lower
    case ("MANUAL" and "manual" are one value; "negronull" is "negro")."""
    if isinstance(raw, bool) or raw is None:
        return raw
    if isinstance(raw, (int, float)):
        return raw
    text = clean(raw)
    if not text:
        return None
    if _NUMBER_RE.match(text):
        return number(text)
    lowered = text.lower()
    if lowered.endswith("null") and len(lowered) > 4:
        lowered = lowered[:-4]
    return lowered


def parse_attributes(rows):
    """[{field: {formatted, raw}, value: {formatted, raw}}] -> [{name, label, value, text}]."""
    out = []
    for row in as_list(rows):
        name = clean(g(row, "field", "raw", default=None))
        value = _attribute_value(g(row, "value", "raw", default=None))
        if not name or value in _NO_VALUE:
            continue                        # "none" / "none_selected": the seller left the field empty
        out.append({
            "name": name,
            "label": clean(g(row, "field", "formatted", default=None)),
            "value": value,
            "text": clean(g(row, "value", "formatted", default=None)),
        })
    return out


# ---- an ad's blocks ------------------------------------------------------------------

def parse_price(ad, financing=None):
    """The price block of an ad: the amount in whole euros (None when the
    ad names no price: the site stores 0), the price before a drop, the
    drop in percent, and a dealer's financed price."""
    cash = g(ad, "price", "cash", default=None)
    amount = _amount(cash)
    previous = _amount(g(ad, "previousPrice", "cash", default=None))
    drop = None
    match = _PERCENT_RE.search(g(ad, "priceDropPercentage", "label", default="") or "")
    if match:
        drop = number(match.group(1).replace(",", "."))
    return {
        "amount": amount or None,
        "currency": CURRENCY,
        "includes_taxes": bool_or_none(g(cash, "includeTaxes", default=None)),
        "previous_amount": previous or None,
        "drop_percentage": drop,
        "financed_amount": _amount(g(ad, "price", "financed", default=None)) or None,
    }


def parse_location(location):
    """An ad's place: city, province and region, each with the id the
    search takes and its slug, and the coordinates when the ad carries
    them (property ads do)."""
    location = as_dict(location)
    out = {}
    for level in ("city", "province", "region"):
        place = as_dict(location.get(level))
        out[level] = {"id": _id(place.get("id")), "name": clean(place.get("name")),
                      "slug": clean(place.get("slug"))} if place else None
    geo = as_dict(location.get("geolocation"))
    out["latitude"] = number(geo.get("latitude"))
    out["longitude"] = number(geo.get("longitude"))
    return out


def parse_shipping(shipping):
    """{shippable, type, packageWeight, externalCheckoutUrl} -> the shipping block, or None."""
    if not isinstance(shipping, dict):
        return None
    return {
        "is_shippable": bool(shipping.get("shippable")),
        "type": _token(shipping.get("type")),
        "package_weight": _package_weight(shipping.get("packageWeight")),
        "checkout_link": clean(shipping.get("externalCheckoutUrl")),
    }


def _package_weight(value):
    """'UP_TO_5KG' -> 'up_to_5kg'; 'NONE' (nothing chosen) -> None."""
    token = _token(value)
    return None if token in (None, "none") else token


def parse_contact_methods(methods):
    methods = as_dict(methods)
    return {
        "has_chat": bool(methods.get("chat")),
        "has_form": bool(methods.get("form")),
        "has_phone": bool(methods.get("phone")),
        "has_whatsapp": bool(methods.get("whatsapp")),
    }


def parse_resume(resume):
    """A job seeker's resume: work history, studies and languages. None when the ad has none."""
    if not isinstance(resume, dict):
        return None

    def spans(rows):
        return [{
            "description": clean(row.get("description")),
            "from": clean(row.get("from")),
            "to": clean(row.get("to")),
            "is_current": bool(row.get("current")),
        } for row in as_list(rows) if isinstance(row, dict)]

    return {
        "experience": spans(resume.get("background")),
        "education": spans(resume.get("education")),
        "languages": [{
            "name": clean(row.get("formattedName")) or clean(row.get("name")),
            "code": _token(row.get("name")),
            "proficiency": _token(row.get("proficiency")),
            "proficiency_label": clean(row.get("formattedProficiency")),
        } for row in as_list(resume.get("languages")) if isinstance(row, dict)],
    }


def parse_financing(row):
    """A dealer's financing offer for a car (a search page's side list). None without one."""
    if not isinstance(row, dict):
        return None
    return {
        "lender": clean(g(row, "lender", "id", default=None)),
        "lender_logo": clean(g(row, "lender", "logo", default=None)),
        "monthly_payment": _amount(row.get("instalment")),
        "first_payment": _amount(row.get("firstInstalment")),
        "months": to_int(row.get("terms")),
        "down_payment": _amount(row.get("entry")),
        "financed_price": _amount(row.get("computedPrice")),
        "capital": _amount(row.get("capital")),
        "loan_amount": _amount(row.get("totalLoanAmount")),
        "total_due": _amount(row.get("totalAmountDue")),
        "opening_fee": _amount(row.get("openingExpenses")),
        "life_insurance": _amount(row.get("lifeInsuranceAmount")),
        "nominal_rate": _rate(row.get("tin")),
        "annual_rate": _rate(row.get("tae")),
        "has_online_financing": bool(row.get("hasOnlineFinancing")),
        "currency": CURRENCY,
        "legal_conditions": multiline(_plain(row.get("legalConditions"))),
    }


_TAG_RE = re.compile(r"<[^>]+>")
_BREAK_RE = re.compile(r"</p>|<br\s*/?>", re.I)


def _plain(html):
    """A small HTML text (the lender's legal note) -> plain text with its paragraphs kept."""
    if not isinstance(html, str):
        return None
    return _TAG_RE.sub("", _BREAK_RE.sub("\n", html))


def _photos(urls):
    out = []
    for url in as_list(urls):
        link = refs.photo_link(url)
        if link and link not in out:
            out.append(link)
    return out


def _seller_stub(ad):
    user_id = _id(ad.get("authorId"))
    name = clean(ad.get("authorName"))
    return {"id": user_id, "name": name, "link": refs.seller_link(user_id, name)}


def _ad_core(ad, photos, reserve_status, financing=None, price_rank=None, with_resume=True):
    """The fields a search row and a full ad share, in the answer's order."""
    rank = to_int(price_rank)
    return {
        "id": _id(ad.get("id")),
        "title": clean(ad.get("title")),
        "link": refs.site_link(ad.get("url")),
        "ad_type": refs.AD_TYPE_NAMES.get(ad.get("transaction"), _token(ad.get("transaction"))),
        "seller_type": _token(ad.get("type")),
        "description": multiline(ad.get("description")),
        "price": parse_price(ad),
        "price_rating": PRICE_RATINGS.get(rank),
        "financing": parse_financing(financing),
        "categories": [{"id": _id(c.get("id")), "name": clean(c.get("name")), "slug": clean(c.get("slug"))}
                       for c in as_list(ad.get("categories")) if isinstance(c, dict)],
        "attributes": parse_attributes(ad.get("attributes")),
        "extras": parse_attributes(ad.get("extras")),
        "photos_count": len(photos),
        "photos": photos,
        "location": parse_location(ad.get("location")),
        "distance_meters": number(ad.get("distance")) if not isinstance(ad.get("distance"), bool) else None,
        "seller": _seller_stub(ad),
        "contact_methods": parse_contact_methods(ad.get("contactMethods")),
        "shipping": parse_shipping(ad.get("shipping")),
        "reserve_status": _token(reserve_status),
        "resume": parse_resume(ad.get("resume")) if with_resume else None,
        "origin": {"name": _token(g(ad, "origin", "name", default=None)),
                   "provider": _token(g(ad, "origin", "provider", default=None))},
        "is_highlighted": bool(ad.get("isHighlighted")),
        "is_new": bool(ad.get("isNew")),
        "published_at": iso_datetime(ad.get("publicationDate")),
        "updated_at": iso_datetime(ad.get("updateDate")),
        "renewed_at": iso_datetime(ad.get("sortDate")),
    }


# ---- lists of ads --------------------------------------------------------------------

def _by_ad(rows, key="adId"):
    return {_id(row.get(key)): row for row in as_list(rows) if isinstance(row, dict) and row.get(key) is not None}


# What a search page alone says of a row: the distance from the point searched
# around, and the side lists of a lender's offer and of the price rank.
SEARCH_ONLY = ("price_rating", "financing", "distance_meters")


def parse_ads(payload, with_resume=True, with_status=True, from_search=True):
    """The rows of a search / by-id / user / store answer, with what the
    side lists say of each (photos, reserve status, financing, price rank).
    A store's answer has no status list and a by-id answer has a broken one
    (one row for the whole id list): there `reserve_status` stays out of
    the rows (`with_status` off, or no status list at all). The by-id, user
    and store answers have no financing or price-rank list and no distance:
    with `from_search` off those three keys stay out too."""
    payload = as_dict(payload)
    photos = _by_ad(payload.get("photos"))
    with_status = with_status and isinstance(payload.get("status"), list)
    status = _by_ad(payload.get("status")) if with_status else {}
    financing = _by_ad(payload.get("financing"))
    ranks = _by_ad(payload.get("priceIndicator"))
    rows = []
    for ad in as_list(payload.get("ads")):
        if not isinstance(ad, dict) or ad.get("id") is None:
            continue
        ad_id = _id(ad.get("id"))
        rows.append(_ad_core(
            ad,
            _photos(g(photos.get(ad_id), "imageUrls", default=None)),
            g(status.get(ad_id), "reserveStatus", default=None),
            financing.get(ad_id),
            g(ranks.get(ad_id), "rank", default=None),
            with_resume=with_resume,
        ))
        if not with_status:
            rows[-1].pop("reserve_status")
        if not from_search:
            for key in SEARCH_ONLY:
                rows[-1].pop(key)
    return rows


def answered_page(payload):
    """The page number the site says it answered (its own count, from 1)."""
    return to_int(g(payload, "pagination", "page", default=None))


def parse_total(payload):
    """(total, exact): the answer's hit count and whether it is exact
    (a search stops counting at 10,000 and says "or more")."""
    hits = as_dict(g(payload, "pagination", "totalHits", default=None))
    total = to_int(hits.get("value"))
    return total, hits.get("relation") == "eq"


def parse_listing(payload, page, total=None, with_resume=True, from_search=True):
    """A page of ads with its pagination block. `total` is the exact count
    when the caller has it (the page's own stops at 10,000). The site
    answers its FIRST page for an offset past its depth cap: a page that
    is not the one asked for is an empty page."""
    rows = parse_ads(payload, with_resume=with_resume, from_search=from_search)
    answered = answered_page(payload)
    if answered is not None and answered != page:
        rows = []
    own_total, exact = parse_total(payload)
    if total is None:
        total = own_total
    reachable = min(-(-total // refs.PAGE_SIZE), refs.MAX_PAGE) if total else 0
    return {
        "ads": rows,
        "pagination": {"page": page, "items_per_page": refs.PAGE_SIZE, "total_pages": reachable,
                       "total_count": total or 0},
    }


def parse_bulk(payload, wanted, with_resume=True):
    """Rows by id, in the order asked, and the ids the site does not have."""
    by_id = {row["id"]: row for row in parse_ads(payload, with_resume=with_resume, with_status=False,
                                                    from_search=False)}
    return {
        "ads": [by_id[ad_id] for ad_id in wanted if ad_id in by_id],
        "not_found": [ad_id for ad_id in wanted if ad_id not in by_id],
    }


# ---- one ad in full ------------------------------------------------------------------

def parse_price_indicator(indicator):
    """A car's price analysis: the site's label, the market average and how far the ad is from it."""
    if not isinstance(indicator, dict):
        return None
    rank = to_int(indicator.get("rank"))
    return {
        "rating": PRICE_RATINGS.get(rank),
        "rank": rank,
        "average_amount": _amount(indicator.get("average")),
        "difference_amount": _amount(g(indicator, "detail", "difference", default=None)),
        "range_from": _amount(g(indicator, "detail", "range", "from", default=None)),
        "range_to": _amount(g(indicator, "detail", "range", "to", default=None)),
        "currency": CURRENCY,
    }


def parse_vehicle(schema):
    """The make and model a vehicle ad's structured data names (the
    attributes list carries neither). None for anything but a vehicle."""
    schema = as_dict(g(schema, "schema", default=None))
    if schema.get("@type") != "Vehicle":
        return None
    return {
        "brand": clean(schema.get("brand")),
        "model": clean(schema.get("model")),
        "year": to_int(schema.get("modelDate")),
        "mileage_km": to_int(schema.get("mileageFromOdometer")),
        "fuel": _token(schema.get("fuelType")),
        "transmission": _token(schema.get("vehicleTransmission")),
        "doors": to_int(schema.get("numberOfDoors")),
        "engine": clean(schema.get("vehicleEngine")),
    }


def parse_carriers(rows):
    return [{
        "id": _token(row.get("id")),
        "name": clean(row.get("name")),
        "service": _token(row.get("service")),
        "price": money(row.get("price")),
        "original_price": money(row.get("originalPrice")),
        "currency": CURRENCY,
        "logo": clean(row.get("logoImageUrl")),
    } for row in as_list(rows) if isinstance(row, dict)]


def parse_shop(shop, record=None, with_phone=True):
    """A store: the shop block an ad or a user carries (name, address,
    and, in the user's own record, the phone numbers) merged with the
    store's record (owner, platform, creation date). None without either."""
    shop = as_dict(shop)
    record = as_dict(record)
    if not shop and not record:
        return None
    link = refs.site_link(shop.get("url"))
    store_id = _id(shop.get("storeId")) or _id(record.get("id"))
    return {
        "id": store_id,
        "name": clean(shop.get("name")) or clean(record.get("name")),
        "link": link,
        "description": multiline(shop.get("description")),
        "logo": clean(shop.get("logoUrl")),
        "phone": clean(shop.get("phone1")) if with_phone else None,
        "phone_2": clean(shop.get("phone2")) if with_phone else None,
        "address": {
            "street": clean(shop.get("address")),
            "city": clean(shop.get("locality")),
            "province": clean(shop.get("province")),
            "postcode": clean(shop.get("zipcode")),
            "text": clean(g(record, "location", "description", default=None)),
        },
        "ads_provinces": [p for p in (clean(v) for v in as_list(record.get("adsLocation"))) if p],
        "platform": _token(record.get("type")),
        "plan": _token(shop.get("packType")),
        "has_profile_page": bool_or_none(shop.get("hasShopProfile")),
        "seller_id": _id(record.get("userId")),
        "created_at": iso_datetime(record.get("createdAt")),
    }


def parse_ad(payload, shop_record=None, store_record=None, with_phone=True, with_seller_location=True,
             with_resume=True):
    """One ad in full: the row's fields, then the seller's profile, the
    store (the ad's own shop block, with the phone numbers of the user's
    shop when `shop_record` is given and the owner, platform and creation
    date of the store's record when `store_record` is), the price analysis,
    the carriers and the counters the page shows."""
    payload = as_dict(payload)
    ad = as_dict(payload.get("ad"))
    photos = _photos(payload.get("photos"))
    reserve = as_dict(payload.get("reserve"))
    row = _ad_core(ad, photos, reserve.get("status"), with_resume=with_resume)
    indicator = parse_price_indicator(payload.get("priceIndicator"))
    row["price_rating"] = indicator["rating"] if indicator else None
    row.pop("financing")
    row.pop("distance_meters")
    shipping = row.pop("shipping") or {"is_shippable": False, "type": None, "package_weight": None,
                                       "checkout_link": None}
    shipping["package_weight"] = shipping["package_weight"] or _package_weight(payload.get("packageWeight"))
    shipping["carriers"] = parse_carriers(payload.get("carriers"))
    seller = parse_profile(payload.get("author"), with_location=with_seller_location) or row["seller"]
    shop = {**as_dict(payload.get("shop")), **as_dict(g(shop_record, "shop", default=None))}
    store = parse_shop(shop, store_record if shop else None, with_phone=with_phone)
    if store and seller.get("seller_type"):
        seller = {**seller, "seller_type": "professional"}     # a dealer's profile often says "private"
    stats = as_dict(payload.get("stats"))
    out = {}
    for key, value in row.items():
        if key == "seller":
            out["seller"] = seller
            out["store"] = store
        elif key == "contact_methods":
            out[key] = value
            out["shipping"] = shipping
        elif key == "reserve_status":
            out["is_reserved"] = bool(reserve.get("isReserved"))
            out[key] = value
        elif key == "price_rating":
            out[key] = value
            out["price_indicator"] = indicator
            out["vehicle"] = parse_vehicle(payload.get("schema"))
        elif key == "origin":
            out["favorites_count"] = to_int(stats.get("favorites"))
            out["shares_count"] = to_int(stats.get("shares"))
            out[key] = value
        else:
            out[key] = value
    return out


# ---- sellers -------------------------------------------------------------------------

def parse_profile(profile, with_location=True):
    """A user's public profile. With `with_location` off the coordinates
    and the postcode stay out and the join date is the year alone."""
    if not isinstance(profile, dict) or profile.get("id") is None:
        return None
    user_id = _id(profile.get("id"))
    name = clean(profile.get("name"))
    location = as_dict(profile.get("location"))
    rating = as_dict(profile.get("rating"))
    feedback = as_dict(g(rating, "reputation", "feedback", default=None))
    joined = iso_datetime(profile.get("memberSince"))
    return {
        "id": user_id,
        "name": name,
        "link": refs.seller_link(user_id, name),
        "seller_type": _token(profile.get("sellerType")),
        "avatar": clean(g(profile, "image", "thumbnail", default=None)),
        "rating": _stars(feedback.get("overallScore")),
        "reviews_count": to_int(feedback.get("receivedCount")) or 0,
        "is_email_verified": bool_or_none(profile.get("isEmailVerified")),
        "member_since": joined if with_location else (joined[:4] if joined else None),
        "location": {
            "city": clean(location.get("city")),
            "province": clean(location.get("province")),
            "postcode": clean(location.get("zipCode")) if with_location else None,
            "latitude": number(location.get("lat")) if with_location else None,
            "longitude": number(location.get("long")) if with_location else None,
        },
    }


def parse_trust_signals(payload):
    return bool_or_none(g(payload, "trustedUserBadge", default=None))


def parse_sales(payload):
    return to_int(g(payload, "soldOnSite", default=None))


def _reply(reply):
    """The reviewed user's answer to a review ({text, givenAt, authorName},
    as the site's page reads it): {text, date, author_name}; None without one."""
    if not isinstance(reply, dict):
        return None
    text = multiline(reply.get("text"))
    if not text:
        return None
    return {"text": text, "date": iso_datetime(reply.get("givenAt")), "author_name": clean(reply.get("authorName"))}


def parse_reviews(rows, with_reviewer_id=False):
    """The reviews a user received, newest first as the site sends them.
    Each row names its writer (the writer's id and profile link only with
    `with_reviewer_id`), the writer's side of the sale, the stars, the
    text, the praise the writer ticked and the item sold. A review not yet
    given (no date) is left out, as on the site's page."""
    out = []
    for row in as_list(rows):
        feedback = g(row, "feedback", default=None)
        if not isinstance(feedback, dict) or not feedback.get("givenAt"):
            continue
        reviewer_id = refs.urn_user_id(feedback.get("ownerId")) if with_reviewer_id else None
        name = clean(row.get("name"))
        out.append({
            "id": _id(feedback.get("feedbackId")),
            "rating": _stars(feedback.get("score")),
            "text": multiline(feedback.get("textReview")),
            "tags": [{"id": clean(o.get("id")), "label": clean(o.get("title"))}
                     for o in as_list(feedback.get("options")) if isinstance(o, dict) and o.get("selected")],
            "date": iso_datetime(feedback.get("givenAt")),
            "reviewer_role": _token(row.get("role")),
            "reviewer": {
                "id": reviewer_id,
                "name": name,
                "link": refs.seller_link(reviewer_id, name),
                "avatar": clean(row.get("avatarUrl")),
                "rating": _stars(row.get("overallScore")),
                "reviews_count": to_int(row.get("numberOfReceivedFeedbacks")),
                "is_professional": bool_or_none(row.get("isProfessional")),
                "is_verified": bool_or_none(row.get("verified")),
            },
            "item": {
                "title": clean(g(feedback, "item", "title", default=None)),
                "photo": clean(g(feedback, "item", "pictureUrl", default=None)),
            },
            "reply": _reply(feedback.get("reply")),
            "is_automatic": bool(feedback.get("isAutomaticReview")),
            "source": _token(feedback.get("source")),
        })
    return out


# ---- dictionaries --------------------------------------------------------------------

def parse_suggestions(payload):
    """Keyword suggestions, each with the category path the site files it under."""
    out = []
    for row in as_list(g(payload, "suggestedCategories", default=None)):
        keyword = clean(g(row, "keyword", default=None))
        if not keyword:
            continue
        category = as_dict(g(row, "filters", "category", default=None))
        out.append({
            "keyword": keyword,
            "score": number(row.get("score")),
            "category": {"id": _id(category.get("id")), "name": clean(category.get("name")),
                         "slug": clean(category.get("slug"))} if category else None,
            "category_path": [{"id": _id(c.get("id")), "name": clean(c.get("name")), "slug": clean(c.get("slug"))}
                              for c in as_list(row.get("categories")) if isinstance(c, dict)],
        })
    return out


_PLACE_TYPES = {"locality": "city", "province": "province", "region": "region"}
_PLACE_SUFFIX_RE = re.compile(r"\s*\((?:Localidad|Provincia|Comunidad Aut[oó]noma|Regi[oó]n)\)\s*$", re.I)


def place_name(text):
    """'Madrid (Provincia)' -> 'Madrid': the name without the kind the site appends."""
    text = clean(text)
    return _PLACE_SUFFIX_RE.sub("", text) if text else None


def parse_locations(payload):
    """Places by name: each with its kind and the id ads/search takes for
    that kind, plus the ids of the province and region it lies in."""
    out = []
    for row in as_list(g(payload, "datalist", default=None)):
        extra = as_dict(g(row, "extraData", default=None))
        kind = _PLACE_TYPES.get(extra.get("locationType"))
        place_id = _id(row.get("value"))
        if not kind or not place_id:
            continue                        # the "all of Spain" row of an empty match
        out.append({
            "type": kind,
            "id": place_id,
            "name": place_name(row.get("text")),
            "label": clean(row.get("text")),
            "slug": clean(extra.get("slug")),
            "city_id": _id(extra.get("cityId")),
            "province_id": _id(extra.get("provinceId")),
            "region_id": _id(extra.get("regionId")),
        })
    return out


def parse_place(payload, kind):
    """{"value": "28", "text": "Madrid (Provincia)"} -> {type, id, name}."""
    return {"type": kind, "id": _id(g(payload, "value", default=None)),
            "name": place_name(g(payload, "text", default=None))}


def parse_category_tree(nodes, parent_id=None):
    """The category tree: [{id, name, slug, link, parent_id, alias_of, subcategories}]."""
    out = []
    for node in as_list(nodes):
        if not isinstance(node, dict) or node.get("id") is None:
            continue
        slug = clean(node.get("slug"))
        category_id = _id(node.get("id"))
        out.append({
            "id": category_id,
            "name": clean(node.get("name")),
            "slug": slug,
            "link": f"{refs.SITE}/{slug}/" if slug else None,
            "parent_id": _id(node.get("childOf")) or parent_id,
            "alias_of": _id(node.get("aliasOf")),
            "subcategories": parse_category_tree(node.get("children"), category_id),
        })
    return out


def count_categories(tree):
    return sum(1 + count_categories(node["subcategories"]) for node in tree)


def category_index(tree, path=()):
    """{id: {id, name, slug, link, parent_id, alias_of, path}} over a parsed
    tree; `path` is the list of {id, name, slug} from the root down."""
    index = {}
    for node in tree:
        own = {k: node[k] for k in ("id", "name", "slug")}
        here = (*path, own)
        index[node["id"]] = {**{k: node[k] for k in ("id", "name", "slug", "link", "parent_id", "alias_of")},
                             "path": list(here)}
        index.update(category_index(node["subcategories"], here))
    return index


def _form_fields(field):
    yield field
    for child in as_list(field.get("fields")):
        if isinstance(child, dict):
            yield from _form_fields(child)


def _option_value(value, mapping):
    if mapping is None or mapping == "text":
        return value
    if mapping == "lower":
        return value.lower()
    return mapping.get(value, mapping.get(value.lower()))


def parse_filters(payload):
    """The filter form of a category -> the filters ads/search takes there:
    [{id, label, type, params, options}]. `id` is the site's own name of
    the field, `params` are the ads/search
    params the filter stands for (two for a range) and each option's
    `value` is what that param takes. A field of the site's form this API
    has no param for is listed with empty `params`."""
    form = as_dict(g(payload, "form", default=None))
    out = []
    for field in _form_fields(form):
        field_id = clean(field.get("id"))
        kind = clean(field.get("type"))
        if not field_id or kind in ("group", "fieldset") or field_id in refs.FORM_SKIPPED:
            continue
        params, mapping = refs.FORM_PARAMS.get(field_id, ((), None))
        options = []
        for option in as_list(field.get("datalist")):
            if not isinstance(option, dict):
                continue
            raw = option.get("value")
            raw = "" if raw is None else str(raw)
            label = clean(option.get("text"))
            if mapping == "text":
                value = label if raw else None
            else:
                value = _option_value(raw, mapping)
            if value in (None, "") or not raw:
                continue                    # the "all" row of a picker
            options.append({"value": value, "label": label})
        out.append({
            "id": field_id,
            "label": clean(field.get("label")) or clean(field.get("hint")),
            "type": kind,
            "params": list(params),
            "options": options,
        })
    return {"form": clean(form.get("id")), "filters": out}
