# Click Business OS — foundation

The internal operating system for running Click. This document describes the **foundation** every future module
(Finance, People & HR, Procurement, Partners, …) plugs into. Modules are built one by one on top of it; none of
them may add their own login, permission, notification, approval or audit system.

## Where things live

| Layer | Backend (`backend/apps`) | Frontend (`apps/business-os`) |
|---|---|---|
| Organization (company, business units, regions, states, cities, sites, departments, teams) | `organization` | Settings → Structure |
| People record (who someone is: employee ID, designation, department, location, manager) | `people` | Profile, `/people/:id` |
| Identity & access (OS accounts, sessions, MFA, roles, scoped permissions, approval authority, service accounts) | `access` | Login, Settings → Users / Roles / Security |
| Audit (append-only) | `audit` | Settings → Audit trail |
| Workflows (approval policies, levels, requests, delegation, escalation) and tasks | `workflows` | Approvals, Tasks, My Work, Settings → Workflows |
| Workspace (context, Home widgets, notifications, search, calendar, module registry pages, Business AI) | `workspace` | Shell, Home, Notifications, Search, Calendar, `/m/:module` |
| Shared contract | — | `packages/api/src/os.ts` (`osApi`) |

API surface: **`/api/v1/os/*`** (`backend/apps/workspace/urls.py`). Same error envelope, camelCase and pagination as
the rest of Click.

## Business model principle

Click is primarily a technology platform / mediator. It is **not** automatically the supplier of what is listed.
`apps/organization/commercial.py` defines the commercial relationship types (marketplace, commission partner,
agency, Click-operated, Click-owned inventory, third-party fulfillment, other approved). Every future record that
creates money movement or liability (contracts, invoices, commissions, settlements, taxes, refunds, payouts,
reporting) must store one of these — never assume "Click sold it". The Home business snapshot labels platform
collections as GMV, not Click revenue, for the same reason.

## Sign-in

`identify → password → (MFA) → session`, with an "How are you accessing?" step (Employee, Administrator,
Partner / Business, Other authorized account).

- Work email, employee ID or verified phone as identifier. Unknown identifiers get the same answer as known ones.
- Passwords use Django's validators; 5 failures lock the account for 15 minutes (security notification + audit).
- TOTP two-step verification (RFC 6238, secrets encrypted at rest, replay-protected) with 10 single-use recovery codes.
- **No admin backdoor.** "Administrator" is an ordinary account whose roles grant administration permissions; that
  path is refused for anyone without them.
- Partner and external accounts never get employee access; their scopes are clamped to their own partner business.
- Service accounts (`Authorization: ClickKey <prefix>.<secret>`, hashed) can't use interactive endpoints.
- Methods offered are configuration (`CLICK_OS_AUTH_METHODS`); OTP / SSO plug in at the identify step later.
- Invitations: an admin creates the account, the person sets their own password from a single-use 7-day link.

### Sessions

- Separate refresh cookie `click_os_refresh` (path `/api/v1/os/auth/`), so a customer or partner session never
  signs anyone into Business OS.
- Every access token carries `os_sid`; the server checks that session on **every request**, so logout,
  "sign out everywhere", password change, suspension and role removal take effect immediately.
- Idle timeout (`CLICK_OS_IDLE_MINUTES`, 60) and absolute maximum (`CLICK_OS_SESSION_MAX_HOURS`, 12).
- A sign-in from a device the account never used raises a security notification (suspicious-login signal).

## Permissions: MODULE → RESOURCE → ACTION → SCOPE

- The catalogue is code: `backend/apps/access/registry.py` (27 navigation workspaces, ~290 permissions, synced to
  the database after every migrate). The 50 business areas in `work_details/os/modules_os.txt` are grouped into
  those workspaces (`includes`) so the sidebar stays usable.
- A role grants each permission at a scope: `own`, `team`, `department`, `branch` (nearest site), `city`, `state`,
  `region`, `business_unit`, `organization`. Scopes resolve from the assignment's anchor (unit / department /
  team), falling back to the person's HR record. Unresolvable scopes grant nothing (fail closed).
- Roles can inherit from a parent role, be limited to an audience (employee / partner / external / service), and
  require MFA. Sensitive permissions (payroll, identity administration, sensitive audit) need MFA when
  `CLICK_OS_SENSITIVE_REQUIRES_MFA` is on (always outside development).
- Approval authority: per-role limits per approval type (expense, purchase, refund, discount, hiring, payment).
- Anti-escalation: nobody changes their own roles or status; you can only grant permissions you hold yourself
  (organization-wide grants need your own organization-wide grant); built-in roles are read-only templates.

Enforcement order: navigation hides → route guard blocks → **API refuses** → **queryset is filtered by scope**.
The frontend is never the security layer.

### Writing a module endpoint

```python
from apps.access.api import OSView

class InvoiceListView(OSView):
    permissions = {"GET": "finance.invoice.view", "POST": "finance.invoice.create"}

    def get(self, request):
        scope = self.authz.scope("finance.invoice.view")
        qs = scope.filter(Invoice.objects.all(), unit="org_unit", department="department", owner="created_by")
        return self.paginate(qs, InvoiceSerializer)
```

Then: `record(request, "finance.invoice.update", category="financial", resource=inv, old=..., new=...)` for audit,
`notify(user, "business", ...)` for notifications, `engine.submit(request, "finance.invoice", ...)` for approvals,
a provider in `workspace/search.py` for global search, and a widget in `workspace/widgets.py` for Home.

## Approvals

Policies (`finance.expense`, `procurement.request`, `workflows.general` are installed) → levels (approver
permission, minimum amount, enforce limit, escalate after N hours) → requests → steps. An approver needs the
permission, a scope covering the request's location/department, and an approval limit covering the amount; the
requester can never approve their own request. Delegation lets a colleague decide on someone's behalf (recorded).
Rejection needs a reason. `python manage.py os_escalate_approvals` (run every 15 min) reminds approvers of overdue
steps. All amounts are data, none are hard-coded.

## Home / Command Center

`backend/apps/workspace/widgets.py` (registry), `home_views.py` (API), `pulse.py`, `alerts.py`, `announcements.py`.

- Widgets are registered with a permission and an audience; Home = the role's preset (`Role.home_config`) + the
  person's own layout and saved views (`account.preferences.home`), filtered by permission and scope on every load.
  Each widget is fetched on its own (`/os/home/widgets/<key>`), so one slow or failing source never blanks Home.
