"""Reference resolvers, link builders and the choice tables for /milanuncios/*.

ONE param per input: `ad` accepts an ad id OR a milanuncios.com ad link;
`seller` a user id OR a profile link; `store` a store id OR a store link;
`category` a category id, a category slug OR a category link; `query`
keywords OR a milanuncios.com search link. Resolvers raise ValueError with
a user-facing message (RefField turns it into a 400).

Identifier shapes (www.milanuncios.com, 2026-12-05):
  * ad        digits (624153949), the number before `.htm` in an ad link
              (/<category slug>/<title slug>-<id>.htm). Ads of today have
              9 digits; a link whose number has fewer than 6 digits is a
              search page of the old form (/iphone/iphone-13.htm).
  * seller    the user id, digits (48030732): the number that ends a
              profile link (/anuncios-usuario/<name>-<id>.htm) and the
              `author_id` of every ad.
  * store     the store id, digits (504102): the number that ends a store
              link (/tiendas-profesionales/<name>-<id>). A store belongs
              to one user; a user has at most one store.
  * category  the category id, digits (13 = Coches). The category tree
              names 1,118 of them with their slugs; the brand pages of the
              motor categories (855 = Volkswagen) are categories too and
              are not in the tree.
  * place     three id spaces that overlap: region (55 = Andalucía),
              province (28 = Madrid) and city (44 = Madrid). The search
              takes ids only: a name or a slug matches nothing.
"""
import re
import unicodedata
from urllib.parse import unquote, urlparse

SITE = "https://www.milanuncios.com"
HOSTS = ("milanuncios.com",)

ID_RE = re.compile(r"^[0-9]{1,12}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_()|-]{1,119}$")
_AD_LINK_RE = re.compile(r"-([0-9]{6,12})\.htm$")
_SELLER_LINK_RE = re.compile(r"^/anuncios-usuario/(?:[^/]*-)?([0-9]{1,12})\.htm$")
_STORE_LINK_RE = re.compile(r"^/tiendas-profesionales/(?:[^/]*-)?([0-9]{1,12})/?$")

MAX_BULK_ADS = 100          # the site lists at most 100 ads per call (a larger limit answers 30 rows)
PAGE_SIZE = 100             # rows per page of every list: the site's maximum
MAX_PAGE = 83               # offset 8,200 is the last the search serves; 8,300 answers the first page again (2026-12-05)
MAX_REVIEWS = 300           # the reviews call's own limit, as the profile page sends it
MAX_QUERY = 500             # a search link with its filters fits; keywords are far shorter
MAX_REF = 300               # an id or a link of an ad, a user, a store or a category

_AD_HELP = ("Must be a Milanuncios ad id (624153949) or an ad link "
            "(https://www.milanuncios.com/.../volkswagen-golf-624153949.htm).")
_SELLER_HELP = ("Must be a Milanuncios user id (48030732) or a profile link "
                "(https://www.milanuncios.com/anuncios-usuario/name-48030732.htm).")
_STORE_HELP = ("Must be a Milanuncios store id (504102) or a store link "
               "(https://www.milanuncios.com/tiendas-profesionales/name-504102).")
_CATEGORY_HELP = ("Must be a category id (13), a category slug (coches-de-segunda-mano) or a milanuncios.com "
                  "category link (https://www.milanuncios.com/coches-de-segunda-mano/).")


# ---- links ---------------------------------------------------------------------------

def _sized(value, limit=MAX_REF):
    """The value stripped; ValueError when it is longer than a reference can be."""
    value = (value or "").strip()
    if len(value) > limit:
        raise ValueError(f"Longer than maximum length {limit}.")
    return value


def _is_link(value):
    lowered = value.lower()
    return lowered.startswith(("http://", "https://", "//", "www.milanuncios.com", "milanuncios.com"))


def _parsed(value):
    """A milanuncios.com link -> its parsed URL; a link to another host raises ValueError."""
    url = value
    if url.startswith("//"):
        url = "https:" + url
    elif not url.lower().startswith("http"):
        url = "https://" + url
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise ValueError("Must be a milanuncios.com link.")
    return parsed


