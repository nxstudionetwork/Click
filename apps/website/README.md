# Click. website (`@click/website`)

The public website for Click., a startup by IFX Group. It tells the story in one pass:
what Click. is → what you can do → how it works → Buddy → why → where it's live → people & partners → use it.
It also has **log in / create account** on the shared Click. identity.

```bash
npm run dev:web                   # http://localhost:5178 (proxies /api to Django on :4000)
npm run build -w @click/website   # static, prerendered site in apps/website/dist
npm test -w @click/website
```

## Pages

`/` home · `/services` what you can do · `/partners` · `/about` (story, vision, Our Team, IFX Group, careers `#careers`)
· `/safety` · `/download` · `/faq` · `/contact` · `/privacy` · `/terms` · `/login` · `/signup` · `/account`.

## How it connects (and only to this)

| Piece | Uses |
|---|---|
| Log in / create account | `/login?next=app` sends people straight into the Click. app after signing in; plain `/login` goes to `/account`. `@click/phone-auth` (WhatsApp/SMS OTP) → `POST /auth/identity/exchange` → `POST /auth/identity/signup` (profile + first address), the same flow as the Click. app. The session is the shared httpOnly refresh cookie, so someone who signs up here is signed in to the Click. web app on the same site. |
| Contact form | `GET /api/v1/site/enquiry-topics`, `POST /api/v1/site/enquiries` (`backend/apps/website`): throttled (`THROTTLE_SITE_ENQUIRY`), honeypot-protected, same validation rules on both sides (`src/lib/contact.ts` ↔ `views.py`). Enquiries appear in Django admin → *Website → Enquiries* with a `WEB-XXXXXXX` reference. |
| "Use Click." / Buddy / partner links | Named destinations in `src/lib/config.ts`: `CUSTOMER.*` (home, buddy, help…) built on `VITE_CUSTOMER_APP_URL`, `PARTNER.open` / `PARTNER.join` built on `VITE_PARTNER_APP_URL`. Components never write app URLs themselves, and `src/test/links.test.tsx` checks that partner actions never point at the customer app (and the reverse). The website imports no code from the apps. |
| Business OS | Website enquiries are handed to the team that owns them (`backend/apps/website/os_bridge.py`): *Want to be a Partner*, *Partner*, *Partnership* and *Business* become **Sales → Leads** (source `website`, or `social` for visitors from a tagged post), *Feedback* becomes **Customer / CRM → Feedback**; the rest stay in Django admin. The enquiry records which OS item it created (`os_record`), and the admin action "Send to Business OS" retries any that weren't forwarded. A small "Team sign-in" footer link opens Business OS (`VITE_OS_APP_URL`). |
| Social promotion | `src/lib/attribution.ts` keeps a visit's first `utm_source / utm_medium / utm_campaign` and sends it with the contact form, so leads in Business OS show which post or campaign brought them. The home page's *Spread the word* block shares Click. through WhatsApp, X, Facebook and LinkedIn's own share pages (tagged `utm_campaign=share`), the phone's share sheet and copy link. Every page has a 1200×630 share card (`public/brand/og-card.png`, regenerate with `scripts/og-card.py`). Tag your own posts like `https://<site>/?utm_source=instagram&utm_medium=social&utm_campaign=hyd_launch`. |
| Buddy | The home page introduces Buddy with a labelled example conversation; "Try Buddy in Click." opens `/buddy` in the customer app, where the real assistant runs. |
| Brand | `@click/ui` logo, icons and spinner; tokens in `src/styles/tokens.css` follow the brand board. |

## Content you edit (all in `src/content/`, nothing is ever faked)

| File | What | Empty means |
|---|---|---|
| `site.ts` | `CONTACT` (email, phone, address), `CITIES` (live cities), `SOCIALS`, `STORES` (Play/App Store links) | phone: "opens soon" note · socials: greyed "coming soon" icons, not links · stores: "Coming soon" buttons, not links · address: hidden |
| `team.ts` | Our Team (name, role, one line, optional photo in `public/media/team/`) | monogram shown instead of a photo |
| `voices.ts` | Real, approved customer/partner voices (quote, optional rating, video or audio) | an invitation to share feedback |
| `partners.ts` | `PARTNER_SHOWCASE`: partners live on Click. who approved being shown (optional logo) | partner types + "Become a partner" |
| `media.ts` | Real app videos (walkthrough). Put files in `public/media/video/` with a `.webp` poster | the built-in animated walkthrough plays |
| `services.ts`, `faq.ts` | Services (mirror of the app catalogue), FAQ | — |

Videos load nothing but the poster until played (`preload="none"`); ambient clips play muted only while on screen and
never with reduced motion. Page titles/descriptions are in `src/lib/seo.ts`. Legal copy (`src/pages/Legal.tsx`) must be
reviewed before launch.

## SEO and hosting

`npm run build` renders every page to static HTML (`scripts/prerender.mjs`) with its own title, description, canonical
URL, Open Graph tags and JSON-LD (Organization with cities and contact, WebSite, FAQPage), then hydrates. Each page is
written as `page/index.html` and `page.html`, so clean URLs work with or without a trailing slash; if a host serves the
wrong page's HTML, the client renders instead of hydrating. The build also writes `sitemap.xml` and `robots.txt`.
Set `VITE_SITE_URL` and the app URLs (see `.env.example`) for production builds.

Serve `dist/` from any static host (404 → `404.html`) and proxy `/api` to the Click. API on the same site so the
session cookie is shared. If the website and the app live on different subdomains, the refresh cookie's domain must
cover both.
