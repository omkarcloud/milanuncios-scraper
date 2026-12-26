# 🚀 Milanuncios Scraper

Milanuncios Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Milanuncios data for free.

## ✨ What Can I Get?

- 🏷️ **Full details of 13M+ ads** — price, price rating against the market, description, every attribute, all photos, location, seller & dealer phone
- 🔍 **Search all of Spain in 1,118 categories** — keywords or a whole search link, place & radius, price, private or pro, 9 sorts & each category's own filters
- 🚗 **309K+ cars & 909K+ property ads** — make, model, year, mileage, fuel, finance offers, bedrooms, m², floor & extras as plain filters
- 🏪 **Sellers & stores behind 10.3M+ pro ads** — store phone & address, ads and sales counts, star rating & every review

## 🚗 Example: A Full Milanuncios Ad

```json
{
  "id": "596857883",
  "title": "PORSCHE 911 Carrera",
  "link": "https://www.milanuncios.com/porsche-de-segunda-mano/porsche-911-carrera-596857883.htm",
  "ad_type": "offer",
  "seller_type": "professional",
  "description": "Desde Centro Porsche Marbella, concesionario oficial de Porsche, nos complace presentarle esta extraordinaria unidad del 911 Carrera…",
  "price": { "amount": 84900, "currency": "EUR", "includes_taxes": true, "previous_amount": 89900, "drop_percentage": 6 },
  "price_rating": "fair_price",
  "price_indicator": { "rating": "fair_price", "rank": 3, "average_amount": 81000, "difference_amount": 3900, "range_from": 75330, "range_to": 86670, "currency": "EUR" },
  "vehicle": { "brand": "PORSCHE", "model": "911", "year": 2017, "mileage_km": 117100, "fuel": "gasoline", "transmission": "automatic", "doors": 2, "engine": "370 CV" },
  "attributes": [
    { "name": "kilometers", "label": "kilómetros", "value": 117100, "text": "117.100 kms" },
    { "name": "warranty", "label": "garantía", "value": "12 meses (1 año)", "text": "12 meses (1 año)" }
  ],
  "photos_count": 27,
  "photos": ["https://images.milanuncios.com/api/v1/ma-ad-media-pro/images/e8b1938e-f008-4b44-a6a2-f0e77df857fb"],
  "location": { "city": { "id": "34291", "name": "Nueva Andalucia" }, "province": { "id": "29", "name": "Málaga" }, "region": { "id": "55", "name": "Andalucía" } },
  "seller": { "id": "239024837", "name": "Centro Porsche Marbella", "seller_type": "professional" },
  "store": { "id": "488883", "name": "Centro Porsche Marbella", "phone": "951125468", "address": { "street": "Ctra de Cadiz Km 175.3 Puerto Banus", "city": "Nueva Andalucia", "postcode": "29660" } },
  "contact_methods": { "has_chat": false, "has_form": true, "has_phone": true, "has_whatsapp": true },
  "favorites_count": 7,
  "published_at": "2026-06-09T09:59:05Z"
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Milanuncios Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/milanuncios-scraper
cd milanuncios-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

Milanuncios answers ads, search, stores and categories from your own connection. Its seller profiles answer Spanish addresses only: for Seller Details and Seller Reviews from outside Spain, set `MILANUNCIOS_PROXY=http://user:pass@host:port` to a Spanish datacenter proxy.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/ads/details?ad=596857883"
```

```json
{
  "id": "596857883",
  "title": "PORSCHE 911 Carrera",
  "link": "https://www.milanuncios.com/porsche-de-segunda-mano/porsche-911-carrera-596857883.htm",
  "seller_type": "professional",
  "price": { "amount": 84900, "currency": "EUR", "previous_amount": 89900, "drop_percentage": 6 },
  "price_rating": "fair_price",
  "price_indicator": { "rating": "fair_price", "average_amount": 81000, "range_from": 75330, "range_to": 86670 },
  "vehicle": { "brand": "PORSCHE", "model": "911", "year": 2017, "mileage_km": 117100, "fuel": "gasoline", "engine": "370 CV" },
  "photos_count": 27,
  "location": { "city": { "id": "34291", "name": "Nueva Andalucia" }, "province": { "id": "29", "name": "Málaga" } },
  "seller": { "id": "239024837", "name": "Centro Porsche Marbella" },
  "store": { "id": "488883", "name": "Centro Porsche Marbella", "phone": "951125468" },
  "favorites_count": 7,
  "published_at": "2026-06-09T09:59:05Z"
}
```

All 12 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

12 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Ad Details / Bulk | `/ads/details`, `/ads/bulk` | The whole ad in one call, or up to 100 ads at once |
| Search Suggestions | `/search/suggestions` | Milanuncios' own keyword suggestions as you type |
| Search Ads | `/ads/search` | 13M+ ads with keyword, place, price, car and property filters |
| Seller Details | `/sellers/details` | Star rating, reviews, ads and sales counts, plus their store |
| Seller Ads / Reviews | `/sellers/ads`, `/sellers/reviews` | Every ad a seller has online and every review they got |
| Store Details / Ads | `/stores/details`, `/stores/ads` | A dealer's or shop's phone, address and every ad it has |
| Search Locations | `/locations/search` | Spanish towns and provinces with the IDs search takes |
| Categories / Filters | `/categories/list`, `/categories/filters` | All 1,118 categories and each one's own search filters |

## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/milanuncios-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=milanuncios-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/milanuncios-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=milanuncios-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://milanuncios-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/ads/details",
    params={"ad": "596857883"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Milanuncios Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/milanuncios-scraper-github-whatsapp)

[![Ask Us by Email about Milanuncios Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Milanuncios%20Scraper%20API&body=I%20need%20help%20using%20the%20Milanuncios%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/milanuncios-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/milanuncios-scraper)