def site_path(value):
    """The path of a milanuncios.com link or of a bare site path ("/a/b.htm");
    None when the value is neither. A link to another host raises ValueError."""
    value = (value or "").strip()
    if value.startswith("/") and not value.startswith("//"):
        return unquote(value.split("?", 1)[0].split("#", 1)[0])
    if not _is_link(value):
        return None
    return unquote(_parsed(value).path or "/")


def site_link(path):
    """A site path ("/iphone/x-1.htm") -> the full link; None stays None."""
    if not isinstance(path, str) or not path.strip():
        return None
    path = path.strip()
    if path.startswith("http"):
        return path
    return SITE + (path if path.startswith("/") else "/" + path)


def photo_link(value):
    """A photo as the site writes it (the search leaves the scheme out) -> an https link."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if value.startswith("//"):
        return "https:" + value
    return value if value.startswith("http") else "https://" + value


def seller_link(user_id, name=None):
    """The profile page of a user. The site reads the id alone; the name is decoration."""
    if not user_id:
        return None
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-") or "usuario"
    return f"{SITE}/anuncios-usuario/{slug}-{user_id}.htm"


def user_urn(user_id):
    """How the review service names a user."""
    return f"sdrn:milanuncios:user:{user_id}"


def urn_user_id(urn):
    """'sdrn:milanuncios:user:2631194' -> '2631194'; anything else -> None."""
    if isinstance(urn, str):
        tail = urn.rsplit(":", 1)[-1]
        if ID_RE.match(tail):
            return tail
    return None


# ---- resolvers -----------------------------------------------------------------------

def resolve_ad(value):
    """Ad id or ad link -> the ad id."""
    value = _sized(value)
    path = site_path(value)
    if path is not None:
        match = _AD_LINK_RE.search(path)
        if match:
            return match.group(1)
        raise ValueError(_AD_HELP)
    if ID_RE.match(value):
        return value
    raise ValueError(_AD_HELP)


def resolve_ads(value):
    """'624153949, <link>, ...' -> the ad ids, in order, repeats dropped."""
    ids = []
    for raw in (value or "").split(","):
        raw = raw.strip()
        if not raw:
            continue
        ad_id = resolve_ad(raw)
        if ad_id not in ids:
            ids.append(ad_id)
    if not ids:
        raise ValueError(_AD_HELP)
    if len(ids) > MAX_BULK_ADS:
        raise ValueError(f"At most {MAX_BULK_ADS} ads per call.")
    return ids


def resolve_seller(value):
    """User id or profile link -> the user id."""
    value = _sized(value)
    path = site_path(value)
    if path is not None:
        match = _SELLER_LINK_RE.match(path)
        if match:
            return match.group(1)
        raise ValueError(_SELLER_HELP)
    if ID_RE.match(value):
        return value
    raise ValueError(_SELLER_HELP)


def resolve_store(value):
    """Store id or store link -> the store id."""
    value = _sized(value)
    path = site_path(value)
    if path is not None:
        match = _STORE_LINK_RE.match(path)
        if match:
            return match.group(1)
        raise ValueError(_STORE_HELP)
    if ID_RE.match(value):
        return value
    raise ValueError(_STORE_HELP)


def resolve_category(value):
    """Category id, slug or link -> {"id": "13"} | {"slug": "coches-de-segunda-mano"}
    | {"path": "/coches-de-segunda-mano-en-madrid/"} (the API turns a slug
    or a path into the id with the site's own lookups)."""
    value = _sized(value)
    path = site_path(value)
    if path is not None:
        if path.endswith(".htm") or path.strip("/") in ("", "anuncios"):
            raise ValueError(_CATEGORY_HELP)
        return {"path": "/" + path.strip("/") + "/"}
    if ID_RE.match(value):
        return {"id": value}
    slug = value.lower().strip("/")
    if SLUG_RE.match(slug):
        return {"slug": slug}
    raise ValueError(_CATEGORY_HELP)


def resolve_query(value):
    """Keywords or a search link -> {"text": "iphone 13"} | {"link": "/anuncios/?s=iphone"}
    (the path and query of a milanuncios.com search page)."""
    value = _sized(value, MAX_QUERY)
    if not _is_link(value):
        return {"text": value}
    parsed = _parsed(value)
    path = unquote(parsed.path or "/")      # as site_path() reads one: the fetcher encodes the path itself
    if _AD_LINK_RE.search(path) or _SELLER_LINK_RE.match(path) or _STORE_LINK_RE.match(path):
        raise ValueError("This is the link of an ad, a profile or a store: give keywords or a search link "
                         "(https://www.milanuncios.com/anuncios/?s=iphone).")
    return {"link": path + ("?" + parsed.query if parsed.query else "")}


# ---- the search's choices (public value -> the site's token) --------------------------

# `newest` is the site's own order (no sort param at all). The rest are the
# tokens its search call takes (2026-12-05: each one reordered the rows).
SORTS = {
    "relevance": "relevance",       # needs keywords
    "newest": None,
    "price_asc": "cheap",
    "price_desc": "expensive",
    "distance": "distance",         # needs latitude + longitude
    "year_desc": "newest",          # vehicles: newest model year first
    "year_asc": "oldest",
    "mileage_asc": "kilometers",    # vehicles
    "surface_desc": "surface",      # property
}
SORT_NAMES = {token: name for name, token in SORTS.items()}
# What a search link's sort (criteria, direction) is in this API.
LINK_SORTS = {
    ("relevance", "desc"): "relevance", ("date", "desc"): "newest", ("price", "asc"): "price_asc",
    ("price", "desc"): "price_desc", ("distance", "asc"): "distance", ("motor_year", "desc"): "year_desc",
    ("motor_year", "asc"): "year_asc", ("motor_km", "asc"): "mileage_asc",
    ("real_estate_surface", "desc"): "surface_desc",
}

SELLER_TYPES = {"private": "private", "professional": "professional"}
AD_TYPES = {"offer": "supply", "wanted": "demand"}
AD_TYPE_NAMES = {token: name for name, token in AD_TYPES.items()}
CONDITIONS = {"new": "BRAND_NEW", "like_new": "ALMOST_NEW", "good": "GOOD_CONDITION", "acceptable": "ACCEPTABLE",
              "poor": "BAD_CONDITION"}
CONDITION_NAMES = {token.lower(): name for name, token in CONDITIONS.items()}
FUELS = {"diesel": "diesel", "gasoline": "gasoline", "electric": "electric", "hybrid": "hybrid",
         "plug_in_hybrid": "plug_in_hybrid", "lpg": "glp", "other": "other"}
FUEL_NAMES = {token: name for name, token in FUELS.items()}
TRANSMISSIONS = {"manual": "manual", "automatic": "automatic"}
SEATS = {"2": "TWO_SEATS", "3": "THREE_SEATS", "4": "FOUR_SEATS", "5": "FIVE_SEATS", "6": "SIX_SEATS",
         "7": "SEVEN_SEATS", "8": "EIGHT_SEATS"}
SEAT_NAMES = {token.lower(): int(name) for name, token in SEATS.items()}
DOORS = ("2", "3", "4", "5")
COLORS = {"yellow": "amarillo", "blue": "azul", "beige": "beige", "white": "blanco", "gold": "dorado",
          "maroon": "granate", "grey": "gris", "lilac": "lila", "brown": "marron", "orange": "naranja",
          "black": "negro", "silver": "plata", "red": "rojo", "green": "verde", "violet": "violeta"}
COLOR_NAMES = {token: name for name, token in COLORS.items()}
ECO_LABELS = {"zero": "0", "eco": "ECO", "c": "C", "b": "B"}
ECO_LABEL_NAMES = {token.lower(): name for name, token in ECO_LABELS.items()}
FLOORS = {name.lower(): name for name in (
    "BASEMENT", "SUB_BASEMENT", "GROUND", "MEZZANINE", *(f"FLOOR_{n}" for n in range(1, 20)),
    "FLOOR_20_29", "FLOOR_30_39", "FLOOR_40_49", "FLOOR_50_79", "FLOOR_80_100")}
PROPERTY_EXTRAS = {name.lower(): name for name in (
    "ELEVATOR", "GARAGE", "TERRACE", "HEATING", "SWIMMING_POOL", "GARDEN", "FURNISHED", "STORAGE_ROOM")}

# Request param -> the search call's param, for the ones that pass through as they are.
SEARCH_PARAMS = {
    "region": "region", "province": "province", "city": "city",
    "price_min": "priceFrom", "price_max": "priceTo",
    "seller_type": "sellerType", "ad_type": "transaction", "condition": "itemCondition",
    "published_within_days": "publicationDateFrom",
    "brand": "brand", "model": "model", "year_min": "yearFrom", "year_max": "yearTo",
    "mileage_min": "kilometersFrom", "mileage_max": "kilometersTo", "power_min": "hpFrom", "power_max": "hpTo",
    "fuel": "fuels", "transmission": "transmission", "doors": "doors", "seats": "seats", "color": "color",
    "eco_label": "environmentalLabel",
    "bedrooms_min": "bedroomsFrom", "bedrooms_max": "bedroomsTo", "bathrooms_min": "bathroomsFrom",
    "bathrooms_max": "bathroomsTo", "surface_min": "surfaceFrom", "surface_max": "surfaceTo",
    "floor": "floor", "extras": "reExtras", "beach_distance_max": "beachDistanceTo",
}
# Switches: sent as `true` when on, left out otherwise.
SEARCH_SWITCHES = {"shipping_only": "isShippable", "price_dropped_only": "isPriceDropped",
                   "has_warranty": "hasWarranty", "certified_only": "isCertified"}


def _joined(value):
    """A list as the site sends one: comma-separated."""
    if isinstance(value, (list, tuple)):
        return ",".join(str(v) for v in value)
    return value


def search_params(data):
    """The validated request -> the search call's filter params (no text,
    category, sort, paging: the API adds those)."""
    params = {}
    for name, upstream in SEARCH_PARAMS.items():
        value = data.get(name)
        if value is None or value == [] or value == "":
            continue
        params[upstream] = _joined(value)
    for name, upstream in SEARCH_SWITCHES.items():
        if data.get(name):
            params[upstream] = "true"
    if data.get("latitude") is not None and data.get("longitude") is not None:
        params["latitude"] = data["latitude"]
        params["longitude"] = data["longitude"]
        if data.get("radius_km"):
            params["distance"] = int(round(data["radius_km"] * 1000))      # the site counts metres
    return params


# ---- a search link's filters -> the search call's params -----------------------------
# The site's page does this itself: it asks its link reader what a link
# means and sends the answer's filters to the search call under these
# names (read from its scripts, 2026-12-05).

_LINK_RANGES = {
    "price": "price", "year": "year", "km": "kilometers", "engineHp": "hp", "cc": "cc", "bathrooms": "bathrooms",
    "bedrooms": "bedrooms", "beachDistance": "beachDistance", "surface": "surface", "axles": "axles",
    "loadCapacity": "loadCapacity", "maxWeight": "maxWeight", "shipLength": "shipLength",
    "financedPrice": "financedPrice", "publicationDate": "publicationDate",
}
_LINK_VALUES = {
    "sellerType": "sellerType", "transaction": "transaction", "isShippable": "isShippable",
    "itemCondition": "itemCondition", "isPriceDropped": "isPriceDropped", "hasWarranty": "hasWarranty",
    "isCertified": "isCertified", "color": "color", "doors": "doors", "fuels": "fuels",
    "transmissionType": "transmission", "environmentalLabel": "environmentalLabel", "seats": "seats",
    "floor": "floor", "garageType": "garageType", "reExtras": "reExtras", "warrantyPeriod": "warrantyPeriod",
    "workingDay": "workingDay", "contractType": "contractType", "workModality": "workModality",
    "experience": "experience", "educationLevel": "educationLevel", "language": "language",
    "brandIds": "brandIds", "modelIds": "modelIds", "textVariant": "textVariant",
}
# Named twice in an answer (the make and model also stand as names), or names of the page, not filters.
_LINK_SKIPPED = ("metacategory", "brand", "model", "variation")


def _flag(value):
    if value is True:
        return "true"
    if value is False:
        return None
    return _joined(value)


def link_search_params(filters):
    """The `filters` of the site's link reader -> (params of the search
    call, the filter names this reader does not know). Text, category and
    place are in the params too."""
    params, unknown = {}, []
    for key, value in (filters or {}).items():
        if value in (None, "", [], {}):
            continue
        if key == "keywords":
            if isinstance(value, dict) and value.get("value"):
                params["text"] = value["value"]
        elif key == "category":
            if isinstance(value, dict) and value.get("id"):
                params["category"] = str(value["id"])
        elif key == "location":
            params.update(_link_location(value))
        elif key in ("carMake", "motorbikeMake"):
            if isinstance(value, dict) and value.get("name") and "brandIds" not in (filters or {}):
                params["brand"] = value["name"]
        elif key in ("carModel", "motorbikeModel"):
            names = [m.get("name") for m in (value if isinstance(value, list) else [value])
                     if isinstance(m, dict) and m.get("name")]
            if names and "modelIds" not in (filters or {}):
                params["model"] = ",".join(names)
        elif key in _LINK_RANGES:
            if isinstance(value, dict):
                stem = _LINK_RANGES[key]
                if value.get("from"):
                    params[stem + "From"] = value["from"]
                if value.get("to"):
                    params[stem + "To"] = value["to"]
        elif key in _LINK_VALUES:
            flagged = _flag(value)
            if flagged is not None:
                params[_LINK_VALUES[key]] = flagged
        elif key not in _LINK_SKIPPED:
            unknown.append(key)
    return params, unknown


def _link_location(location):
    out = {}
    if not isinstance(location, dict):
        return out
    geo = location.get("geolocation")
    if isinstance(geo, dict) and geo.get("latitude") is not None and geo.get("longitude") is not None:
        out["latitude"] = geo["latitude"]
        out["longitude"] = geo["longitude"]
        if geo.get("distance"):
            out["distance"] = geo["distance"]
    region, province, city = location.get("region"), location.get("province"), location.get("city")
    if isinstance(province, dict) and province.get("id"):
        out["province"] = str(province["id"])
    elif isinstance(region, dict) and region.get("id"):
        out["region"] = str(region["id"])
    if isinstance(city, dict) and city.get("id"):
        out["city"] = str(city["id"])
    zone = location.get("zone")
    if isinstance(zone, dict) and zone.get("id"):
        out["zone"] = str(zone["id"])
    return out


def link_sort(sort):
    """The sort of the site's link reader ({criteria, direction}) -> this API's sort name, or None."""
    if not isinstance(sort, dict):
        return None
    return LINK_SORTS.get((sort.get("criteria"), sort.get("direction")))


# ---- categories/filters: the site's form fields -> this API's params ------------------
# The form speaks the site's page links (vendedor=part); the search call and
# this API have their own names. field id -> (the ads/search params it
# stands for, {form value: this API's value} or None when the values pass as they are).

# Fields of every form that are not a category's own filters: the
# keywords, the category and place pickers, and the sort (the form offers
# two of the orders the search takes; ads/search documents them all).
FORM_SKIPPED = ("palabras", "cat", "location", "orden")

FORM_PARAMS = {
    "price": (("price_min", "price_max"), None),
    "isPriceDropped": (("price_dropped_only",), None),
    "isShippable": (("shipping_only",), None),
    "itemCondition": (("condition",), CONDITION_NAMES),
    "vendedor": (("seller_type",), {"part": "private", "prof": "professional"}),
    "demanda": (("ad_type",), {"n": "offer", "s": "wanted"}),
    "dias": (("published_within_days",), None),
    "carMake": (("brand",), "text"),
    "carModel": (("model",), "text"),
    "kms": (("mileage_min", "mileage_max"), None),
    "year": (("year_min", "year_max"), None),
    "potencia": (("power_min", "power_max"), None),
    "cajacambio": (("transmission",), {"manual": "manual", "automatico": "automatic"}),
    "environmentalLabel": (("eco_label",), ECO_LABEL_NAMES),
    "fuels": (("fuel",), FUEL_NAMES),
    "hasWarranty": (("has_warranty",), None),
    "isCertified": (("certified_only",), None),
    "numpuertas": (("doors",), None),
    "seats": (("seats",), {token.lower(): str(n) for token, n in SEAT_NAMES.items()}),
    "color": (("color",), COLOR_NAMES),
    "squareMeters": (("surface_min", "surface_max"), None),
    "rooms": (("bedrooms_min",), None),
    "bathrooms": (("bathrooms_min",), None),
    "floor": (("floor",), "lower"),
    "reExtras": (("extras",), "lower"),
    "beach": (("beach_distance_max",), None),
}
