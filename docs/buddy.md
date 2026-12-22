# Buddy

Buddy is Click's intelligence and orchestration layer. It has no app, login, database or cart of its own: it lives in
`backend/apps/ai` and uses the same services, records and permission checks as the Customer App, the Partner App and
Business OS.

## Where Buddy runs

| Surface | Endpoint | What it can do | Who decides access |
|---|---|---|---|
| Customer App `/buddy` | `/api/v1/assistant/conversations…`, `/assistant/actions…`, `/assistant/plans…` | Answer questions about everything Click offers and about the customer's own records, plan multi-service trips, and act through confirmed actions | Customer scope only: every query filters by `request.user.customer_profile` |
| Partner App `/buddy` | `POST /api/v1/partner/assistant` | Today's summary, delays, today's queue, low stock, the next stop, and earnings (managers and owners only) | The member's partner and role, resolved on the server (`partners.team`); the `ACCESS` map in `partners/urls.py` |
| Business OS AI panel | `POST /api/v1/os/ai` | Delays, cancellations, complaints, growth and a management brief, plus the existing Business AI tools | `apps.workspace.ai`: each tool's permission and org-wide scope are checked before it runs |

## How a customer message is handled (`conversation.run`)

1. **Language.** `lang.detect` recognises English, Telugu and Hindi in native script or romanised, including mixed
   messages such as "Chennai ki trip plan cheyyi". `lang.normalise` turns the message into plain English intent text.
   Buddy's own phrases are answered in the customer's language (`lang.PHRASEBOOK`).
2. **Planner first.** `planner.handle` takes trip requests and follow-ups on an open plan. If the message isn't about a
   trip, it returns nothing.
3. **Otherwise** the provider (`ClickBasicBuddy` by default) answers from the per-domain modules (orders, hotels,
   travel, rides, events and others), exactly as before.

## Buddy Plans (multi-service trips)

A Buddy Plan (`BuddyPlan` with `PlanItem`s) groups the parts of a trip. Each part keeps its own service lifecycle and,
once booked, points at that service's real record (`ref_kind` / `ref_id`). The plan is a view over those records, not
a second cart or a second order system.

**Planning.**
- Buddy asks only for what is missing, one question at a time: city → people → days → dates → style or budget → origin.
- The origin defaults to the city of the saved address, and Buddy says so.
- Styles can be mixed per category, for example "economy travel, a really good hotel".
- A budget is split across the parts. A part the customer cares about ("really good hotel") is protected and has no cap.
- Every option comes from a live search. Prices are labelled as one of:
  - **exact**: hotel rates for the dates
  - **from**: travel fares, experiences, shows
  - **estimate**: ride fares, food
- Nothing is invented. Where a service doesn't exist in a city, Buddy says so.

**Changing the plan.** Follow-ups change only what they touch, and dependent parts are rebuilt (rides follow the hotel
and the travel legs). Examples:
- "option 2 for hotel"
- "make the hotel cheaper"
- "remove food"
- "use a cab instead"
- "make it 4 days"
- "budget 18k"

**Plan → Review → Confirm → Execute → Verify → Report.**
- A message never executes anything. "Book it" or "do it" proposes a `plan_execute` action.
- The server builds the summary of that action, which ends "Nothing is paid now". It must be confirmed within 10
  minutes.
- Each part runs in its own savepoint with its own idempotency key, so one failure never undoes the others.
- Buddy reports what was confirmed, what is still open and what failed ("…didn't go through. Nothing was charged.").
- Confirming again never double-books.

**What Buddy books itself.** Only parts where no money moves:
- hotels with pay at property
- rides scheduled for cash payment

Everything that needs payment (flights, trains, buses, paid hotels, experiences, shows) is handed to that service's own
checkout. Buddy never pays, cancels or spends money for the customer.

### Adding a service

Add a capability in `apps/ai/capabilities.py` with three functions:
- `build(ctx, role, plan)`: returns options from that service's real search, each with a `price_kind`.
- `execute(customer, item)`: books through the service's own functions, or returns a checkout path.
- `live(item)`: reads the current status of the booked record.

Then register it in `REGISTRY` and give it a role in `plans.ROLES`. The planner, the plan card, confirmation,
execution and reporting work for the new service without further changes.

## Learning from customers (`apps/ai/learning.py`)

Buddy improves from how customers respond, without letting one customer teach it something wrong for everyone.

**Signals.**
- Every Buddy reply is marked *answered*, *not understood* or *nothing found* (`ConversationMessage.outcome`).
- Customers can rate any reply 👍 or 👎. A 👎 has a reason: didn’t understand me, wrong information, not helpful, or
  too long. Any note is redacted before it is saved.

**Lessons (phrasings).**
- When Buddy misses a message and the customer's next message within 10 minutes is understood, the pair becomes a
  `PhraseLesson`, for example "can you please" → "what can you do?".
- If Buddy plainly didn't understand (or the customer said so with 👎), the lesson helps **that customer at once**.
- If Click merely had nothing for the first phrasing, it may have been a different request, so the lesson waits for
  review.
