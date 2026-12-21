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
| **Events**: Planner, Decorator, Photographer, DJ/Host, Makeup, Caterer, Staff, Venue | Events | Quote requests with an **itemised quote page** (plan, photos, messages, add-ons, decline), bookings and milestones, packages and prices, profile and services, available dates, portfolio | Complete (fixed 2026-12-18/19) |
| **Experiences**: Temple, Attraction, Activity, Sports venue | Experiences | Today, verify entry (ticket scan or code), slots, earnings | Complete (the Home "Verify entry" button was a dead link; fixed 2026-12-19) |
| **Travel**: Bus operator, Tour operator, Travel agency | Travel | Bus operators: **Today's departures, Boarding (mark passengers boarded), Upcoming runs, History**, run late / back on time / cancel run with automatic refunds. **Routes and fares** (owner only): seat fares, running days, how far ahead it can be booked, stop or resume sales. New routes and stops are added by Click after permits are verified. Tour operators and agencies: tour packages via Experiences | Bus: complete (fares and timetables added 2026-12-21) |

All 70 live categories map to a working workspace. Test logins now also exist for Cafe (CLK-PT-000119), Bakery (120),
Cloud Kitchen (121), Food stall (122), Electronics (123), Fashion (124), Home store (125), Theatre (126), Arena (127) and
Bus Operator (132), each linked to the store, venue or operator customers already see. Still without a test login: Lodge,
Mechanic, Beauty, Professional service, Sports venue, courier/fleet companies, Supermarket and a few retail kinds. They use
the same screens as their siblings above.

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

## 3b. Round of 2026-12-19: every login type checked on a phone screen

Signed in as 14 partner types (restaurant, cafe, bakery, driver, hotel, homestay, cinema, theatre, grocery, electronics,
pharmacy, parcel, cleaning, decorator, temple, bus operator) and opened every menu page at 375 px phone width,
about 120 pages. Checked for sideways overflow, text under 11 px, buttons too small to tap, error screens and fonts.

Found and fixed:
* **Font**: the app named Inter but never loaded it, so every phone showed its own system font. Inter is now bundled with
  the app (same as the customer app and website), so it looks the same on every device and needs no outside font service.
* **Hotel calendar** overflowed a phone screen by 32 px. Toolbars now wrap on narrow screens.
* **Temple / attraction "Verify entry"** on Home pointed to a page that doesn't exist.
* **Event quote requests**: "View" led nowhere, and there was no way to send an itemised quote. Added a quote request page.
  Requests for a date that has already passed leave the queue and can't be quoted.
* **Bus operators** had a generic "Orders" menu and a departure link to a view that doesn't exist. Added a bus menu
  (Today | Boarding | Upcoming | History) and fixed the link.
* **Restaurant menu items**: an image link of 201 to 500 characters crashed the server (500) instead of showing a message.
* Nine missing test logins added (see above).

Everything else passed: no overflow, no tiny text, no undersized buttons, no error screens.

Note: this computer has 8 GB of memory and was down to about 1 GB free with several sessions, browsers and servers running.
PostgreSQL ran out of memory and restarted twice during testing. That's the machine, not the app, but a production or
staging server should have its own database with enough memory.

## 3c. Round of 2026-12-21: colours, motion, bus fares

* **Colour contrast** checked on 15 screens across 6 partner types against the WCAG AA standard (4.5:1 for normal
  text). Four things failed and are fixed: the red used for Reject/danger (3.96:1, now 5.3:1), the green used for
  success tags (3.83:1, now 5.3:1), the orange count badges on Home and Orders (white on orange, 2.36:1, now dark text,
  7.5:1) and the "Partner" label in the header (4.2:1, now 6.2:1). The palette looks the same; only these shades moved.
* **Motion**: screens fade and settle in, lists arrive in order, cards lift on hover (mouse only), buttons and chips
  press in, and urgent emphasised work pulses gently three times. All of it is short, animates only position and
  opacity, and turns off for people who set "reduce motion" on their phone.
* **Bus operators set their own fares and timetables** (Menu → Routes and fares, owner only). Fares from ₹50 to
  ₹20,000. A new fare reaches customer search at once (checked live: raising Bengaluru → Hyderabad by ₹100 changed the
  customer price), and tickets already sold keep their price. A running day can't be removed while passengers are
  booked on it: the operator cancels that run first, which refunds them. Pausing sales keeps existing bookings.
* All 21 test logins open a live workspace connected to the store, venue, route or service customers see.

## 4. Suggestions (my recommendations, in order)

1. **Fleet dashboard** for delivery agencies and cab fleets: one owner, many drivers, assign and track.
2. **In-app turn-by-turn and road route** on the trip map (the server already has a road-route service for the
   customer app; reuse it for drivers).
3. **Push notifications** (Firebase/APNs) for new orders and ride requests when the app is in the background.
   Today the partner must keep the app open.
4. **Test logins for the remaining empty categories** (Lodge, Mechanic, Beauty, Sports venue, courier companies).
5. **OTP sign-in and payouts**: already planned for the next phase.
6. **Seat-map editor for bus operators** (seat layout is still set by Click), and fare rules such as weekend prices.

## 5. What I need from you

* Bus fare limits: I set ₹50 to ₹20,000 per seat. Tell me if Click wants a different range or an approval step for
  big changes.
* For production: a map style URL if you want your own map host (`VITE_MAP_STYLE_URL`, otherwise OpenFreeMap is used),
  and the website URL for terms links (`VITE_WEBSITE_URL`). Both are environment settings, not code.
