"""Marshmallow request schemas for every /milanuncios/* route.

ONE param per input (never a sibling `url` / `id` pair):

    query      search keywords OR a milanuncios.com search link (its filters
               and sort are read from the link; the request's own params win)
    ad         an ad id (624153949) OR an ad link
    ads        up to 100 of those, comma-separated
    seller     a user id (48030732) OR a profile link
    store      a store id (504102) OR a store link
    category   a category id (13), a category slug (coches-de-segunda-mano)
               OR a category link

Places are ids (`region`, `province`, `city`): locations/search turns a
name into them. Every list serves 100 rows a page, the site's maximum.
"""
from marshmallow import ValidationError, fields, pre_load, validate, validates_schema

from schema_fields import BaseSchema as _SharedBaseSchema
from schema_fields import (ChoiceField, CommaListField, Flag, PageField, PositiveInt, QueryField,
                           RefField, StrippedString)
from milanuncios import refs
from scraper_utils.schema import max_length as _max_length

MAX_SUGGEST_QUERY = 100
MAX_NAME = 60
MAX_RADIUS_KM = 1000        # mainland Spain is about 1,000 km across
MAX_DAYS = 365


class AdRefField(RefField):
    resolver = staticmethod(refs.resolve_ad)


class AdsRefField(RefField):
    """'624153949, <link>, ...' -> the ad ids, in order, repeats dropped."""
    resolver = staticmethod(refs.resolve_ads)


class SellerRefField(RefField):
    resolver = staticmethod(refs.resolve_seller)


class StoreRefField(RefField):
    resolver = staticmethod(refs.resolve_store)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class SearchQueryField(RefField):
    """Keywords -> {"text": ...}; a milanuncios.com search link -> {"link": path and query}."""
    resolver = staticmethod(refs.resolve_query)