- A lesson applies to **everyone** only after a reviewer approves it in Business OS (`cx.buddy.manage`). Reviewers see
  how many different customers taught it. Approvals and rejections are audited.
- A lesson only changes how a message is read. A rewritten message never runs an action by itself.

**Automatic training.**
- **Learns on its own:** once 3 different customers whom Buddy plainly missed rephrase a phrase the same way, Buddy
  applies it for everyone, with no reviewer needed (`AUTO_TEACHERS`). Different meanings don't add up.
- **Checks itself:** every use of a learned phrasing is counted. If its replies keep missing, or customers mark them
  👎 "didn't understand me", it retires itself (at least 2 failures making up a third or more of its uses). This
  applies whether a person or Buddy approved it.
- **People stay in charge:** a reviewer's rejection is never overridden by customers. A reviewer can withdraw anything
  Buddy learned, or bring back anything it retired; bringing one back resets its track record.
- **Partner app ratings:** every member can rate a Partner Buddy answer 👍/👎 (with a reason). When a member rephrases
  after a miss, the rephrasing is *suggested* for review in Business OS; partner phrasings never apply until a reviewer
  approves them, and 👎 "didn't understand me" retires a taught one that keeps going wrong.
- **Transparency:** when Buddy reads a customer's message with a learned phrasing, the reply says "I read this as …"
  so the customer can 👎 it if that was wrong.
- **Alerts:** Business OS raises an alert for people with `cx.buddy.view` when phrasings wait for review, when Buddy
  retired one this week, or when it understood fewer than 80% of customers in the last 24 hours; each clears itself.
- **Demand:** the Business OS assistant answers "What are customers asking for that we don't have?" from searches
  that found nothing on Click.
- **Partner app:** Partner Buddy's misses are counted too. A phrasing a reviewer teaches for the Partner app applies
  to partners only, never to customers.

**Preferences.**
- Buddy remembers what a customer told it they like: trip style, per-category styles and ride type.
- It uses them to ask fewer questions and always says when it did ("I went with Economic, like you chose before").
- Customers can ask "What do you remember about me?" and "Forget what you learned", or use **Settings → What Buddy
  remembers**.

**Demand.** Messages Buddy understood but Click had nothing for are counted, so the business can see what customers
want that Click doesn't offer yet.

**Business OS → Buddy feedback & learning** (`/buddy`, `cx.buddy.view`) shows:
- how often Buddy understood customers, and how helpful its replies were rated
- phrasings waiting for review, which a reviewer can approve, edit or reject
- what Buddy didn't understand, which a reviewer can teach it
- what customers asked for that Click doesn't have
- recent 👎 feedback, with customers not identified

The Business AI panel also answers "How is Buddy doing?".

## Contextual help

The order and hotel booking pages have an "Ask Buddy about this…" link. It opens Buddy with that record attached, and
the record is checked to belong to the customer before Buddy uses it.

## Partner Buddy (`apps/ai/partner_buddy.py`)

- Reads only through the Partner workspace provider contract (`apps.partners.workspace`) for the signed-in member's
  partner.
- Never acts: actions stay on the Work page with their own checks.
- Refuses questions about other partners, customers' personal details, Click's platform figures or Business OS,
  whatever the wording.
- Earnings follow the same rule as the Earnings page: managers and owners only.

## Business OS (`apps/ai/business_tools.py`)

The tools are added through `apps.workspace.ai.EXTRA_TOOLS`. Each declares a permission:

| Tool | Permission |
|---|---|
| `delays` | `operations.order.view`, org-wide |
| `cancellations` | `operations.order.view`, org-wide |
| `complaints` | `cx.ticket.view` |
| `growth` | `analytics.business.view`, org-wide |

The management brief puts together only the sections the person may see and lists the ones it left out. Every figure
is counted from the service tables when the question is asked.

## What needs outside input

| Input | Setting | Why |
|---|---|---|
| A language model provider | `CLICK_AI_PROVIDER` and its API key | Free-form replies, and full translation of answers outside the planner. Without it, Buddy runs in its deterministic mode. |
| A speech provider | — | Voice processed on the server. Today voice uses the browser's own speech recognition. |
| A payment gateway | — | Buddy-assisted paid checkout. Paid parts are handed to the service's checkout today. |
| A routing provider | `CLICK_ROUTER_URL` | Road distances and times for ride estimates. Without it, straight-line estimates are used. |
| Real inventory and partners per city | — | The development seed includes Chennai hotels so the flagship trip example works end to end. |

## Tests

- `apps/ai/test_buddy_plans.py`: language, progressive questions, complex trips, budgets, follow-ups, partial and full
  confirmation, failures, double-booking protection and privacy.
- `apps/ai/test_buddy_surfaces.py`: Partner roles and scope, and Business OS permissions.
- `apps/ai/test_buddy_learning.py`: feedback, lessons (personal and after review), preferences, forgetting, and
  reviewer permissions.