- Mandatory: open alerts and critical announcements (critical ones can't be dismissed; some need acknowledgement).
- Business pulse figures come from live platform tables. GMV is labelled *gross transaction value* — it is never
  presented as Click revenue. Platform-wide numbers need organization-wide scope; otherwise the widget says so.
- Alerts are detected from live data by `alerts.DETECTORS`, auto-resolve when the condition clears, and are shown
  only to people allowed to see the source data. Run `python manage.py os_detect_alerts` every few minutes
  (Home also triggers detection at most every 120 s).
- Modules plug in through registries instead of editing Home: `PRIORITY_SOURCES`, `MY_WORK_SOURCES`,
  `BRIEFING_SOURCES`, `TEAM_SOURCES`, `INSIGHT_SOURCES`, `calendar.SOURCES`, `search.PROVIDERS`, `ai.EXTRA_TOOLS`,
  `alerts.DETECTORS`, `documents.access.register`, and workflow hooks via `@on_decision(policy_key)`.

## IDs: the OS namespace is separate from the apps

| Record | Format | Where |
|---|---|---|
| Employee | `EMP-000001` (`CLICK_OS_EMPLOYEE_ID_PREFIX`) | Business OS only |
| Position / candidate | `POS-…` / `CAN-…` | Business OS only |
| Customer | `CL-CU-…` (older `CLK-CS-…` kept) | Customer app |
| Partner | `CLK-PT-…` | Partner app |
| Order | `CLK-…` | Customer & partner apps |
| Finance documents | `JV-`, `INV-`, `BILL-`, `CN-`, `DN-`, `PAY-`, `RCPT-`, `STL-`, `EXP-`, `BUD-`, `FA-`, `DSP-`, `AGR-` | Business OS (gap-free `NumberSeries`) |
| Procurement documents | `PR-`, `RFQ-`, `RFP-`, `RFI-`, `QT-`, `AWD-`, `PO-`, `GRN-`, `SRN-`, `CT-`, `SUP-`, `PEX-`, `RP-` | Business OS (same series) |
| Inventory documents | `WH-`, `RCV-`, `FO-`, `PKG-`, `TO-`, `CC-`, `ADJ-`, `QC-`, `RTN-`, `OB-`, `IEX-` | Business OS (same series) |
| Supply chain documents | `SHP-`, `ASN-`, `RTE-`, `CAR-`, `NODE-`, `SCX-`, `RISK-`, `PLN-`, `SCN-` | Business OS (same series) |
| Partner & supplier records | `ORG-`, `REL-`, `ONB-`, `CAPA-`, `RDS-` | Business OS (same series) |
| Marketing records | `CMP-`, `MKP-`, `AUD-` | Business OS (same series) |
| Operations records | `OPS-`, `INC-`, `EXC-`, `OCA-`, `PLAN-`, `IMP-` | Business OS (same series) |
| Locations & branches | `LOC-<CITY>-`, `BR-<CITY>-`, `LCR-` | Business OS (same series) |
| Sales records | `LEAD-`, `OPP-`, `QT-`, `SO-`, `ACC-`, `SUB-`, `PROMO-`, `PRC-`, `ASR-` | Business OS (same series) |
| CRM privacy requests | `PRV-` | Business OS (same series) |

Employee IDs come from `people.models.next_id`, which skips values already taken, so explicit or imported IDs never
collide. Old `CLK-E-` employee numbers were migrated to `EMP-`. An OS session is also separate from customer and
partner sessions: staff sign in to Business OS with their own account and audience.

## People & HR (module 2)

`backend/apps/people/` (API at `/api/v1/os/people/*`), `apps/business-os/src/pages/people/` (UI at `/people`).

- Directory vs record: everyone with directory access sees names, roles, teams and work contact details; the
  employment record, personal details, compensation, cases and restricted documents need their own permissions.
  Personal and pay data never reach search, AI, notifications, analytics or exports that the reader can't see.
- New scope `reports`: managers see their reporting line (from `Employee.manager`); anyone with direct reports gets
  the implicit `people-manager` role.
- People 360 profile tabs are chosen by the server per viewer. Compensation and payroll need MFA outside
  development, and every view of pay, cases and restricted documents is audited.
- Everything that changes employment goes through the approval engine: leave (manager, plus HR from 6 days),
  attendance corrections, positions, offers (hiring limits apply), promotions, transfers, salary revisions and exits.
  Approved changes apply on the effective date and trigger an access review; completing an exit revokes OS access.
- Analytics are aggregates only; groups smaller than 3 are hidden. Anonymous surveys show results only once the
  minimum group has answered.
- Payroll: Business OS produces payroll *inputs* (attendance, paid/unpaid leave, current pay). It does not calculate
  pay; the payroll provider / Finance stays the record of payments.
- Documents use the central store (`apps/documents`): versioned, file type checked by content, access rules owned
  by the module.
- Jobs: `python manage.py os_people_jobs` daily (apply effective-dated changes, probation and document reminders).

## Identity & Access (module 3)

`backend/apps/access/` (`governance.py`, `governance_views.py`; API `/api/v1/os/access/*`), UI at `/access`.
It extends the foundation — accounts, sessions, scoped roles, approval limits, delegation, service accounts — and adds
no second permission system.

- **One grant path.** Admin assignment, access packages, approved access requests and emergency access all go
  through `governance.provision()`: anti-escalation (you grant only what you hold), segregation of duties, audit and
  notification are applied identically.
- **Access requests** use the approval engine (`access.request`: manager, then access administrator). The grant only
  happens if one of the approvers holds the permissions (usually the business owner at level 1); otherwise the request
  is "approved but not granted" with the reason.
- **Access reviews**: periodic, privileged-only and event-triggered (People & HR transfers create one automatically).
  The person's manager reviews; nobody certifies their own access; "remove" takes effect immediately.
- **Segregation of duties**: rules are data (`warning` / `exception` / `block`), checked on every grant. Exceptions
  need `access.sod.approve` and someone other than the person.
- **Emergency (break-glass) access**: only roles marked eligible, at most 8 hours, two-step required, security
  administrators notified, ends automatically, reviewed afterwards by someone else.
- **Analysis**: effective access (direct, inherited, automatic, temporary, delegated, MFA-blocked, conflicts),
  who-has-access, permission simulator (scope + approval limit), role comparison and matrix, role version history with
  diffs, privileged access, orphaned / unused access, an internal access-risk indicator (not a certification).
- Requesting access is everyday work: `access.request.*` never makes someone an administrator.
- **Not provided on purpose:** impersonation ("act as"). Use the permission simulator and effective-access view to
  debug access without ever acting as another person.
- Job: `python manage.py os_access_jobs` every 15 minutes (ends temporary / emergency access, warns 3 days before,
  expires accounts, lapses SoD exceptions).

## Finance (module 4)

`backend/apps/finance/` (API `/api/v1/os/finance/*`), UI at `/finance`. Finance owns financial consequences only;
customers, partners, orders, employees and identities stay in their own apps and are referenced.

- **GTV is not revenue.** Every captured platform payment becomes a `TransactionBreakdown` using the partner
  agreement in force at the time (snapshotted): gross → partner share, Click commission, platform fee, tax on Click's
  fees, gateway cost, who funded the discount. Click-operated / owned-inventory sales are revenue as principal. Wallet
  top-ups and gift cards are a liability. Rides, bookings and other services without a partner agreement yet are shown
  as "unclassified", never guessed into revenue.
- **Double entry** through `ledger.post()` only: balanced to the paisa, open period, valid account mapping (a missing
  mapping refuses to post), idempotent per source. Posted journals are never edited — reversals, credit / debit notes
  and corrective journals instead.
- **Periods**: open → soft-closed (adjustments only) → closed → locked. Closing checks the close checklist; reopening
  needs a reason and a second approver (`finance.period_reopen`).
- **Approvals** (central engine): manual journals, vendor bills, payments / payment runs, settlements, credit notes,
  budgets, partner commercial terms, period reopen. Preparers can't release their own payments or settlements.
- **Partner settlements**: unsettled sales and refunds (with the refund responsibility from the agreement) and
  adjustments → net payable per partner → approval → payment (Dr partner payable / Cr bank) → bank reconciliation.
  Partner statements reconcile opening + movements to closing.
- **AP / AR**: invoices, vendor bills (duplicate supplier-invoice detection, three-way match hook for Procurement),
  receipts, outgoing payments with duplicate-payment detection, payment runs, aging.
- **Budgets**: budget vs actual (posted ledger) vs committed (`BudgetCommitment`, reserved by Procurement) vs
  forecast (clearly labelled estimate). `services.check_budget()` / `reserve()` / `consume()` / `release()` are the
  integration points.
- **Also**: expense claims with explained policy checks, fixed assets with straight-line depreciation, bank accounts
  (numbers encrypted, masked, reveal audited, changes announced), statement import and matching, gateway exception
  detection, disputes, versioned tax rules (templates — review with a tax professional), reports (TB, P&L, balance sheet,
  cash flow, GL, aging, tax, cash position, forecast, platform), controls page.
- **Scope**: entity-wide figures (P&L, platform, settlements, banking) need organization-wide finance access; regional
  finance users see their region's documents. Money leaves the API as exact strings, never floats.
- Job: `python manage.py os_finance_jobs` every 15 minutes (brings captured / refunded payments into the ledger,
  detects gateway exceptions).

## Procurement (module 5)

`backend/apps/procurement/` (API `/api/v1/os/procurement/*`), UI at `/procurement`. Procurement owns how Click buys:
need → purchase request → budget check → approval → RFQ / RFP / RFI → quotes → evaluation and negotiation → award →
purchase order → goods / service receipt → supplier invoice (a Finance vendor bill) → three-way match → payment
(Finance). Every document links back to the one before it (`traceability` on the request drawer).

- **Suppliers are not partners.** One supplier master (`SUP-`) with onboarding, verification checks (legal name, tax
  registration, bank account are required before onboarding can be submitted), risk factors, preference
  (preferred / approved / conditional / restricted / blocked, permission-controlled and audited) and measured
  scorecards (blank until there is data). A marketplace partner is a supplier only when the relationship says so.
  Possible duplicates (name, GSTIN, PAN, bank) are shown for review and never merged automatically.
- **Bank detail changes** are a fraud route: requested with the evidence of independent verification, approved by
  someone else (`procurement.supplier_bank`), Finance alerted. Nothing changes before approval.
- **Requests**: templates, budget check against Finance (`check_budget` → `reserve`), emergency limit, single-source
  justification, budget-override reason. Approval via `procurement.request` (manager → finance ≥ 1,00,000 →
  executive ≥ 10,00,000).
- **Sourcing**: competitive quotes required above the policy threshold (default 1,00,000, minimum 3 quotes); awarding
  with fewer needs a reason and raises a `no_competitive_quotes` exception. Weighted scoring plus TCO; evaluators with
  a declared conflict for that supplier cannot score it. Negotiation creates a new quote revision — the original is
  preserved. **Savings are counted once, at award, before tax** (GST is recoverable input credit).
- **Orders**: approval (`procurement.order`), versioned amendments (`procurement.amendment`), the budget commitment
  moves from the request to the order. Blocked or unapproved suppliers can't be ordered from (configurable).
- **Receiving**: the buyer can't receive their own order; over-receipt is blocked; rejected quantities go to quality;
  CAPEX receipts create a draft fixed asset in Finance. Click-owned inventory is marked pending until the Inventory
  module exists.
- **Invoice**: recorded from the order as a Finance vendor bill (the quoted GST rate resolves to the active tax rule);
  the match (quantity received, price, tax, tolerance) runs through `finance.services.MATCHERS["procurement.order"]`.
  A bill with a match exception can't be submitted.
- **Controls**: exceptions (split purchases, duplicate suppliers, maverick spend, concentration, emergency, single
  source) are flags for review, never accusations. Conflict-of-interest declarations, policies and ethics pages,
  contracts with 90 / 60 / 30-day renewal alerts and renewal decisions, recurring purchases.
- **Analytics** (organization-wide only): committed vs actual vs managed vs unmanaged spend, by supplier / category /
  department / location / month / CAPEX-OPEX, concentration, cycle times, savings detail, CSV export.
- Job: `python manage.py os_procurement_jobs` daily (recurring purchase drafts a week ahead, exception detection).
  Contract expiry (90 / 60 / 30 / 7 days) is raised by the central alert detectors.
- Not yet: GRNI (goods received not invoiced) accrual at period end, and supplier self-service portal.

## Inventory & Warehouse (module 6)

`backend/apps/inventory/` (API `/api/v1/os/inventory/*`), UI at `/inventory`. Inventory is the source of truth for
physical stock: what item, where, whose, in what state and how it got there.

- **Ownership is explicit.** Every quantity belongs to a `StockOwner`: Click, a partner, a consignor or a third party.
  Only Click-owned stock carries value or posts to Finance. Marketplace products stay in the catalog with the
  partner's own stock figure and are shown read-only as partner-owned (`/inventory/partner-stock`) — never Click
  inventory. Warehouses record ownership (Click-owned / leased / partner / 3PL) and operator separately.
- **One ledger.** Balances (item × location × owner × batch × state) change only through `stock.move()`, which writes
  an immutable `StockMove`, locks the rows it touches, refuses negative stock, and is idempotent per key (repeated
  scans and retries never move stock twice). States: available, inspection, quarantine, damaged, expired, blocked,
  returned, in transit, missing. **Available = on hand (available) − active reservations.**
- **Items** link to the central catalog (product / variant) instead of copying it; operational items (packaging,
  spares, consumables) have their own SKU. Batch, expiry (FEFO) and serial control; duplicate serials are refused;
  whole-unit UOMs refuse fractions; unit conversions keep history.
- **Receiving:** Procurement goods receipts arrive through `procurement.services.INVENTORY_RECEIVERS` (purchase
  request and order lines now carry a soft `sku`). Lines without a mapped SKU, batch, expiry or serials wait — nothing
  is posted until they're complete. Put-away suggests a location (consolidate, temperature, hazardous rules);
  choosing another needs a reason.
- **Fulfillment:** reserve → pick (FEFO / FIFO, scan-checked location and item) → pack → dispatch. Never oversold
  (partial reservation = backorder). Orders sync only for stores mapped to Click-held stock (`StoreFulfillment`);
  marketplace partners keep fulfilling their own orders. COGS posts only for Click-owned goods sold to a customer.
  `operations.DISPATCH_LISTENERS` lets Supply Chain follow goods out of the warehouse.
- **Transfers:** approval above the policy value → reserved at source → shipped into the destination's transit area
  (not available anywhere) → received to the dock with put-away tasks; shortages become "missing" + exception.
- **Control:** blind cycle counts (recount above the variance threshold; the counter can't approve), adjustments with
  reason codes and evidence (approval by value / quantity, always for non-Click stock), quarantine / damage / expiry
  cases with decisions (release, supplier return, repair, rework, dispose, write-off — the last two approved).
  Expired stock leaves "available" automatically and can never be released to sale. Returns land as "awaiting
  inspection". Opening balances and ownership changes are approved (Inventory + Finance).
- **Finance:** losses (shrinkage, damage, expiry, write-off) → `inventory_loss` (new account 5450); count surpluses
  reverse it; COGS for Click-owned sales. Receipts are valued by Finance from the supplier bill. Valuation (moving
  weighted average, Click-owned only) reconciles to the ledger's inventory account on `/inventory/valuation`.
- **Planning & analytics:** reorder rules per item / warehouse, replenishment suggestions (purchase request through
  Procurement approval, or a transfer from spare stock — never automatic), forecasts labelled as estimates, ABC,
  aging, slow / dead stock, turnover, stock accuracy, shrinkage, utilization — formulas shown in the UI.
- **Scope:** warehouse access follows the branch / region the warehouse belongs to (branch-scoped warehouse roles).
  Values only with `inventory.valuation.view`. Operator screen (`/inventory/operator`) is scan-first for staff.
- Job: `python manage.py os_inventory_jobs` daily (expire batches, sync Click-held store orders, ABC, exceptions).

## Supply Chain & Logistics (module 7)

`backend/apps/supplychain/` (API `/api/v1/os/supply-chain/*`), UI at `/supply-chain`. The orchestration layer for
movement; Procurement (POs), Inventory (stock), Orders, partners and Finance stay the sources of truth.

- **Nothing is assumed.** Every shipment records the goods owner, who moves it (operator) and the carrier
  separately. Click is never assumed to own the goods or to be the carrier; a driver can be an employee, a
  contractor, a partner or a carrier's worker; a carrier is linked to a Procurement supplier when Click buys the
  service and to the partners app when it is a partner network.
- **Network:** nodes reference Inventory warehouses, suppliers and partners (never copies), with owner, operator and
  capacity. Lanes show open flows.
- **Shipments** (`SHP-`) are created from Inventory dispatches and transfers (`inventory.operations.DISPATCH_LISTENERS`),
  from approved purchase orders (inbound — goods stay the supplier's until delivered) and supplier ASNs, or manually.
  Status changes follow a fixed flow; tracking events are immutable and idempotent per event id (scans, retries and
  carrier webhooks at `POST /supply-chain/events`). Outbound delivery happens only through a delivery attempt with
  proof (OTP — sent to the customer for order shipments — signature or photo per service level and value). Failed
  deliveries need a structured reason and a next step (reattempt with an attempt limit, return to origin, cancel);
  reattempts reuse the same shipment.
- **ETA:** every change is recorded with a reason and flagged when it is an estimate; slips beyond the policy raise an
  exception. No live GPS, traffic or routing intelligence is claimed — positions come from recorded events only.
  Sensor readings (temperature / GPS) are accepted only from an integration.
- **Routes** with stops, vehicle (capacity checked) and driver type; planner-entered distance.
- **Cost:** rate cards (base, per km / kg / package, minimum, fuel surcharge) give labelled estimates; actual and
  invoice costs are recorded per shipment with who pays. A carrier invoice is checked against recorded costs,
  approved (`supply_chain.freight`) and becomes a draft vendor bill in Finance (new account 6450, freight).
- **Exceptions & risk:** SLA breach, supplier late, missing tracking, ETA slip, repeated failed delivery, damage /
  loss, temperature, vehicle compliance and Inventory's stockout risk. The responsible party is set by a person from
  evidence — never blamed automatically. Risk register (probability × impact) with detected suggestions (carrier
  dependency, single-source items, warehouse near capacity, carrier insurance expiry).
- **Planning:** supply plan (actual demand vs estimate, available, inbound, safety stock → gap and recommended
  source); scenarios (demand change, supplier unavailable, warehouse capacity, cost change, carrier failure) are
  labelled simulations. People act through Inventory replenishment / Procurement — nothing is bought automatically.
- **KPIs** with formulas: on-time, OTIF, first-attempt success, failed delivery rate, supplier on-time and fill
  rate, delivery time, ETA variance, SLA breach rate, cost per shipment, return rate, perfect order.
- **Scope:** shipments follow the origin node's branch / region; customer addresses are masked for people without
  delivery access. Mobile delivery screen at `/supply-chain/mobile`.
- Job: `python manage.py os_supply_chain_jobs` every 15 minutes (sync with POs / transfers / dispatches, exception
  and risk detection).

## Partners & Suppliers (module 8)

`backend/apps/relationships/` (API `/api/v1/os/partners/*`), UI at `/partners`. It extends the existing `partners`
permission module (existing `partners.partner.*`, `partners.verification.*`, `partners.commission.*` codes keep working).

- **One organization, many explicit relationships.** `ExternalOrganization` (`ORG-`) is the legal entity; each
  `Relationship` (`REL-`) is one kind of relationship and points at the record that already runs it — the partner app's
  `Partner`, Procurement's `Supplier` or Supply Chain's `Carrier`. A partner relationship can't point at a supplier record
  and vice versa; the same organization can hold both, independently. Existing partners, suppliers and carriers are
  linked with `link_existing` (settings button / nightly job). Possible duplicate organizations (name, GSTIN, PAN,
  registration, phone, email, domain) are shown for review and never merged automatically.
- **Onboarding** from configurable templates (restaurant, partner, supplier, carrier); **verification** checks are
  recorded by a person with the evidence (provider results only from a real integration — none is invented);
  **compliance rules** (by kind, country, category, risk) decide which checks and documents are required; documents
  live in the central store, are verified by someone other than the uploader, and expire with 90 / 60 / 30 / 7-day
  alerts (not every document expires). Activation needs a complete case and approval by someone else
  (`partners.activation`); it moves the partner (through the partner app's own status rules), the supplier or the carrier.
- **Lifecycle:** suspend, restrict (no new orders / POs, blocked cities), investigate, reinstate (needs closed corrective
  actions), terminate (starts the offboarding checklist), expand — requested with reason and effective date, approved
  by someone else (`partners.lifecycle`), applied to the operational record and kept forever. `core.restrictions_for()`
  is the integration point for order intake and purchasing.
- **Risk** assessments are explainable (each factor has a level, reason and data source) and trigger review, not
  punishment. **Anomaly flags** (duplicate organizations / bank accounts, commission or price jumps, order spikes,
  cancellations, repeated complaints) start an investigation and never declare fraud.
- **Performance:** configurable scorecard weights; scores come from recorded data (orders, Finance breakdowns, goods
  receipts, tracking, documents) and are blank when there is no data. SLAs (approved via `partners.commercial`), breaches,
  corrective actions (issue → investigation → root cause → action → verification → closure; someone other than the
  owner closes) and disputes (Finance owns money effects). Customer complaints are read from Customer Support.
- **Commercial:** partner commission and settlement stay in Finance (`PartnerAgreement`); supplier terms (payment,
  credit, lead time, MOQ, delivery, discounts, rebates) are approved by commercial + Finance, then update the supplier
  for Procurement. Bank details stay with the partner app's payout approval and Procurement's bank-change approval.
- **Supplier portal** (`/partners/portal`): an external account (Identity & Access) linked through `ExternalUser` sees
  only its own organization's purchase orders, documents and performance, and can confirm or propose changes to its
  own POs (changes go back to Procurement). Partner app users remain `PartnerMembership` in the partner app.
- **Linked records:** `/organizations/<id>/graph` lists each relationship with the orders, settlements, marketplace
  transactions, purchase orders and shipments it runs. Each block is read from its own module and shown only with that
  module's view permission.
- **Controlled import:** organizations CSV (`legal_name` required, any organization field). A dry run comes first and
  writes nothing. Rows are validated like the form; possible duplicates are listed and skipped, never merged. The import is audited.
- Active relationships missing a document their compliance rules require are listed on Compliance and raise an alert.
- Job: `python manage.py os_relationship_jobs` daily (link new records, expire documents, refresh scorecards, detect
  anomalies).

## Sales & Commerce (module 9)

`backend/apps/sales/` (API `/api/v1/os/sales/*`), UI at `/sales`. It is the commercial layer only. **Transaction value ≠ partner
earnings ≠ Click revenue ≠ commission ≠ fees ≠ profit** — each is its own number, and Click is not automatically the seller,
supplier, inventory owner or fulfiller.

- **Reuse, no copies:**
  - Business customers are the Partners & Suppliers `ExternalOrganization`, with a Sales `Account` holding the commercial
    profile (credit limit, payment terms, purchase limit, territory, owner, buying roles of its contacts).
  - App customers are `customers.CustomerProfile`; consumer orders stay `orders.Order`.
  - Products come by SKU from Inventory / Catalog.
  - Money comes from Finance (`TransactionBreakdown`, `PartnerAgreement`, invoices).
- **Leads → opportunities:**
  - Leads carry an owner, a source and an explainable score (each point has a reason). Possible duplicate leads are flagged.
  - Converting a business lead links it to an existing organization if one matches, otherwise creates one. It also creates the account.
  - Pipeline stages are configurable; stage history is kept, and losing a deal needs a reason.
  - Board and list views; weighted value is labelled as a forecast.
- **Pricing & quotes:**
  - Price rules (customer, business, volume, channel, location, time, contract…) are effective-dated and prioritised.
    They apply only after someone other than their author approves them (`sales.pricing`).
  - Taxes come from Finance tax rules.
  - Quotes are versioned. A discount above the auto-approval threshold (Settings, default 10%) goes to `sales.quote`;
    the amount is the discount value and the owner can't approve their own.
  - Every quote records the commercial model, the seller of record, the fulfiller and who funds the discount.
- **Sales orders:**
  - From an accepted quote or entered directly.
  - Confirming runs a credit check: Finance receivables + this order against the credit limit, plus the purchase limit and
    account status. A failed check puts the order on hold.
  - When Click sells its own stock, confirming creates an Inventory fulfillment (reservation; Inventory and Supply Chain
    pick, pack and ship). When a partner sells, the partner fulfils and no Click stock moves.
  - Finance raises the customer invoice only when Click is the seller of record. A partner-sold order is not invoiced by
    Click; its commission reaches Finance through the agreement.
  - Cancelling releases an unstarted reservation.
- **Promotions & discounts:** every promotion states who funds it (Click / partner / shared with Click's % / sponsor /
  supplier). The approval amount (`sales.promotion`) is Click's share of the budget. Partner offers (`StoreOffer`) are
  shown, not copied.
- **Marketplace:** GTV, partner earnings, commission, platform fees, Click revenue, tax, gateway cost, Click-funded and
  partner-funded discounts, Click net and the amount owed to partners, by commercial model and by partner. All of it
  comes from Finance. The commission simulator uses the agreement in force (illustrative; Finance posts the real one).
- **After-sales:** cancellation / return / refund / goodwill requests can't exceed the order total. Who bears the cost
  comes from the agreement in force. Requests are approved by someone else (`sales.refund`; Finance joins above
  ₹25,000), executed by Finance, then completed with the Finance reference by someone other than the requester.
- **Subscriptions** (plans, trial, pause / resume / renew / cancel with history), **targets** (actuals from Sales;
  GTV / Click revenue targets are organization-wide), **territories**, **forecast**, **analytics**, **commercial-risk
  flags** (patterns, never findings), search, AI tools (deals at risk, leads to contact, marketplace economics, discount
  leakage) and alerts.
- Job: `python manage.py os_sales_jobs` daily (expire quotes, start / end promotions, detect risk patterns).

## Customer / CRM (module 10)

`backend/apps/crm/` (API `/api/v1/os/crm/*`), UI at `/crm` — the relationship layer. It never duplicates identity, orders,
bookings, payments, support tickets, sales records or money.

- **Customer 360** reads each record from the module that owns it: orders, returns, rides and bookings, payments, reward
  points, reviews, support tickets (support access only), subscriptions and sales. Each block is shown only with the
  right permission; missing access shows "not available", never a number.
- **Contacts are masked** unless the viewer has `crm.contact_info.view` (sensitive). Reveals are audited.
  Exports need `crm.customer.export`, are capped (Settings) and audited, with contacts masked for most roles.
- **Health & lifecycle:** each point of the 0–100 score has a factor, a reason and a data source (recency, frequency,
  breadth, support, cancellations / returns, ratings). The score is blank when there is no data. Lifecycle stages:
  prospect, new, active, loyal, at risk, churned, reactivated. Thresholds are configurable; scores are recomputed
  nightly or on demand.
- **Segments:**
  - Static segments are hand-picked.
  - Dynamic segments use a whitelist of fields (orders, lifetime spend, days since last order, lifecycle, health, city,
    language, subscription, marketing consent) evaluated in the database.
  - Using a segment for marketing needs consent.
- **Consent** is append-only per purpose (the latest record wins, with evidence). **Privacy requests** (`PRV-`) are tracked
  to their deadline. The owning modules carry them out; a deletion is completed by someone other than the person who
  received it.
- **Duplicates** (same phone; same name + city) are reviewed by a person. Merging needs approval (`crm.merge`) and only
  creates a reversible link: CRM shows the secondary profile under the primary, and identities, orders and payments are
  never rewritten.
- **Retention & win-back** cases come from the at-risk and churned lists; offers are approved Sales promotions.
  **Feedback / VoC** covers NPS, CSAT and other channels plus app ratings, and a complaint can open a Customer Support
  ticket. Business accounts get interactions and **account plans** (objectives, stakeholders, risks, renewal, review).
- **Follow-ups & notes:** follow-up tasks (reviews, renewals, risk reviews, service recovery, onboarding) on `/crm/tasks`.
  Notes are normal or confidential; confidential notes are seen only by their author and people with `crm.note_confidential.view`.
- **Owners & status:** relationship owners (primary / backup / sales / success / support) keep their history. The relationship
  status (active / inactive / suspended / restricted / deactivated) is separate from the login and changes only with a reason.
- Customer types are derived from records. Five health bands with a versioned score definition; onboarding progress and
  experience-friction analytics.
- Job: `python manage.py os_crm_jobs` daily (health, duplicates, dynamic segments).

## Locations & Branches

`backend/apps/locations/` (API `/api/v1/os/locations/*`), UI at `/locations`. It is the place master: where Click operates,
what exists at each place, who is responsible, what can happen there and its status.

- **Location ≠ branch.** A `Location` (`LOC-HYD-…`) is a physical place: structured address, coordinates, time zone,
  configurable type, capabilities, capacity and coverage. A `Branch` (`BR-HYD-…`) is a business unit operating at a
  location. Its organizational identity is the existing `OrgUnit` (one record, not a copy). A location can exist without a branch.
- **Ownership is explicit:** Click-owned / leased / operated, partner-owned / operated (the partner is named), third
  party, shared, temporary, public. A partner place is not a Click branch.
- **Linked, not copied:** warehouses (Inventory), supply nodes (Supply Chain), partner sites (Partners & Suppliers) and
  stores keep their own records and are linked to the place (`link_existing`). Stock, bins and shipments are never stored here.
- **Hierarchies:** the geographic hierarchy (`GeoArea`: country → state → district → city → area, with PIN prefixes for
  validation) is separate from the organizational one (`OrgUnit`).
- **Lifecycle through approval** (someone other than the requester): new location, branch proposal (network + Finance
  review), launch, temporary closure, reopening, permanent closure, relocation, consolidation, and address / ownership /
  coverage / status changes.
  - Every change is versioned in the timeline with old and new values; nothing is deleted.
  - Relocation keeps the old site, and consolidation keeps both branch identities.
- **Readiness:**
  - A launch needs a complete readiness checklist (physical, technology, operations, commercial, inventory, compliance,
    customer). Required items need evidence, and each item names the module that owns the action.
  - A manager must be assigned, and services and hours configured.
  - Permanent closure starts a closing checklist with an impact analysis (services, stock, fulfillments, shipments,
    employees, POs, orders, partners, leases, alternatives).
- **Serviceability:** a service is exposed only if every check passes:
  - the location is active and the service is enabled and in its date range
  - it is within the operating hours that apply (special / seasonal / standard, with holidays)
  - no blackout applies and the branch is open
  - required compliance is valid, the partner is active and the area is covered
- **Managers** are role assignments with history: primary, acting (must end, so it expires automatically) and backup.
  HR stays the employee record.
- **Compliance:** licences, permits, inspections, insurance and leases with expiry alerts; reviewed by someone other than
  the recorder. Leases / property / safety details need `locations.security.view`.
- **Duplicates & data quality:** duplicates are detected by address, coordinates, name and phone. A merge archives the
  duplicate and points it at the kept record. Quality checks cover bad PINs, missing coordinates or units, active places
  with no hours, closed places with live assignments, services enabled at inactive places and expired temporary sites.
- Network tree, coordinate map, service × city coverage with gaps and concentration, analytics, search, AI tools and alerts.
- Job: `python manage.py os_location_jobs` daily.

## Marketing (module 11)

`backend/apps/marketing/` (API `/api/v1/os/marketing/*`), UI at `/marketing`. It is the demand-generation and engagement
layer. Marketing reuses existing records and does not copy them:

| What | Comes from |
|---|---|
| Customers and consent | CRM |
| Segment rules | CRM's whitelisted fields |
| Offers, coupons and pricing | Sales promotions |
| Leads | Sales |
| Sponsored placements and the auction | `discover.AdCampaign` / `AdEvent` |
| Referral and rewards ledgers | Their own apps |
| Customer messages | The customer notification service (muted categories, WhatsApp opt-in) |
| Money | Finance |

- **Plans & programmes** (`MKP-`, approved) group **campaigns** (`CMP-`).
  - A campaign has a structured brief, audience, channels, an optional approved Sales offer, partner co-funding
    (Click + partner must add up to the budget), tracking (UTM), content and KPIs.
  - Submitting needs a complete brief and message, approved creative and an approved offer. Approval
    (`marketing.campaign`) is by someone other than the creator; Finance joins above ₹1 lakh.
  - Material changes after approval send the campaign back for a new approval.
  - Launch is a separate permission. Any authorised administrator can **emergency-stop** a campaign: it pauses the
    campaign and its journeys, and a restart needs a new approval.
- **Audiences** (`AUD-`) combine a CRM segment and nested AND / OR / NOT rules on CRM's fields, minus suppressions
  (purchased / subscribed / contacted recently, open complaint, internal / test, restricted relationship). Only counts
  and per-channel reachability are shown, never customer lists.
- **Every send** goes through one path, and each attempt is logged with its reason:
  1. Consent: email, SMS and WhatsApp need a recorded grant; push and in-app need no withdrawal.
  2. CRM relationship status.
  3. Weekly frequency cap.
  4. Quiet hours.
  5. Channel provider: a channel without one is recorded as *not sent*, never faked.
  - Unique keys stop duplicate sends from repeated events.
- **Content & brand:** draft → internal review → brand review → legal (when flagged) → approved → published. Reviewers
  aren't the author, and expired usage rights can't be published.
- **Journeys:** triggers (registered, first order, order completed, inactive N days, cart abandoned, subscription
  expiring …), then waits / conditions / messages / goal. They are linked to an approved campaign and run once per
  person; the job is `os_marketing_jobs`.
- **A/B tests** use deterministic variant assignment and an indicative significance (two-proportion z-test with the
  sample size). Deploying a winner needs approval.
- **Sponsored placements:** advertisers' ads are reviewed here for policy and quality. Ranking, the auction and the
  "Sponsored" label stay in Discover.
- **Lead forms** create Sales leads (Sales owns progression) attributed to the campaign. Affiliates and influencers
  carry tracking codes (contracts stay in Legal, payouts in Finance). Marketing events are tracked.
- **Attribution:** first / last / linear / position / time-decay models on order transaction value. It is labelled
  everywhere as analytical — not Finance revenue — alongside CAC, ROAS, the funnel and suppression reasons.
- **Abuse flags** (referral bursts, repeated campaign leads, click bursts, spend spikes) open an investigation, never an accusation.
- Job: `python manage.py os_marketing_jobs` (journeys, conversions, abuse, ending finished campaigns).

## Operations (module 12)

`backend/apps/operations/` (API `/api/v1/os/operations/*`), UI at `/operations`. It is the execution and control layer:
what needs to happen, where, when, by whom, with what capacity, by which process — and whether it is happening correctly.
People, partners, places, stock, shipments, orders, money and support cases stay in their modules and are referenced.

- **Work** (`OPS-`): tasks, work orders, service operations, field assignments, site visits and inspections.
  - Work moves through controlled statuses: ready → assigned → accepted → in progress → blocked / pending review →
    completed / failed / cancelled. Dependencies block the start.
  - Required checklist items (from templates) and their evidence (photo / signature / note) must be done before completion.
  - Work orders and inspections need a review by someone other than the doer.
  - Evidence is append-only and hash-chained, so changes are detectable.
  - Only approved, in-date SOP versions can be used. Work records the process version it ran under.
- **Assignment** to an employee, team or partner:
  - Double-booking a person is blocked unless explicitly overridden.
  - A partner is not an employee: no user or permissions come with an assignment.
  - Partner capacity is never counted as employee capacity.
- **SLA & escalation:** SLA rules by work type / priority. The sweep (`os_operations_jobs`) marks work at risk / breached,
  raises an SLA-breach exception and escalates through configurable levels (owner → manager → director, by notification only).
- **Incidents** (`INC-`): logged → classified → assigned → investigating → contained → resolved → verified → closed → reviewed.
  - Each incident has a timeline, a commander and recorded impact.
  - Critical / high incidents are verified and closed by an independent reviewer.
  - They also need a root cause (5 whys / fishbone / Pareto) and a corrective or preventive action before review.
- **Exceptions** (`EXC-`) — late work, missing resources, failed checklists, quality failures, SLA breaches — are not incidents.
  The resolution of a critical / high exception is approved by someone else. **Corrective / preventive actions** (`OCA-`)
  need evidence and are verified by someone other than their owner.
- **Processes & SOPs** are versioned. A new version (with a change reason) takes effect only after approval and retires the old one.
- **Capacity** per location / service / day: available, reserved, used, expected demand, utilization, shortage / under-use.
- **Plans** (`PLAN-`): daily to seasonal, launch, event and emergency / continuity plans.
  - Launch and emergency plans carry a readiness list per owning module.
  - Go-live needs every area ready, and plans are approved before execution.
- **Continuous improvement** (`IMP-`): from idea to approval, implementation and result, with expected vs realised benefit.
- **Control tower:**
  - Combines operations, inventory fulfillment, shipments, support, stale orders and locations. Each block comes from
    its source module and is shown only with access to it.
  - It is labelled with its freshness (not real-time).
- **KPIs** are configured from a fixed formula list (SLA compliance, first-time-right, completion rate, cycle time,
  incidents, exceptions, overdue actions), with bottleneck analysis, search, AI tools and alerts.
- Job: `python manage.py os_operations_jobs` every few minutes (SLA sweep and escalation).

## Projects & Work Management (module 14)

`backend/apps/projects/` (API `/api/v1/os/projects/*`), UI at `/projects`. Strategy to delivery: objectives (`OBJ-`) →
initiatives (`INI-`) → portfolios (`PF-`) and programs (`PG-`) → projects (`PRJ-`) → work. People, money, purchases, stock,
locations and operations stay in their modules; projects link to them and never copy them.

- **Registers** come from the shared register framework (`apps/access/registers.py`, UI `components/Register.tsx`):
  - Each module declares its fields, columns, status flow, permissions, scope and guards once.
  - Lists, forms, history, CSV export (audited) and status actions are generated from that declaration.
  - Every read is scope-filtered, so changing an id in the URL never reveals a record. Fields can be marked `sensitive`
    (for example budgets): they are hidden from forms, details and edits for people without the permission.
- **Visibility:** a person sees a project through their `projects.project.view` scope (unit / manager) **or** by being
  its manager, sponsor, business owner or a team member.
  - Confidential projects are visible only to members and holders of `projects.confidential.view`.
  - External collaborators (partner / vendor accounts with the `external` team role) see only tasks marked as shared.
    They never see budgets, health, gates, internal notes or risks.
- **Proposal & approval:**
  - Submission is blocked until the proposal is complete: owner, sponsor, business owner, problem, objective, scope,
    success criteria, dates and budget (or "not applicable").
  - The prioritization score is a weighted, explainable suggestion. An authorized person sets the priority.
  - Approval goes through the central engine. `projects.proposal` has a business level, a Finance level at or above
    the review threshold (setting, kept in step with the level) and a PMO level. Unbudgeted proposals use
    `projects.proposal_nobudget`, which has no Finance level.
  - Approval creates baseline v1 and passes gates 1–2.
- **Baselines & change control:**
  - Baselines are versioned and never overwritten.
  - After the baseline, scope, dates and budget can't be edited directly. They change only through a change request
    (`CR-`): submitted → assessing (impact on scope / schedule / budget / resources / risk / customer) → approval →
    implemented. Implementation updates the plan and creates a new baseline version.
  - Work added after the baseline without a change request counts as scope creep in health.
- **Work:** phases, workstreams, deliverables, milestones (`MLS-`), tasks (`TSK-`) and more.
  - Dependencies are FS / SS / FF / SF with lag. Loops are rejected, and an unfinished predecessor blocks completion.
  - The critical path is calculated with float, and late critical work reports its knock-on impact.
  - Deliverables have measurable acceptance criteria. The producer submits; someone else reviews each criterion and accepts.
  - Requirements (`PRQ-`) trace business → functional → deliverable → test → acceptance.
- **RAID:** risks (`PRK-`, probability × impact). A score of 15 or more is escalated to the sponsor, and a risk that
  occurs becomes a linked issue (`ISS-`). Issue resolution is verified by someone other than the owner. The register
  also holds decisions (`DEC-`, who / why / alternatives) and assumptions & constraints.
- **Stage gates** (6) need every required item done *with evidence*, in order, and are approved through `projects.gate`.
- **Health** is calculated for schedule, budget, scope, resources and risk. Each dimension has the reason behind it,
  and a dimension with no data shows "unknown", never green. The manager's own RAG is kept next to it.
  - Status reports snapshot the calculated health at submission.
  - Budget figures in health are hidden without `projects.budget.view`.
- **Financials:** actual cost comes from posted Finance journal lines on the project's cost center. Earned value
  (CPI / SPI) is shown only when there is enough data.
- **Resources & time:**
  - Resource requests are approved by someone other than the requester. Fulfilment adds the person to the team.
  - Capacity compares assignments with weekly capacity minus approved HR leave. Skill search uses HR skills only.
  - Project time is logged only by members, never in the future and at most 24 h a day. It is approved by the project
    manager or the person's manager, never by the person themselves. It is not payroll.
- **Closure:** the checklist covers accepted deliverables, open tasks, risks, issues (resolved or transferred), lessons,
  benefits owner, operational handover and customer acceptance. Closure, like cancellation, is approved through
  `projects.closure`. Benefits are measured after delivery and confirmed by the benefits owner.
- **Templates** (branch launch, software delivery, partner onboarding, process improvement, compliance) create a
  draft with phases, dated tasks and standard risks. Editing a template creates a new version. Cloning copies
  structure only: no comments, actuals, time or status.
- **Roles:** PMO Director, Project Manager, Project Contributor, External Project Collaborator, Project Finance
  Controller and Portfolio Analyst.
- **Search, AI, alerts and documents:**
  - Search covers projects and work; AI tools cover health, overdue work, capacity and pending changes.
  - Alerts fire for red projects, high risks and late milestones.
  - Project and task documents follow project visibility.
- Job: `python manage.py os_project_jobs` daily. It recalculates health, sends deadline reminders, escalates work
  3+ days overdue to the manager and warns on new red health. Each rule can be switched off in settings, and
  none of them approves or changes plans.
- Dev personas: Kavya Reddy (PMO Director), Nikhil Jain (Project Manager), Tara Singh (Contributor), Anita Desai
  (Project Finance). The seed adds 12 projects in different states, labelled `[DEV DATA]`.

## Legal & Contracts (module 15)

`backend/apps/legal/` (API `/api/v1/os/legal/*`), UI at `/legal`. The legal source of truth for agreements, matters
and obligations. Counterparties come from the organization master (Partners & Suppliers); commercial terms stay in
Procurement, Sales and Partners; Legal links to them and never copies them. Nothing in the module is legal advice:
risk scores and AI summaries organise records and dates, and Legal confirms every classification.

- **Requests** (`LRQ-`): one front door for every employee (`legal.request.create`, own scope). Requesters see only
  their own; Legal triages, assigns, asks for information and resolves with a recorded outcome. The requester closes.
- **Contracts** (`CTR-`): type, Click legal entity, counterparty, owners (contract manager, business owner, legal
  owner), dates, renewal type and notice period, value (reference, hidden without `legal.contract.edit`), governing
  law, liability cap, personal data and confidentiality (internal / confidential / highly confidential / privileged).
  - **Visibility:** scope (unit / owner) **or** involvement (owner, business owner, legal owner, requester, drafter).
    Confidential classes need `legal.confidential.view`; privileged needs `legal.privileged.view` or involvement.
    The same filter is used by lists, details, search, export, AI, alerts and documents — changing an id never helps.
  - **Versions** (draft, internal redline, counterparty markup, final, executed) are kept with a SHA-256 fingerprint
    and a diff against the previous version.
  - **Review:** the contract type's checklist must be completed. Risk is an explainable score (value, non-standard
    clauses, personal data, foreign law, auto-renewal, long notice, counterparty risk from Partners & Suppliers,
    duration, missing liability cap). Medium and above need Legal's confirmation. Negotiation points must be closed.
  - **Sign-off:** one approval request per required sign-off, all through the central engine; every one must approve.
    Legal and business always; Finance at or above `finance_signoff_from` (₹10 lakh); privacy when personal data is
    processed; executive at or above `executive_signoff_from` (₹1 crore) or critical risk; plus the contract type's own.
    A rejection or change request sends the contract back and withdraws the open sign-offs.
  - **Segregation of duties:** from `strict_sod_from_risk` (high), the requester and drafter can't approve any
    sign-off (the engine's `sod_exclude`) and can't sign for Click.
  - **Signature:** Click signatories (`legal.signatories`) need current authority for the entity, value, contract type
    and dates. The counterparty signature is recorded by the contract manager with an evidence reference. Signing
    happens in an e-signature tool or on paper; Click records who signed which version.
  - **Execution** checks every sign-off, both parties' signatures on the current final version and the signatories'
    authority, then locks the executed copy. The detail screen shows whether it is still intact.
  - **Amendments, addenda and renewals** are new contracts linked to the parent; the original is never edited. An
    executed renewal supersedes its parent.
  - **Termination** needs a type, reason and effective date and goes through `legal.termination`. On approval,
    obligations that don't survive termination are cancelled.
- **Renewals:** notice deadline = end date − notice days. Reminders go out at the configured days before it. The
  system never renews, gives notice or terminates by itself; the decision (renew / renegotiate / do not renew) is
  recorded on the contract.
- **Obligations** (`OBL-`): owner, reviewer, frequency, due and notice dates, evidence. The owner attaches evidence;
  someone else completes it. Completing a recurring obligation creates the next one. The daily job marks due and
  overdue and escalates (manager → legal owner → business owner). A breach opens a contract matter.
- **Matters** (`MAT-`): disputes, litigation, claims, regulatory, IP, privacy, employment and advisory, with
  deadlines, notices and communications, counsel and spend references. Privileged matters are visible to the team.
- **Legal holds** (`HLD-`): records in scope can't be cancelled, archived or have documents archived until the hold
  is released with a reason. Custodians are notified.
- **External counsel:** firms from the organization master; engagements (`ENG-`) need a conflict check and approval
  (`legal.engagement`).
- **Library:** clauses (`CLS-`) with fallback positions and templates (`TPL-`); only General Counsel approves.
  Contract types define sign-offs, checklist, default notice and allowed termination types.
- **IP & registrations** (`IP-`): trademarks, copyrights, patents, domains and licences with renewal dates.
- **Roles:** General Counsel, Legal Counsel, Contract Manager, Contract Business / Finance / Privacy approvers, Legal
  Requester and Legal Operations Analyst. Executives get the approve permissions automatically.
- **Search, AI, alerts and documents:** search covers contracts and matters; AI answers renewals, obligations and a
  contract summary (always labelled "not legal advice"); alerts fire for overdue obligations, notice deadlines and
  missed legal deadlines (privileged records are excluded); contract, matter and obligation documents follow the
  record's visibility, and held records can't be archived.
- Job: `python manage.py os_legal_jobs` daily — status by date, renewal reminders, obligation due / overdue and
  escalation, deadline reminders.
- Dev personas: Rehana Mirza (General Counsel), Aman Verma (Legal Counsel); Tanvi Joshi gets Contract Manager, Priya
  Menon the Finance sign-off, Zoya Ahmed the privacy sign-off, and the Sales and Supply-chain directors the business
  sign-off. The seed adds 17 contracts (incl. an amendment, a renewal and an auto-renewing lease near its notice
  deadline), 28 obligations, 5 requests, 6 matters, counsel, a legal hold and IP, all labelled `[DEV DATA]`.

## Risk, Compliance & Security (module 16)

`backend/apps/grc/` (API `/api/v1/os/risk/*`, permission prefix `risk.`), UI at `/risk`. Click's governance, control,
assurance and security layer, in three linked but separate domains: **risk** (what can go wrong), **compliance**
(what Click must comply with and whether it can prove it) and **security** (how people, systems and data are
protected). Plus third-party risk, business continuity and governance. It references other modules and never copies
them: users and access (Identity & Access), org units and locations, external organizations and relationships
(Partners & Suppliers), contracts and matters (Legal), projects and project risks (Projects), processes and
operational incidents (Operations), documents and approvals. Formal internal audit engagements live in Audit.
Posture figures are indicators with their basis, never a certification or a guarantee of security.

- **Risk register** (`RSK-`): category, business domain, ownership (Click-owned, shared marketplace, or third-party
  operated), owner and control owner, links to process, project / project risk, contract, relationship, asset or
  incident. Inherent (before controls), residual (after controls) and target (after treatment) ratings are kept
  separately; residual can't exceed inherent.
  - **Assessments** are a history; the trend compares the last two and is "unknown" after one.
  - **Scoring** (likelihood × impact, weighted or max) and bands come from settings.
  - Restricted risks need `risk.restricted.view` or ownership.
- **Appetite** (`RAP-`): thresholds per category / unit. A residual score above the threshold flags the risk
  "outside appetite" and notifies the owner; at the escalation score the executive is notified too.
- **Treatments** (`TRT-`) are verified by someone other than the owner.
- **Acceptances** (`RAC-`):
  - Need a reason, a justification and an expiry within `acceptance_max_days`. High and critical also need
    compensating controls.
  - Approval goes through `grc.acceptance_business` or `grc.acceptance_security`, and their `_exec` variants with an
    executive level. Neither the requester nor the risk owner can approve.
  - The status "accepted" can only be reached this way.
  - The daily job expires acceptances and returns the risk to monitoring.
- **KRIs** (`KRI-`): fed from connected metrics (critical vulnerabilities, incidents, overdue actions, operational
  incidents, …) or entered by their owner. A red reading triggers reassessment.
- **Compliance:** frameworks (adding one is not a claim of compliance) → requirements (`REQ-`, applicability
  reviewed by a person) → controls (`CTL-`, many-to-many with requirements, risks, policies and assets).
  - **Requirement status is derived**, never set by hand. It comes from mapped controls, their latest reviewed tests,
    accepted unexpired evidence, open findings and live exceptions. The basis is stored and shown (trace view).
  - **Regulatory obligations** (`COB-`) roll forward when completed.
- **Control testing** (`TST-`): planned → evidence → performed → reviewed.
  - Key controls are tested independently: the owner can't perform the test.
  - A pass or partial result needs evidence; partial or fail needs the exceptions described.
  - Someone other than the tester and the owner reviews the test (`risk.control_test.approve`).
  - Effectiveness is the latest reviewed result. A failed or partial test raises a finding automatically and flags
    the mapped risks for reassessment.
- **Evidence** (`EVD-`): points to a document or system record with a SHA-256 fingerprint. It is reviewed by someone
  other than the collector. Views of incident or restricted evidence are logged (chain of custody).
- **Findings** (`FND-`) and **corrective actions** (`ACT-`):
  - Medium and above need a root cause before an action is planned.
  - An action is implemented with evidence or a remediation reference, then verified by someone other than the
    action and finding owners.
  - A finding closes only when every action is verified, with accepted evidence for medium and above, and by someone
    independent.
  - "Risk accepted" needs an approved, unexpired exception.
  - Overdue actions escalate: manager → finding owner → Head of Risk.
- **Exceptions** (`EXC-`): compliance, security or continuity.
  - Each one is temporary, with a compensating control and a maximum duration of `exception_max_days`.
  - Approval goes through `grc.exception`, `grc.exception_security` or `grc.exception_bcp`, by someone other than
    the requester or owner. Exceptions expire unless explicitly renewed.
- **Policies** (`POL-`): versions are never overwritten. Publishing goes through `grc.policy`, and the author can't
  approve. Acknowledgments are per version (`/risk/my-policies`), with questions to the owner.
- **Certifications** (`CRT-`) are "valid" only with accepted certificate evidence and a future expiry.
- **Security:**
  - Assets (`SEC-`) record that a secret exists and its rotation date, never its value. Data inventory (`DAT-`).
  - Threats (`THR-`).
  - Vulnerabilities (`VUL-`): the remediation deadline comes from the severity SLA. The fixer can't verify the fix.
  - Alerts (`ALR-`): escalation to an incident is a person's decision.
  - **Incidents** (`INC-`) follow detected → triage → classified → contained → investigating → eradicated →
    recovering → verifying → closed → lessons:
    - Investigation detail (indicators, notes, forensic evidence) needs `risk.investigation.view`.
    - Closing requires the root cause and the recovery, plus a recorded privacy assessment when personal data may be
      involved and Legal's review when there is legal impact. High and critical incidents are closed only by the
      security lead.
    - "Refer to Legal" opens a privileged Legal matter.
    - Anyone can report a suspected incident (`risk.incident.create`, own scope).
  - **Access security** is read from Identity & Access (MFA, privileged, dormant, temporary and break-glass access,
    failed sign-ins, SoD exceptions, reviews). Names are shown only with `access.analysis.view`.
- **Third-party risk** (`TPR-`): profile, criticality, data and system access, contract terms, assessments and
  findings give an explainable rating. Concentration is flagged per service type from declared shares. A
  recommendation to restrict or exit is never applied automatically.
- **Business continuity:**
  - Critical services with a BIA (`BIA-`: RTO, RPO, maximum tolerable downtime, systems, providers, locations).
  - Plans (`BCP-`) approved with continuity authority.
  - Recovery tests (`RTS-`): a failed test raises a finding and needs a retest.
  - Crises (`CRS-`).
- **Governance:** committees, meetings (`MTG-`), decisions (`DEC-`), awareness and authorised phishing simulations
  (`AWR-`, aggregate results only), and the governance calendar.
- **Roles:**
  - Chief Risk & Compliance Officer and Risk Manager.
  - Risk Owner, Compliance Manager, Control Owner, Control Tester and Policy Owner.
  - Head of Information Security (CISO) and Security Analyst.
  - Business Continuity Manager, Third-Party Risk Manager, Governance Secretary and GRC Analyst.
  - Executives get the approve permissions (for example the executive acceptance level) automatically.
- **Search, AI, alerts and documents:**
  - Search covers risks, controls, policies, findings, vulnerabilities and incidents.
  - AI answers top risks, compliance status, overdue actions and security indicators. Each answer is labelled as a
    fact, signal or recommendation from records; AI never accepts, approves, closes or declares anything compliant.
  - Alerts fire for risks outside appetite, overdue actions, critical vulnerabilities past SLA, open high incidents,
    breached KRIs, late control tests and high-rated third parties.
  - Documents on GRC records follow the record's visibility.
- Job: `python manage.py os_grc_jobs` daily. It expires acceptances, exceptions and evidence, marks overdue actions
  and escalates them, sends review, test-due and vulnerability reminders, records connected KRIs and refreshes
  third-party ratings. It never accepts, closes or approves anything.
- **Dev personas:**
  - New: Meghna Kulkarni (Chief Risk & Compliance Officer), Sameer Kapoor (CISO), Ishaan Bhatt (Compliance & Risk
    Manager), Pallavi Shetty (Security Analyst) and Rajat Saxena (Control Tester).
  - Existing people with new roles: Vikram Shah and Priya Menon (risk and control owners), Rahul Verma (continuity),
    Kabir Malhotra (third-party risk) and Zoya Ahmed (privacy controls and policies).
  - The seed adds the following, all labelled `[DEV DATA]`:
    - 22 risks with assessments and treatments, appetite and KRIs.
    - 5 frameworks with 20 requirements, 22 controls with reviewed tests and evidence, and 9 policies.
    - 12 findings with actions (some overdue) and 3 exceptions.
    - 10 assets, 8 vulnerabilities, alerts and 3 incidents.
    - 5 third parties.
    - Continuity: BIA, plans and recovery tests (one failed).
    - Committees and decisions.

## Audit & Assurance (module 17)

`backend/apps/assurance/` (API `/api/v1/os/assurance/*`, permission prefix `assurance.`), UI at `/assurance`. The
key is `assurance` because `audit` is the platform's system audit log. Internal audit is independent of the areas it
audits and of management: it plans risk-based audits, tests and gathers evidence, issues findings, follows remediation
through independent validation and reports to the audit committee. It links to Risk & Compliance (risks, controls,
requirements, incidents, GRC corrective actions and governance meetings) and **never changes their ratings**. Audit
conclusions are an auditor's judgement; figures are indicators with their basis.

- **Audit universe** (`AUE-`): anything auditable, referencing the authoritative record (org unit, location, legal
  entity, process, project, partner / supplier, system) and linked GRC risks and controls.
  - Priority is a weighted score of planning factors plus time since the last audit, open findings and linked
    high risks. Weights and bands are in settings. Every score stores its basis and shows it.
  - Next audit due comes from the entity's frequency, or the frequency for its priority.
- **Annual plans** (`APL-`): draft → risk assessment → planning → review → approval (`assurance.plan`: head of audit,
  then the audit committee) → active → completed → year-end review → closed.
  - Before approval, changes apply at once. After approval, every add / remove / reschedule / rescope / defer has a
    reason and goes through `assurance.plan_change`.
  - Planned hours are compared with capacity.
- **Engagements** (`AUD-YYYY-NNNN`): proposed → approved (head of audit) → scheduled → planning → fieldwork → review
  → draft report → management response → final report → follow-up → closed (or cancelled).
  - Fieldwork needs scope, criteria and a cleared independence declaration from the lead.
  - Once fieldwork starts, objective, scope and period change only through `assurance.scope_change`. Every change,
    before or after, is recorded.
  - The methodology version is snapshotted when planning begins.
  - Classification is internal, confidential, restricted or audit-confidential. Confidential engagements (for
    example fraud reviews) are visible only to the team and to `assurance.confidential.view`. Each view is logged.
    They never appear in search, alerts or AI for anyone else.
- **Independence:**
  - The system flags conflicts: the entity owner, the sponsor, the owner of linked risks or controls, and anyone
    who managed the audited unit within the cooling-off period.
  - Team members declare their independence before working. Only the head of audit can waive a conflict, and never
    for the area's owner.
  - Nobody reviews their own procedure or working paper. Quality review is done by someone outside the fieldwork team.
- **Fieldwork:**
  - **Procedures** (`PRC-`): planned → in progress → performed → reviewed. Fail and pass-with-exception results need
    an explanation and evidence. Reviewed work is locked.
  - **Working papers** (`WP-`): versioned, never visible to management or external auditors.
  - **Sampling** (`SMP-`): random and systematic selections use a recorded seed so they can be re-performed.
  - **Interviews** (`INT-`) and **scope limitations**. Significant limitations go into the report.
  - **Evidence requests** (`ARQ-`): requested → acknowledged → submitted → accepted, or returned for resubmission.
    The business owner answers at `/assurance/my-work` without any audit permission. Overdue requests escalate to
    the owner's manager.
  - **Evidence** (`AEV-`): source, provider, date and SHA-256. Accepted evidence is locked; replacing it creates a
    new version and keeps the old one as superseded. Only evidence marked shared is visible to external auditors.
  - **Data analytics:** tests over approvals (self-approval, overdue, duplicates). Results are leads, never findings
    and never a conclusion about a person.
- **Findings** (`AUF-`, not GRC's `FND-`):
  - Criteria, condition, cause, effect, risk and recommendation, plus a severity and root cause.
  - An auditor drafts the finding. A reviewer with `assurance.finding.approve`, not the author, issues it. The owner
    must be management, not the audit team.
  - The due date comes from severity, and the original date is kept.
  - Repeat findings: similar findings for the same entity within the look-back period are suggested. They must be
    assessed before issue. Confirmed repeats are escalated to the audit committee.
  - Management responds (agree / partially agree / disagree / accept risk). Agreement needs an action plan and a
    target date. Disagreements keep both positions and go to the committee.
  - "Accepted risk" needs an accepted risk in Risk & Compliance.
- **Corrective actions** (`AAC-`): management updates progress and adds evidence. Marking an action implemented
  sends the finding to "awaiting validation" and never closes it.
  - **Validation** (`VAL-`) is done by an auditor. "Not effective" reopens the finding and the action.
  - Closing a validated finding needs someone other than its author.
  - **Extensions** (`EXT-`) go through `assurance.extension`, and the requester can't approve. The original date
    stays on record.
- **Reports** (`ARP-`): draft → quality review (needs a passed independent QA when `qa_required`) → management review
  (every issued finding answered) → `assurance.report` → final.
  - A final report is frozen as a snapshot with a SHA-256. Corrections are new versions; the old version is kept as
    superseded.
- **Audit committee** (`ACI-`): plan approval, major and repeat findings, disagreements, overdue remediation and
  final reports. Items can be tabled at GRC governance meetings. The committee dashboard is at `/assurance/committee`.
- **External auditors** have `own` scope. They see only engagements they are on, shared and accepted evidence, and
  issued shared findings and final reports. They never see working papers, procedures, interviews or history.
- **Analytics:**
  - Plan completion, cycle, reporting, response and validation times.
  - Closure, overdue and repeat rates, high-risk coverage and QA pass rate.
  - Findings by severity, unit, root cause and age.
  - Assurance over GRC controls, risks and requirements.
- **Integrations:**
  - Search covers engagements, findings, entities and actions.
  - AI covers findings, coverage, overdue actions and plan progress. Answers are labelled facts, signals and
    suggestions; AI never issues opinions, closes findings or approves reports.
  - Alerts cover critical findings, overdue actions, overdue requests and delayed audits. Confidential engagements
    are excluded.
  - Documents on audit records follow the record's visibility, and nothing can be archived from final or accepted
    records.
- Job: `python manage.py os_audit_jobs` daily. It marks overdue requests and actions and escalates them, sends
  request reminders, and tells the head of audit about high-priority areas that are due and audit leads about audits
  starting soon. It never closes or approves anything.
- **Dev personas:**
  - New: Lavanya Krishnan (Head of Internal Audit), Siddharth Menon (Audit Manager), Pooja Desai (Internal Auditor;
    managed the Hyderabad branch recently, so the cooling-off rule applies), Aditya Banerjee (IT Auditor) and Grace
    D'Souza (external auditor).
  - Ananya Rao is also an audit committee member.
  - The seed adds the following, all labelled `[DEV DATA]`:
    - 14 auditable entities and last year's and this year's plans.
    - 14 engagements in every state, including a confidential fraud review and an external audit.
    - Procedures, requests (one overdue), evidence, papers and a scope limitation.
    - Findings across the lifecycle: overdue, reopened, a disagreement and a repeat candidate.
    - Final and draft reports, and committee items.

## Analytics & BI (module 18)

`backend/apps/bi/` (API `/api/v1/os/analytics/*`, permission prefix `analytics.`), UI at `/analytics`. One **semantic
layer** (`bi/semantic.py`, extending `workspace.pulse.METRICS`) holds every calculation; dashboards, reports, Explore,
Ask Data, forecasts and alerts all read it **with the reader's own access**. A metric you can't see is refused
("no access to …"), never shown as zero.

- **Click's money stays separate:** GTV, Click revenue, commission, platform fees, partner earnings, gateway costs,
  Click discounts and tax are distinct measures with their own definitions (`/analytics/financials`). Finance stays
  the accounting authority.
- **KPI governance** (`KPI-`): a second KPI on the same calculation is refused unless declared a variant with a
  purpose. Approval `analytics.kpi` (submitter can't approve). Approved definitions are locked; a revision keeps the
  old version (`KPIVersion`). Certification needs owners, definition, formula and a trusted / certified dataset.
- **Dashboards and reports** are calculated per reader; tiles a reader can't see are withheld and counted. Official
  and regulatory reports need certified KPIs and approval `analytics.report`; schedules send **links only**, and only to
  recipients who still have access. CSV exports need `*.export`, respect the row limit and are audited.
- **Data trust:** catalog with dictionary and lineage, certification by data stewards, quality rules (a critical
  failure caps the score at 59) raising issues that close only on a passing retest, freshness and reconciliation.
- **Forecasts, scenarios, insights, decision log:** forecasts and scenarios are labelled and never change records;
  insights separate fact from inference and never claim causation.
- Jobs (`os_bi_jobs`, hourly) run as the service identity **Click Analytics service** (role `analytics-service`).
- Roles: `analytics-head`, `data-analyst`, `data-steward`, `analytics-consumer`. Dev personas: Harsh Vardhan (head),
  Riya Chatterjee (analyst), Mohan Das (steward).

## AI & Automation (module 19)

`backend/apps/automation/` (API `/api/v1/os/ai/*`, permission prefix `ai.`), UI at `/ai`. It governs AI and automation
and reuses everything else: permissions (`access`), approvals and tasks (`workflows`), notifications, insights (`bi`).

- **Assistant and AI analyst** wrap `workspace.ai` / `bi.core.ask`. Before anything runs: AI switch, emergency stop,
  prompt-injection screening, per-person hourly limit and the monthly budget. Every request is an `AIRequest` (`AI-`)
  with tools, sources, denial, cost and latency; prompts are stored with emails, phone and card-like numbers masked.
  People see their own requests; `ai.governance.view` sees all.
- **Agents** (`AGT-`) act as their own ServiceAccount with a **service role**. When a person invokes one, a permission
  must be held by **both** (`AgentContext`). Agents only propose: an `AIRecommendation` (`RCM-`) that becomes a task —
  or an approval (`ai.recommendation`) when high-risk — on acceptance. Deploying an agent above "recommend" needs
  approval `ai.agent`.
- **Automations** (`AUTO-`): trigger (event source / schedule / manual) → nested conditions (all / any / not) →
  actions from a fixed catalog (notify, create task, request approval, recommend, raise insight, AI summary, trigger
  another automation, log; external calls need an approved integration). No arbitrary code or raw data access. A
  builder can only automate on sources they can see.
  - Lifecycle draft → review (approval `ai.automation`, SoD) → approved → active → paused / deprecated → retired. Medium
    and high-risk automations need an approved version; low-risk ones may be activated directly by an administrator.
    Editing an approved definition creates a new version that needs approval again; rollback restores an approved
    version as a new draft.
  - Safety: organization and per-automation hourly limits, records per run, per-record cooldown (duplicates
    prevented), chain depth and loop detection, timeout, failure policy, dry run.
  - Failures raise an `AutomationException` (`AEX-`) with owner and SLA; past the SLA it escalates. Financial,
    security and external steps are never retried automatically.
- **Emergency stop** for the organization, one automation, a category, an agent or a model — with a reason, cancelling
  queued runs; lifting needs a recovery note. Both are security audit events.
- Also: templates and an AI-assisted builder (drafts only), process intelligence (approval cycle times, automation
  success), models / providers / capabilities, evaluations, incidents, usage and cost.
- Jobs (`os_ai_jobs`, every 15 minutes) run as **Click Automation service** (role `automation-service`, read-only on
  trigger sources). Roles: `ai-admin`, `automation-builder`, `ai-governance`, `ai-agent-reader` (service). Dev
  personas: Zubin Gupta (Head of AI & Automation), Leela Rao (Automation Engineer); the CRO also holds AI governance.

## Documents & Knowledge (module 20)

`backend/apps/knowledge/` (API `/api/v1/os/knowledge/*`, permission prefix `documents.`), UI at `/documents`. Files are
stored once in the shared document store (`apps.documents`); this module adds control, knowledge and records on top.

- **Controlled documents** get a number from their type's prefix (`SOP-`, `CTD-`, `REC-` …, 43 types), an owner,
  classification (public → highly restricted), department, effective / review / expiry dates, tags, metadata and
  links to business records. Lifecycle draft → review (approval `documents.publish`, never by the author) → approved →
  published → review due / superseded / retired / archived. **Readers only ever get the published version**; a revision
  is a new working version (v1.1, v2.0) that stays a draft until approved and published. Versions keep a SHA-256 hash;
  identical or same-titled uploads are flagged as possible duplicates among documents you can see (never deleted).
- **Access**: classification, department, ownership, open reviews and shares decide visibility in lists, previews,
  downloads, global search, Ask Knowledge and AI alike. Approvers see drafts within their clearance; records managers see
  official records. Confidential text previews are watermarked; opening and downloading them is audited. External links
  stay off until an administrator turns them on, only for published public / internal documents, expire and can be
  revoked. Highly restricted documents can only be shared with named people.
- **Knowledge**: articles, SOPs (structured steps linking into modules), FAQs, playbooks and lessons learned with their
  own approval (`documents.article`) and versions; policies stay owned by Risk & Compliance and are shown with the
  person's acknowledgement and the SOPs that implement them (policy → SOP → control map). Business glossary with
  versioned, approved definitions. **Ask Knowledge** answers only from approved, published sources (with version and
  effective date) and logs unanswered questions as knowledge gaps. Feedback, quality (stale, ownerless, low usage,
  negative feedback, duplicates) and usage reports.
- **Records**: retention policies (installed as drafts — confirm periods for your jurisdiction), official records,
  legal holds (block disposition), dispositions proposed at the end of retention and carried out only after approval
  (`documents.disposition`), with a certificate listing file hashes; disposal deletes the files and keeps the metadata.
- Templates with declared `{{placeholders}}` (approved before use; generating creates a draft), document requests,
  scheduled reviews, AI-assisted summary / tags / classification hints (suggestions only).
- Jobs (`os_docs_jobs`, daily): expiry alerts at the configured thresholds, review-due flags with review tasks, overdue
  requests and retention ends. Roles: `docs-admin`, `records-manager`, `knowledge-manager`, `document-contributor`;
  every employee can read what their clearance allows. Dev personas: Devika Menon (Knowledge & Document Manager), Tarun
  Bhat (Records Manager).

## Communications (module 21)

`backend/apps/comms/` (API `/api/v1/os/comms/*`, permission prefix `communications.`), UI at `/communications`.
Notifications stay `workspace.notify`; the announcement itself stays `workspace.Announcement`; marketing campaigns and
consent stay in Marketing / CRM. Communications adds messaging, governance and delivery.

- **Conversations**: direct messages (reused, never duplicated), group conversations and team channels (open,
  members-only or restricted) linked to a business record. Threads, mentions (only members are notified), reactions,
  edits within a window with the earlier text kept, retraction, internal notes hidden from external participants.
  Only participants read a conversation; removing someone ends access at once, and deactivated people are removed by
  the job. A legal hold blocks removing messages. Administrators see delivery health and volumes, not content —
  reading someone else's conversation needs `communications.content.review` and is audited.
- **Safety**: per-person message rate limit, suspicious-link and sensitive-data flags (confirmation before sending
  sensitive data to external participants), reports and moderation (hidden for others, kept for audit). AI summaries
  and reply drafts are labelled and never sent automatically.
- **Announcements**: draft → approval (`comms.announcement`, not by the author) → published to the audience with
  per-recipient delivery, read and acknowledgement counts; withdraw with a reason. **Emergency** messages
  (`communications.emergency.send`, MFA role) go out immediately with a recorded reason, are critical, need
  acknowledgement and override ordinary preferences and quiet hours.
- **Delivery**: every outgoing communication becomes `Delivery` rows per recipient and channel with an idempotency key
  (never delivered twice), routing by type, preferences, quiet hours and configured providers, an organization-wide
  hourly limit, retries with back-off for transient failures only, and normalized statuses. In-app delivery is always
  on; email uses Django's email backend once its provider is activated; SMS, WhatsApp, push and webhooks are adapter
  extension points. Nothing goes through an unconfigured channel, and "sent" is never reported as "delivered" unless
  the provider confirms it.
- **Broadcasts** for internal, operational, service and emergency communication (campaigns belong in Marketing):
  approval above the bulk threshold or for external channels (`comms.broadcast`), scheduling, cancellation.
  **Templates** per channel and language with safe declared variables only, versioned and approved
  (`comms.template`). **Correspondence**: formal letters and notices, approved (`comms.correspondence`) before sending,
  with response tracking. **Meetings**: agenda, notes, decisions, action items → tasks for attendees, AI-assisted
  summaries, minutes filed to Documents & Knowledge.
- Personal preferences (channels, digest, quiet hours) are separate from consent and from mandatory messages.
- Jobs (`os_comms_jobs`, every few minutes): scheduled broadcasts, the delivery queue, meeting reminders, off-boarding
  and message retention. Every employee can message, use channels and organize meetings. Roles: `comms-admin`,
  `comms-manager`, `emergency-communicator`, `correspondence-officer`. Dev personas: Rhea Kapoor (Internal
  Communications Manager), Naveen Joshi (Communications Administrator).

## Administration & System Settings

`backend/apps/sysadmin/` (API `/api/v1/os/sysadmin/*`, permission prefix `system.`), UI at `/administration`. It configures
and governs the platform; it doesn't duplicate authentication, authorization, approvals, notifications, audit, documents,
search, analytics or AI — it calls them. Business-module settings stay in their modules (listed under *Module settings*).

- **Settings** come from a catalog (`apps/sysadmin/catalog.py`) with type, allowed scopes, default, risk, validation and
  what they affect. The effective value resolves person → department → location → region → organization → Click default,
  and the UI explains where a value comes from (also for a named person). Organization name, legal name, time zone and
  base currency are written to the Organization record (base currency can't change once journals exist). Sign-in and
  session baselines, lockout, MFA enforcement and password rules are server configuration, shown read-only so an
  administrator account can't weaken them. People set their own date, time, week and number formats in Preferences;
  time zone, language and appearance stay in Identity.
- **Change management**: every change is a `ConfigChange` (`CHG-`) with old and new value, reason, risk, impact and an
  optional effective time. Low-risk changes apply directly where policy allows; medium and high-risk ones go to approval
  `sysadmin.change` (never by the requester), then are scheduled or applied, then verified. In production only low-risk
  changes may skip approval; module changes and imports always need it. Rollback is a new change through the same
  controls and is refused when a later change modified the same thing.
- **Feature flags** (`FLG-`) with scope, stable percentage rollout, owner, risk and expiry; switching off is immediate.
  **Modules** can be disabled for the organization (approval required, dependencies shown): a disabled module grants
  nothing to anyone — navigation, API, search and Business AI — via `AuthContext.scope`; core administration modules
  can't be disabled. **Numbering** formats (prefix, digits) change through approval; numbers stay gap-free and never move
  backwards.
- **Customization**: custom fields (`CF-`) on suppliers, employees, projects, contracts and inventory items, approved
  before use (`sysadmin.customization`), validated per type, sensitive ones hidden from people who can't edit the record;
  picklists whose values in use are deactivated, never deleted; form layouts that only arrange known fields.
- **Platform**: health (database, migrations, storage, cache, providers, jobs, queues), jobs and run history with
  *Run now* (never the bootstrap command), maintenance windows with the message people see — read-only windows return
  503 for changes except to maintenance administrators — credentials and certificates as references only
  (`env:` / `vault:` / `secret:` / `kms:`), with expiry and rotation alerts, and diagnostics that never include secrets.
- **Governance**: configuration export (checksummed, never secret references), baselines and drift, import with a dry
  run that always needs approval, change history, settings search (also in global search), Business AI tool and alerts
  for credentials, storage, failed jobs, failed changes and stale flags.
- Jobs (`os_admin_jobs`, every few minutes): apply scheduled changes, start and end maintenance windows. Roles:
  `config-admin`, `change-approver`, `data-admin`, `platform-operator` (the System Administrator holds everything).
  Dev personas: Kunal Bose (Configuration Administrator & Platform Operator), Shalini Pillai (Change Approver & Data
  Administrator).

## Integrations

`backend/apps/integrations/` (API `/api/v1/os/integrations/*`, permission prefix `integrations.`), UI at `/integrations`.
It connects Click's apps, Business OS and external systems. It never becomes the business record: modules stay the source
of truth, and imports are staged as sync records for the owning module to apply.

- **Catalog, connections, integrations.** Connectors live in `apps/integrations/catalog.py` (provider, category, operations,
  events, authentication, environments, security notes, financial/personal-data flags). A *connection* is an account for a
  connector in one environment; its credential is a reference to an Administration credential (`env:` / `vault:` /
  `secret:` / `kms:`), never a secret. Testing runs real checks; production needs the secret resolvable on the server.
  Repeated provider failures open a circuit breaker (5 failures, 5-minute cool-down, then a half-open probe). An
  *integration* has purpose, owners, pattern, direction, data classification, criticality, SLA, runbook, fallback and
  dependencies. Production, financial, personal-data, confidential and partner integrations need approval by someone else
  (`integrations.change`), and production needs full governance. Health (healthy/degraded/failed) comes from the last 24
  hours of logs; rejected incoming calls count against the caller, not the integration.
- **APIs and clients.** The API catalog lists Click's APIs with versions, scopes, rate limits and sunset dates. API clients
  are backed by service accounts (`Authorization: ClickKey <prefix>.<secret>`); keys are shown once and stored hashed.
  `access/api.py` checks every service-account call: client active, scope `<api>.read|write`, per-minute rate limit (429),
  retired versions (410). Service accounts reach only views with `allow_service_accounts = True` (e.g. the event feed
  `GET /os/integrations/feed?after=<sequence>`).
- **Events and webhooks.** Event types have a schema, version, owner and personal-data fields; `core.publish` validates,
  de-duplicates by idempotency key and numbers events in sequence. Business modules publish through `hooks.py` (orders,
  payments and the sales/marketing/operations/locations event lists). Outgoing webhooks are signed
  (`X-Click-Signature: t=<unix>,v1=<HMAC-SHA256>`), production destinations must be public HTTPS, only network, timeout,
  rate-limit and provider errors are retried (backoff), others dead-letter; endpoints disable after 20 failures in a row.
  Replays keep the event ID; financial replays need approval (`integrations.replay`). Incoming endpoints
  (`POST /os/integrations/inbound/<id>`, no session) check rate, signature, timestamp window, message ID (duplicates are
  acknowledged, not processed), accepted types and schema. Sandbox endpoints are answered by a simulated receiver.
- **Data.** Mappings map fields with transformations, per-field ownership, conflict policy and de-duplication keys. Syncs
  record what happened to every record; a change to a field Click owns becomes a conflict, never an overwrite.
  Reconciliation keeps every amount apart (transaction value, customer payment, partner amount, Click commission, platform
  fee, taxes, gateway fee, refunds, net payable). Sandbox providers are simulated; no live provider adapter is installed.
- **Operations.** Monitoring, masked logs (payloads only if an integration allows it), dependency map, test console and
  search. Alerts feed the shared alert engine; the AI tool and global search are read-only. Job `os_integration_jobs`
  (every minute or two): process deliveries, scheduled syncs, health, credential expiry, log retention. Roles:
  `integration-admin`, `integration-approver`, `integration-operator` (all need two-step verification). Dev personas:
  Omkar Patil (Integration Administrator), Naina Reddy (Integration Approver), Sameer Joshi (Integration Operator).

## Business AI

`backend/apps/workspace/ai.py`. The AI can only call tools; each tool declares a permission and runs as the asking
user. The default provider answers deterministically from tool output (no invented figures). An LLM provider can
be plugged in via `CLICK_OS_AI_PROVIDER` and receives only the tools that user may call. Every question is audited.

## Running it

```bash
cd backend
python manage.py migrate
python manage.py seed_os_dev          # DEVELOPMENT ONLY: Click structure, employees, one persona per role
python manage.py runserver 4000
npm run dev -w @click/business-os      # http://localhost:5177 (proxies /api to :4000; CLICK_API_PROXY overrides)
```

Sign in with **Development personas** on the login screen (DEBUG only) or any persona email with the development
password printed by the seed. Personas: CEO, System Administrator, Finance Head, Finance Manager (South region),
HR Manager, Operations Manager, Partner Manager, Branch Manager (Hyderabad), Recruiter, HR Business Partner
(South), employees (one on probation), Internal Auditor, Accountant, Treasury & Controller, Procurement Manager,
Buyer & Category Manager, Receiving & Quality (Hyderabad), Inventory Controller, Warehouse Manager
(Hyderabad), Warehouse Supervisor (Delhi), Supply Chain Manager, Dispatcher (Hyderabad), Partner Onboarding
Officer, Supplier Relationship Manager, Sales & Commerce Director, Sales Manager (Hyderabad), Sales Executive
(Hyderabad), Pricing & Commerce Manager, Customer / CRM Director, CRM Manager, Privacy Officer, Customer Success Manager,
and the supplier portal account `orders@kalpana.example` (sign in as “Other authorized account”). Employee numbers run
EMP-000001 upwards.

Production bootstrap (no default passwords):

```bash
python manage.py os_bootstrap --org-code click --org-name "Click" --admin-email you@company.com --admin-name "Your Name"
```

It installs the role templates and policies and prints a one-time invitation link for the first administrator.

## Not built yet (by design)

Business module screens other than People & HR, Identity & Access, Finance, Procurement, Inventory, Supply Chain, Partners & Suppliers, Sales & Commerce and Customer / CRM (Inventory, Sales, Operations, …) show an honest
"coming in a later phase" page listing their planned areas and the permissions the person already holds. Email /
SMS / push delivery, SSO, phone-OTP sign-in for staff, meeting calendars and the payroll provider
(`CLICK_PAYROLL_PROVIDER`) are extension points with no provider configured.