class PlaceIdField(StrippedString):
    """A region / province / city id, as locations/search returns it -> the id as text."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("load_default", None)
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        if not refs.ID_RE.match(value) or not int(value):
            raise ValidationError("Must be a place id (a number) from locations/search.")
        return str(int(value))


class Coordinate(fields.Float):
    """A latitude or longitude in degrees."""

    def __init__(self, limit, **kwargs):
        kwargs.setdefault("load_default", None)
        kwargs.setdefault("validate", validate.Range(min=-limit, max=limit))
        super().__init__(**kwargs)


def _page_field():
    return PageField(max_page=refs.MAX_PAGE,
                     metadata={"description": f"page number, from 1; {refs.PAGE_SIZE} ads a page"})


def _choices(table):
    return ", ".join(table)


# ---- ads -----------------------------------------------------------------------------

class BaseSchema(_SharedBaseSchema):
    """The base of every /milanuncios/* schema."""

    @pre_load
    def empty_is_absent(self, data, **kwargs):
        """An optional param sent empty (`page=`, `sort=`: a form or an
        automation that sends every field) is the absent param. Left in, it
        lost its default, a number or a flag was refused as not valid, and a
        text with a length check was a 500 (the check got None). A required
        param sent empty is still refused."""
        required = {field.data_key or name for name, field in self.fields.items() if field.required}
        return {key: value for key, value in data.items()
                if key in required or not (isinstance(value, str) and not value.strip())}


class AdsSearchSchema(BaseSchema):
    query = SearchQueryField(required=False, load_default=None, metadata={
        "description": "search keywords (iphone 13), or a milanuncios.com search link whose filters and sort "
                       "are applied; without it every ad the filters select"})
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "category id (13), slug (coches-de-segunda-mano) or category link, from categories/list"})
    region = PlaceIdField(metadata={"description": "region id from locations/search (55 = Andalucía)"})
    province = PlaceIdField(metadata={"description": "province id from locations/search (28 = Madrid)"})
    city = PlaceIdField(metadata={"description": "city id from locations/search (44 = Madrid)"})
    latitude = Coordinate(90, metadata={"description": "latitude of a point to search around (with longitude)"})
    longitude = Coordinate(180, metadata={"description": "longitude of a point to search around (with latitude)"})
    radius_km = fields.Float(load_default=None, validate=validate.Range(min=0.1, max=MAX_RADIUS_KM), metadata={
        "description": "only ads within this many kilometres of latitude, longitude"})
    price_min = PositiveInt(metadata={"description": "lowest price, in euros"})
    price_max = PositiveInt(metadata={"description": "highest price, in euros"})
    seller_type = ChoiceField(refs.SELLER_TYPES, metadata={"description": "private or professional"})
    ad_type = ChoiceField(refs.AD_TYPES, metadata={
        "description": "offer (something for sale or rent) or wanted (someone looking for it); both without it"})
    shipping_only = Flag(metadata={"description": "true: only ads the seller ships"})
    price_dropped_only = Flag(metadata={"description": "true: only ads whose price was lowered"})
    condition = CommaListField(value_map=refs.CONDITIONS, metadata={
        "description": f"item condition, one or more of: {_choices(refs.CONDITIONS)}"})
    published_within_days = PositiveInt(max_value=MAX_DAYS, metadata={
        "description": "only ads published in the last N days"})
    sort = ChoiceField(list(refs.SORTS), metadata={
        "description": "relevance (default with keywords), newest (default without), price_asc, price_desc, "
                       "distance (needs latitude and longitude), year_desc, year_asc, mileage_asc (vehicles), "
                       "surface_desc (property)"})
    # vehicles
    brand = StrippedString(load_default=None, validate=_max_length(MAX_NAME), metadata={
        "description": "vehicle make as the site names it (Audi); the makes are in categories/filters"})
    model = StrippedString(load_default=None, validate=_max_length(MAX_NAME), metadata={
        "description": "vehicle model (A3), with brand"})
    year_min = PositiveInt(max_value=2100, metadata={"description": "vehicles: earliest model year"})
    year_max = PositiveInt(max_value=2100, metadata={"description": "vehicles: latest model year"})
    mileage_min = PositiveInt(metadata={"description": "vehicles: lowest mileage, in km"})
    mileage_max = PositiveInt(metadata={"description": "vehicles: highest mileage, in km"})
    power_min = PositiveInt(metadata={"description": "vehicles: lowest power, in hp (CV)"})
    power_max = PositiveInt(metadata={"description": "vehicles: highest power, in hp (CV)"})
    fuel = CommaListField(value_map=refs.FUELS, metadata={
        "description": f"vehicles: one or more of {_choices(refs.FUELS)}"})
    transmission = ChoiceField(refs.TRANSMISSIONS, metadata={"description": "vehicles: manual or automatic"})
    doors = ChoiceField(list(refs.DOORS), metadata={"description": "cars: number of doors, 2 to 5"})
    seats = CommaListField(value_map=refs.SEATS, metadata={"description": "cars: number of seats, one or more of 2 to 8"})
    color = ChoiceField(refs.COLORS, metadata={"description": f"cars: {_choices(refs.COLORS)}"})
    eco_label = CommaListField(value_map=refs.ECO_LABELS, metadata={
        "description": "cars: the DGT environmental label, one or more of zero, eco, c, b"})
    has_warranty = Flag(metadata={"description": "true: only dealer cars sold with a warranty"})
    certified_only = Flag(metadata={"description": "true: only cars certified by their make"})
    # property
    bedrooms_min = PositiveInt(metadata={"description": "property: fewest bedrooms"})
    bedrooms_max = PositiveInt(metadata={"description": "property: most bedrooms"})
    bathrooms_min = PositiveInt(metadata={"description": "property: fewest bathrooms"})
    bathrooms_max = PositiveInt(metadata={"description": "property: most bathrooms"})
    surface_min = PositiveInt(metadata={"description": "property: smallest surface, in m²"})
    surface_max = PositiveInt(metadata={"description": "property: largest surface, in m²"})
    floor = CommaListField(value_map=refs.FLOORS, max_items=len(refs.FLOORS), metadata={
        "description": "flats: one or more of basement, sub_basement, ground, mezzanine, floor_1 ... floor_19, "
                       "floor_20_29, floor_30_39, floor_40_49, floor_50_79, floor_80_100"})
    extras = CommaListField(value_map=refs.PROPERTY_EXTRAS, metadata={
        "description": f"property: must have all of {_choices(refs.PROPERTY_EXTRAS)}"})
    beach_distance_max = PositiveInt(metadata={"description": "property: at most this many metres from the beach"})
    page = _page_field()

    @validates_schema
    def _check(self, data, **kwargs):
        errors = {}
        lat, lng = data.get("latitude"), data.get("longitude")
        if (lat is None) != (lng is None):
            errors["longitude" if lng is None else "latitude"] = ["latitude and longitude go together."]
        if data.get("radius_km") is not None and (lat is None or lng is None):
            errors["radius_km"] = ["Needs latitude and longitude."]
        if data.get("sort") == "distance" and (lat is None or lng is None) and not (data.get("query") or {}).get("link"):
            errors["sort"] = ["distance needs latitude and longitude."]
        if data.get("model") and not data.get("brand"):
            errors["model"] = ["Needs brand."]
        for low, high in (("price_min", "price_max"), ("year_min", "year_max"), ("mileage_min", "mileage_max"),
                          ("power_min", "power_max"), ("bedrooms_min", "bedrooms_max"),
                          ("bathrooms_min", "bathrooms_max"), ("surface_min", "surface_max")):
            if data.get(low) is not None and data.get(high) is not None and data[low] > data[high]:
                errors[high] = [f"Must not be below {low}."]
        if errors:
            raise ValidationError(errors)


class AdDetailsSchema(BaseSchema):
    ad = AdRefField(metadata={"description": "ad id (624153949) or a milanuncios.com ad link"})


class AdsBulkSchema(BaseSchema):
    ads = AdsRefField(metadata={
        "description": f"up to {refs.MAX_BULK_ADS} ad ids or ad links, comma-separated"})


# ---- sellers -------------------------------------------------------------------------

class SellerSchema(BaseSchema):
    seller = SellerRefField(metadata={
        "description": "user id (48030732, an ad's seller.id) or a milanuncios.com profile link"})


class SellerAdsSchema(SellerSchema):
    page = _page_field()


# ---- stores --------------------------------------------------------------------------

class StoreSchema(BaseSchema):
    store = StoreRefField(metadata={
        "description": "store id (504102, an ad's store.id) or a milanuncios.com store link"})


class StoreAdsSchema(StoreSchema):
    page = _page_field()


# ---- dictionaries --------------------------------------------------------------------

class SuggestionsSchema(BaseSchema):
    query = QueryField(max_length=MAX_SUGGEST_QUERY, metadata={"description": "the start of a search term (iph)"})


class LocationsSearchSchema(BaseSchema):
    query = QueryField(max_length=MAX_SUGGEST_QUERY, metadata={
        "description": "the start of a town or province name (mad)"})


class CategoriesListSchema(BaseSchema):
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "a category id, slug or link: answers that category with everything under it; "
                       "without it, the whole tree"})


class CategoryFiltersSchema(BaseSchema):
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "category id, slug or link; without it, the filters every category has"})
