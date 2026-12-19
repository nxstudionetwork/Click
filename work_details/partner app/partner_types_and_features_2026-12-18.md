# Click Partner app: partner types, their tools, and the customer services they power

Checked 2026-12-18 by signing in as every seeded partner type (dev login, same API the app uses) and opening its
workspace. Everything below reads and writes the real Click database. Nothing is mocked.

## 1. How it fits together

```
Customer app service  ──books──▶  Click API (Django + PostgreSQL)  ◀──works──  Partner app (one per business type)
                                         ▲                ▲
                       Buddy (customer assistant)    Business OS (staff: partner accounts, support, approvals)
```

* **One sign-in, one business.** Each partner login sees only its own business (server-enforced). Team roles are
  owner / manager / staff, and owner-only screens are hidden from the others and refused by the server.
* **Business OS is above the Partner app.** It approves and suspends partners, checks documents, lists or unlists
  them, sees each partner's 360° view, and answers their support tickets (Partner Accounts / Partner Support).
* **Buddy** plans with the same live data customers see (for example, event packages partners publish appear in
  Buddy's event plans straight away).

## 2. Partner types → what they get in the Partner app

| Partner type (categories) | Customer app service | Partner app tools | Verdict |
|---|---|---|---|
| **Driver / Ride**: Cab, Auto, Bike, Driver | Ride | Go online, **ride requests with a countdown, accept/decline**, **trip map (pickup A, drop B, your live position)**, Navigate (opens maps), trip steps (arrived, start, complete), trips, earnings, live location sharing, documents | Complete. Like Uber Driver, apart from in-app turn-by-turn (opens the phone's maps app instead) |
| **Parcel / Delivery**: Delivery Rider, Parcel Partner, Courier, Delivery Agency, Fleet, Logistics | Parcel | Requests, active delivery with **trip map**, Navigate, multi-stop, proof steps, earnings | Complete for riders. Agencies and fleets use the same rider screens (no fleet dispatch board yet) |
| **Restaurant / Food**: Restaurant, Cafe, Cloud Kitchen, Bakery, Food stall | Food | New orders (accept with prep time), Kitchen board, Ready, Menu with items, photos and stock, hours, offers, sales | Complete |
| **Shop / Retail** (12 kinds incl. Grocery, Supermarket, Fashion, Electronics) | Groceries, Shop, Stores | Orders, packing, products and stock, stock history, hours, insights, sales | Complete |
| **Pharmacy** | Pharma | Orders with prescription check, packing, products, sales | Complete |
| **Hotel / Stay**: Hotel, Resort, Lodge, Homestay, Serviced Apartment | Hotels | **Reservations** (confirm, check-in, check-out, no-show), **calendar**, rooms and rates, housekeeping, offers, insights, earnings | Complete. Guests book, the manager manages |
| **Show / Cinema**: Cinema, Theatre, Live show, Ticketing venue | Movies, Shows, Tickets | Shows and screens, bookings, entry check, revenue | Complete |
| **Services**: Electrician, Plumber, Carpenter, Cleaning, Technician, Mechanic, Beauty, Professional, Home | Services | Job requests, jobs (quote, start, complete), services and prices, schedule and days off, portfolio, earnings and reviews | Complete |
| **Manpower**: Manpower, Housekeeping, Security staff | Services | Same as Services | Complete |
| **Events**: Planner, Decorator, Photographer, DJ/Host, Makeup, Caterer, Staff, Venue | Events | Quote requests, bookings, **NEW: packages and prices, profile and services, available dates, portfolio** | **Fixed this round.** Before, partners could not manage what customers book |
| **Experiences**: Temple, Attraction, Activity, Sports venue | Experiences | Today, verify entry (ticket scan or code), slots, earnings | Complete |
| **Travel**: Bus operator, Tour operator, Travel agency | Travel | Generic Home, Orders, Earnings only | **Gap.** No route, seat or departure management yet (see suggestions) |

All 70 live categories map to a working workspace. 18 categories have no seeded test partner yet (for example Cafe,
Bakery, Lodge, Bus Operator, Mechanic). They use the same screens as their siblings above.

## 3. What was added this round

1. **Events partner tools** (the biggest gap):
   * **Packages & prices** (add, edit, switch off, remove; whole-event or per-guest pricing, guest range, hours, what's included, services).
     Saving is validated: price ≥ 0, max guests ≥ min, ≤ 30 packages. A package with bookings is switched off, never deleted.
   * **Events profile**: tagline, about, experience, team size, logo and cover, services offered, occasions, travel radius,
     events per day, notice days, guest range, cancellation policy.
   * **Available dates**: tap dates on a month calendar to block them.
   * **Portfolio**: event photos.
   * Owner-only (prices are the owner's call). An Events menu: Home | Requests | Packages | Dates | Menu.
2. **Driver and delivery trip map**: shows on ride requests and the active trip. Same open map as the customer app
   (MapLibre + OpenFreeMap: no API key, no Google). It loads only when a trip card is on screen, and the
   production security policy allows only the map host.
3. **Tests**: 6 new backend tests (packages, validation, ownership, booked package protection, team members blocked,
   trip map data) and an updated Partner app menu test.

## 4. Suggestions (my recommendations, in order)

1. **Bus / tour / travel-agency tools**: routes, departures, seat layout, seat inventory and boarding list. This is
   needed before travel partners can sell on Click. It is the next real gap.
2. **Fleet dashboard** for delivery agencies and cab fleets: one owner, many drivers, assign and track.
3. **In-app turn-by-turn and road route** on the trip map (the server already has a road-route service for the
   customer app; reuse it for drivers).
4. **Push notifications** (Firebase/APNs) for new orders and ride requests when the app is in the background.
   Today the partner must keep the app open.
5. **Seed one test partner for each empty category** (Cafe, Lodge, Bus Operator, …) so every type can be tried.
6. **OTP sign-in and payouts**: already planned for the next phase.

## 5. What I need from you

* Decide whether **Travel (bus/tour)** should launch in the first city. If yes, it's the next build.
* For production: a map style URL if you want your own map host (`VITE_MAP_STYLE_URL`, otherwise OpenFreeMap is used),
  and the website URL for terms links (`VITE_WEBSITE_URL`). Both are environment settings, not code.
