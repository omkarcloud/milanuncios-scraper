"""Cache TTL per /milanuncios/* surface (cache.py, keyed on the validated
params). A classifieds site moves by the minute at the top of a search and
by the day everywhere else.
"""
from datetime import timedelta

# ads/search pages, sellers/ads, stores/ads: new ads land every minute and
# renewed ones jump to the top
LISTING_CACHE = timedelta(minutes=10)
# the exact total of a search: moves with the listing
COUNT_CACHE = timedelta(minutes=10)
# what a search link means (its filters and sort): fixed by the link's text
SEARCH_LINK_CACHE = timedelta(hours=24)
# ads/details: price, reserve status and favourites change through the day
AD_CACHE = timedelta(minutes=30)
# ads/bulk: the same rows as a listing, asked by id
BULK_CACHE = timedelta(minutes=15)
# a public profile (sellers/details, the header of sellers/reviews):
# rating and review count move with a sale, at most a few times a week
PROFILE_CACHE = timedelta(hours=6)
# sellers/reviews: a private seller gains a review every few weeks
REVIEWS_CACHE = timedelta(hours=6)
# a store's record and its shop block (name, address, phones): set once
STORE_CACHE = timedelta(hours=12)
# search/suggestions: the suggestion index follows what people search, slowly
SUGGESTIONS_CACHE = timedelta(hours=24)
# locations/search and the name of a place id: Spain's towns do not move
LOCATIONS_CACHE = timedelta(days=7)
PLACE_CACHE = timedelta(days=30)
# the category tree, a category's id and its filter form: change with a
# site release
CATEGORIES_CACHE = timedelta(hours=24)
