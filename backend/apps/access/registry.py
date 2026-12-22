"""
The Business OS module and permission catalogue. Code is the source of truth; `sync_permissions` mirrors it into
the Permission table after every migrate so roles can reference rows.

Permission code: <module>.<resource>.<action>     e.g. finance.invoice.approve
Granted with a scope on a role:                     finance.invoice.approve @ branch

Adding a module later = add a Module here (resources + actions), then build its API on the same OS view base.
Nothing else (login, roles, navigation, search, audit, approvals) needs a module-specific copy.

The 50-area business map (work_details/os/modules_os.txt) is grouped into the navigation workspaces below
(`includes`), so the sidebar stays usable while every area still has one home.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ACTIONS = ("view", "create", "edit", "delete", "approve", "reject", "export", "import", "manage", "configure", "assign")

# Narrowest → broadest. A role grants each permission at one of these levels, resolved from the
# assignee's anchor (assignment's unit / department / team, else the employee record).
SCOPES = ("own", "reports", "team", "department", "branch", "city", "state", "region", "business_unit", "organization")
SCOPE_LABELS = {
    "own": "Own records", "reports": "My reports (reporting line)", "team": "Team", "department": "Department", "branch": "Branch / site", "city": "City",
    "state": "State", "region": "Region", "business_unit": "Business unit", "organization": "Entire organization",
}

APPROVAL_TYPES = {
    "general": "General", "expense": "Expense", "purchase": "Purchase", "refund": "Refund", "discount": "Discount",
    "hiring": "Hiring", "payment": "Payment", "journal": "Journal entry", "settlement": "Partner settlement", "budget": "Budget",
    "inventory": "Inventory value", "logistics": "Logistics cost", "commercial": "Commercial terms",
}


@dataclass(frozen=True)
class Resource:
    key: str
    label: str
    actions: tuple[str, ...]
    sensitive: bool = False  # salary, identity admin, sensitive audit … (may require MFA, never shown by default)


@dataclass(frozen=True)
class Module:
    key: str
    label: str
    group: str  # core | business | platform | administration
    icon: str
    description: str
    status: str = "planned"  # live | foundation | planned
    resources: tuple[Resource, ...] = ()
    submodules: tuple[str, ...] = ()
    includes: tuple[str, ...] = ()  # business areas from the 50-area map that live inside this workspace
    path: str = ""
    always_visible: bool = False  # core workspace pages every signed-in account has
    nav_requires: tuple[str, ...] = ()  # if set, the sidebar entry needs one of these (not just any permission in the module)

    @property
    def route(self) -> str:
        return self.path or f"/m/{self.key}"


R = Resource
CRUD = ("view", "create", "edit", "delete")
VIEW = ("view",)
APPROVE = ("view", "create", "edit", "approve", "reject", "export")

MODULES: tuple[Module, ...] = (
    # ---- CORE (every account; data inside is still scoped) ----
    Module("home", "Home", "core", "home", "Your command center: what to know and what to do today.", "live", path="/home", always_visible=True),
    Module("my_work", "My Work", "core", "inbox", "Tasks, approvals and requests that need you.", "live", path="/my-work", always_visible=True),
    Module("approvals", "Approvals", "core", "check", "Approval inbox, your requests and history.", "live", path="/approvals", always_visible=True),
    Module("tasks", "Tasks", "core", "list", "Tasks assigned to you and by you.", "live", path="/tasks", always_visible=True),
    Module("notifications", "Notifications", "core", "bell", "Approvals, tasks, security and business alerts.", "live", path="/notifications", always_visible=True),
    Module("calendar", "Calendar", "core", "calendar", "Deadlines from your tasks and approvals.", "live", path="/calendar", always_visible=True),

    # ---- BUSINESS ----
    Module("people", "People & HR", "business", "team", "The employee lifecycle: directory, talent, workforce, performance, learning, pay and exits.",
           "live", path="/people",
           resources=(R("directory", "Employee directory", VIEW),
                      R("employee", "Employee records", CRUD + ("export", "import")),
                      R("personal", "Personal & contact details", ("view", "edit"), sensitive=True),
                      R("position", "Positions & headcount", CRUD + ("approve",)),
                      R("workforce", "Workforce planning", ("view", "manage")),
                      R("recruitment", "Recruitment (openings & pipeline)", ("view", "create", "edit", "manage")),
                      R("candidate", "Candidate profiles", ("view", "edit"), sensitive=False),
                      R("offer", "Offers", ("view", "create", "approve")),
                      R("onboarding", "Onboarding", ("view", "manage")),
                      R("attendance", "Attendance", ("view", "create", "manage", "approve")),
                      R("leave", "Leave", ("view", "create", "approve", "manage")),
                      R("schedule", "Schedules, shifts & holidays", ("view", "manage")),
                      R("performance", "Performance reviews", ("view", "review", "manage")),
                      R("goal", "Goals & OKRs", ("view", "create", "edit")),
                      R("feedback", "Feedback & recognition", ("view", "create")),
                      R("learning", "Learning, skills & certifications", ("view", "assign", "manage", "verify")),
                      R("payroll", "Compensation & payroll", ("view", "manage", "approve", "export"), sensitive=True),
                      R("benefit", "Benefits", ("view", "manage")),
                      R("engagement", "Surveys & engagement", ("view", "manage")),
                      R("request", "HR requests", ("view", "create", "manage")),
                      R("case", "Employee relations cases", ("view", "manage"), sensitive=True),
                      R("lifecycle", "Promotions & transfers", ("view", "create", "approve")),
                      R("offboarding", "Offboarding & exits", ("view", "manage", "approve")),
                      R("document", "Employee documents", ("view", "create", "verify")),
                      R("document_restricted", "Restricted documents (ID, tax, medical)", ("view", "create"), sensitive=True),
                      R("analytics", "HR analytics", ("view", "export")),
                      R("settings", "HR settings & policies", ("view", "configure"))),
           submodules=("Employee Directory", "People 360", "Org Chart", "Positions", "Workforce Planning", "Recruitment", "Candidates",
                       "Interviews", "Offers", "Onboarding", "Attendance", "Leave", "Shifts & Holidays", "Goals", "Reviews", "Feedback",
                       "Learning", "Skills", "Certifications", "Compensation", "Benefits", "Payroll Integration", "Self Service", "HR Requests",
                       "Recognition", "Engagement", "Promotions & Transfers", "Offboarding", "Exit Interviews", "HR Analytics")),
    Module("finance", "Finance", "business", "receipt",
           "The financial source of truth: ledger, receivables, payables, partner settlements, cash, budgets, tax, assets and close.",
           "live", path="/finance",
           resources=(R("overview", "Finance home & pulse", VIEW),
                      R("ledger", "General ledger & journals", ("view", "create", "approve", "export")),
                      R("period", "Financial periods & close", ("view", "close", "reopen")),
                      R("invoice", "Receivables: invoices, credit & debit notes", ("view", "create", "edit", "approve", "export")),
                      R("bill", "Payables: vendor bills", ("view", "create", "approve", "export")),
                      R("payment", "Payments & payment runs", ("view", "create", "approve", "execute", "export")),
                      R("settlement", "Partner settlements & statements", ("view", "create", "approve", "export")),
                      R("commission", "Partner agreements & commission", ("view", "configure", "approve")),
                      R("refund", "Refund financial handling", ("view", "create", "approve")),
                      R("dispute", "Financial disputes & chargebacks", ("view", "manage")),
                      R("expense", "Expenses", ("view", "create", "edit", "approve", "reject", "export", "delete")),
                      R("budget", "Budgets & forecasts", ("view", "create", "approve", "export")),
                      R("tax", "Tax", ("view", "configure", "export")),
                      R("asset", "Fixed assets & depreciation", ("view", "create", "edit", "approve")),
                      R("bank", "Bank accounts & banking details", ("view", "manage"), sensitive=True),
                      R("reconciliation", "Bank, gateway & ledger reconciliation", ("view", "manage")),
                      R("report", "Financial reports", ("view", "export")),
                      R("settings", "Finance configuration (entities, chart of accounts, rules)", ("view", "configure"))),
           submodules=("Finance Home", "Chart of Accounts", "General Ledger", "Journals", "Periods & Close", "Receivables", "Payables",
                       "Payments & Runs", "Partner Settlements", "Partner Statements", "Commission", "Refunds", "Disputes", "Expenses",
                       "Budgets", "Forecasts", "Cash Position", "Bank Reconciliation", "Gateway Reconciliation", "Tax", "Fixed Assets",
                       "Reports", "Controls", "Settings")),
    Module("sales", "Sales & Commerce", "business", "briefcase",
           "Leads, opportunities, pipeline, quotes, B2B sales orders, pricing, discounts and who funds them, promotions, subscriptions, "
           "marketplace economics (GTV vs partner earnings vs Click revenue), after-sales, targets, territories and forecasts.",
           "live", path="/sales",
           resources=(R("customer", "Customers (commercial view)", ("view", "edit", "export")), R("lead", "Leads & activities", CRUD + ("export",)),
                      R("opportunity", "Opportunities & pipeline", CRUD + ("export",)),
                      R("quote", "Quotes", APPROVE), R("order", "Sales orders", ("view", "create", "edit", "cancel", "export")),
                      R("account", "Business accounts & credit terms", ("view", "create", "edit")),
                      R("pricing", "Pricing rules & fees", ("view", "configure", "approve")),
                      R("promotion", "Discounts & promotions", ("view", "configure", "approve")),
                      R("subscription", "Subscriptions & memberships", ("view", "manage")),
                      R("marketplace", "Marketplace transactions & commission view", ("view", "export")),
                      R("aftersales", "Cancellations, returns & refund requests", ("view", "request", "approve")),
                      R("target", "Targets & territories", ("view", "configure")),
                      R("forecast", "Forecasts", VIEW), R("analytics", "Sales & commerce analytics", ("view", "export")),
                      R("risk", "Fraud & commercial risk flags", ("view", "manage")),
                      R("settings", "Pipeline stages, channels & sales settings", ("view", "configure"))),
           submodules=("Sales Home", "Leads", "Opportunities", "Pipeline", "Activities", "Quotes", "Sales Orders", "Business Accounts", "Pricing", "Discounts",
                       "Promotions", "Fees", "Subscriptions", "Marketplace", "Commission", "Cancellations", "Returns", "Refunds", "Targets",
                       "Territories", "Forecast", "Analytics", "Commercial Risk", "Settings"),
           includes=("Sales & Commerce",)),
    Module("crm", "Customer / CRM", "business", "heart",
           "Customer 360, business accounts and contacts, lifecycle, segments, activities, health, retention and win-back, feedback, "
           "consent and privacy, duplicates and data quality, customer success.",
           "live", path="/crm",
           resources=(R("customer", "Customer 360", ("view", "edit", "export")),
                      R("contact_info", "Customer contact details (unmasked)", VIEW, sensitive=True),
                      R("note_confidential", "Confidential CRM notes", VIEW, sensitive=True),
                      R("account", "Accounts, contacts & account plans", ("view", "edit")),
                      R("activity", "Interactions & activities", ("view", "create")),
                      R("segment", "Segments", ("view", "manage")),
                      R("lifecycle", "Lifecycle & health scores", ("view", "configure")),
                      R("retention", "Retention, churn & win-back", ("view", "manage")),
                      R("feedback", "Feedback & voice of customer", ("view", "manage")),
                      R("consent", "Consent & privacy requests", ("view", "manage")),
                      R("quality", "Duplicates, merges & data quality", ("view", "manage", "approve")),
                      R("success", "Customer success", ("view", "manage")),
                      R("analytics", "CRM analytics", ("view", "export")),
                      R("settings", "CRM settings", ("view", "configure"))),
           submodules=("CRM Home", "Customers", "Customer 360", "Accounts", "Contacts", "Lifecycle", "Segments", "Activities", "Health", "Retention",
                       "Win-back", "Feedback", "Consent & Privacy", "Duplicates", "Data Quality", "Customer Success", "Account Plans", "Analytics", "Settings"),
           includes=("Customer / CRM",)),
    Module("locations", "Locations & Branches", "business", "pin",
           "The place master: locations, branches, ownership and operating model, services and hours at each place, coverage, readiness, "
           "opening / closure / relocation lifecycle, compliance and the location network.",
           "live", path="/locations",
           resources=(R("location", "Locations", ("view", "create", "edit", "approve", "export")),
                      R("branch", "Branches & lifecycle", ("view", "create", "manage", "approve")),
                      R("service", "Services at locations", ("view", "manage")), R("hours", "Operating hours & holidays", ("view", "manage")),
                      R("coverage", "Service areas & coverage", ("view", "manage")),
                      R("compliance", "Location compliance & documents", ("view", "manage", "review")),
                      R("security", "Restricted location details (safety, leases)", VIEW, sensitive=True),
                      R("analytics", "Location analytics & network", ("view", "export")),
                      R("settings", "Location types & templates", ("view", "configure"))),
           submodules=("Network", "Locations", "Location 360", "Branches", "Branch 360", "Map", "Services", "Coverage", "Hours & Holidays", "Readiness",
                       "Opening & Closing", "Relocation", "Requests", "Compliance", "Duplicates", "Analytics", "Settings"),
           includes=("Locations & Branches",)),
    Module("procurement", "Procurement", "business", "bag",
           "Click's own purchasing: requests, budget checks, sourcing, quotations, purchase orders, receiving, suppliers, contracts and spend.",
           "live", path="/procurement",
           resources=(R("request", "Purchase requests", ("view", "create", "approve", "export")),
                      R("sourcing", "Sourcing events (RFQ / RFP / RFI)", ("view", "create", "manage")),
                      R("quotation", "Quotations, evaluation & negotiation", ("view", "create", "evaluate")),
                      R("award", "Supplier selection (awards)", ("view", "create", "approve")),
                      R("order", "Purchase orders & amendments", ("view", "create", "edit", "approve", "export")),
                      R("receipt", "Goods & service receipts, quality checks", ("view", "create", "inspect")),
                      R("supplier", "Supplier master, onboarding & risk", ("view", "create", "edit", "approve", "export")),
                      R("supplier_bank", "Supplier banking details", ("view", "manage", "approve"), sensitive=True),
                      R("contract", "Procurement contracts & obligations", ("view", "manage")),
                      R("exception", "Procurement exceptions", ("view", "manage", "approve")),
                      R("analytics", "Spend & procurement analytics", ("view", "export")),
                      R("settings", "Procurement policies, categories & templates", ("view", "configure"))),
           submodules=("Procurement Home", "Purchase Requests", "Budget Check", "Emergency Requests", "Suppliers", "Supplier Onboarding",
                       "Supplier Risk", "Supplier Performance", "RFQ", "RFP", "RFI", "Quotations", "Quote Comparison", "Negotiations",
                       "Supplier Selection", "Purchase Orders", "PO Amendments", "Delivery Tracking", "Goods Receipts", "Service Receipts",
                       "Quality Checks", "Contracts", "Renewals", "Recurring Purchases", "Exceptions", "Conflict of Interest",
                       "Spend Analytics", "Savings", "Cycle Time", "Settings")),
    Module("inventory", "Inventory & Warehouse", "business", "warehouse",
           "Physical stock with explicit ownership: warehouses, receiving, put-away, picking, transfers, counts, quality, returns and valuation.",
           "live", path="/inventory",
           resources=(R("stock", "Stock balances, ledger & movements", ("view", "move", "export")),
                      R("item", "Inventory items / SKUs", ("view", "create", "edit")),
                      R("warehouse", "Warehouses & locations", ("view", "create", "edit")),
                      R("receipt", "Receiving & put-away", ("view", "receive", "putaway")),
                      R("fulfillment", "Reservations, picking, packing & dispatch", ("view", "pick", "pack", "dispatch")),
                      R("transfer", "Stock transfers", ("view", "create", "approve", "receive")),
                      R("count", "Cycle counts & stock takes", ("view", "create", "count", "approve")),
                      R("adjustment", "Stock adjustments & opening balances", ("view", "create", "approve")),
                      R("quality", "Quarantine, damage, expiry & write-off", ("view", "manage", "approve")),
                      R("return", "Customer, partner & supplier returns", ("view", "create", "receive", "approve")),
                      R("planning", "Reorder levels, replenishment & forecasts", ("view", "manage")),
                      R("valuation", "Inventory value & cost", ("view", "export")),
                      R("partner_stock", "Partner-owned marketplace stock (visibility)", ("view",)),
                      R("analytics", "Inventory & warehouse analytics", ("view", "export")),
                      R("exception", "Inventory exceptions", ("view", "manage")),
                      R("settings", "Inventory configuration", ("view", "configure"))),
           submodules=("Inventory Home", "Items / SKUs", "Inventory by SKU", "Inventory by Location", "Ownership", "Availability", "Reservations",
                       "Stock Ledger", "Warehouses", "Locations", "Expected Receipts", "Receiving", "Put-Away", "Picking", "Packing", "Dispatch",
                       "Transfers", "In Transit", "Cycle Counts", "Adjustments", "Quarantine", "Damage", "Expiry", "Returns", "Replenishment",
                       "Forecast", "Valuation", "Reconciliation", "Analytics", "Exceptions", "Operator", "Settings")),
    Module("supply_chain", "Supply Chain & Logistics", "business", "parcel",
           "Movement orchestration: network, planning, inbound, transportation, last mile, returns, control tower, cost and risk.",
           "live", path="/supply-chain",
           resources=(R("overview", "Supply chain home & control tower", VIEW),
                      R("shipment", "Shipments", ("view", "create", "edit", "dispatch", "cancel", "export")),
                      R("tracking", "Tracking events & ETA", ("view", "update")),
                      R("delivery", "Last-mile delivery & proof", ("view", "assign", "confirm")),
                      R("inbound", "Inbound, ASN & supplier supply", ("view", "manage")),
                      R("returns", "Reverse logistics", ("view", "manage")),
                      R("carrier", "Carriers, vehicles & rate cards", ("view", "manage", "configure")),
                      R("route", "Routes & stops", ("view", "plan", "assign")),
                      R("plan", "Demand, supply & scenario planning", ("view", "manage")),
                      R("cost", "Logistics cost & freight", ("view", "manage", "approve")),
                      R("exception", "Logistics exceptions", ("view", "manage")),
                      R("risk", "Supply chain risk", ("view", "manage")),
                      R("analytics", "Supply chain analytics & KPIs", ("view", "export")),
                      R("settings", "Network & logistics configuration", ("view", "configure"))),
           submodules=("Command Center", "Network", "Control Tower", "Exceptions", "Demand Planning", "Supply Planning", "Scenario Planning",
                       "Purchase Order Tracking", "ASN", "Inbound Shipments", "Shipments", "Carriers", "Vehicles", "Rate Cards", "Routes",
                       "Delivery Queue", "Proof of Delivery", "Failed Delivery", "Reattempts", "Returns in Transit", "Logistics Cost", "Risk",
                       "Analytics", "Mobile Delivery", "Settings"),
           includes=("Supply Chain & Logistics", "Maps, Locations & Geospatial Operations")),
    Module("partners", "Partners & Suppliers", "business", "store",
           "External organizations and every relationship with them — partners, suppliers, carriers — onboarding, compliance, risk, "
           "commercial terms, performance, SLAs, disputes and lifecycle.",
           "live", path="/partners", nav_requires=("partners.organization.view", "partners.partner.view"),
           resources=(R("partner", "Partners", ("view", "edit", "approve", "reject", "export")),
                      R("verification", "Verification & KYC / KYB", ("view", "approve", "reject")),
                      R("commission", "Commission & settlements", ("view", "configure", "approve")),
                      R("workspace", "Partner workspace", VIEW),
                      R("organization", "Organizations, contacts & locations", ("view", "create", "edit", "export")),
                      R("onboarding", "Applications & onboarding", ("view", "manage")),
                      R("compliance", "Documents & compliance", ("view", "manage")),
                      R("risk", "Risk & anomaly flags", ("view", "manage")),
                      R("performance", "Performance, scorecards & SLAs", ("view", "manage")),
                      R("case", "Corrective actions, complaints & disputes", ("view", "manage")),
                      R("lifecycle", "Activation, suspension, restriction, termination", ("request", "approve")),
                      R("terms", "Supplier commercial terms", ("view", "manage", "approve")),
                      R("ownership", "Beneficial ownership details", ("view",), sensitive=True),
                      R("portal", "Partner / supplier portal (external users)", ("use",)),
                      R("analytics", "Relationship analytics & reports", ("view", "export")),
                      R("settings", "Relationship configuration", ("view", "configure"))),
           submodules=("Command Center", "Organizations", "Relationships", "Partner Directory", "Partner 360", "Supplier Directory", "Supplier 360",
                       "Applications", "Onboarding", "Verification", "Documents", "Risk", "Scorecards", "SLAs", "Corrective Actions", "Complaints",
                       "Disputes", "Commercial", "Supplier Terms", "Lifecycle", "Offboarding", "Concentration", "Anomaly Flags", "Analytics",
                       "Supplier Portal", "Settings"),
           includes=("Partners & Suppliers", "Merchant & Business Management", "Strategic Partnerships")),
    Module("operations", "Operations", "business", "wrench",
           "The execution and control layer: daily operations, work queue, work orders, field work, capacity, SLAs, incidents, exceptions, "
           "processes and SOPs, inspections, corrective actions, plans, continuous improvement and the control tower.",
           "live", path="/operations", nav_requires=("operations.overview.view", "operations.task.view", "operations.incident.view"),
           resources=(R("order", "Orders", ("view", "edit", "export")), R("incident", "Incidents & escalations", CRUD + ("manage",)),
                      R("sop", "SOPs & checklists", CRUD), R("overview", "Control center & daily operations", VIEW),
                      R("task", "Work queue, tasks & work orders", ("view", "create", "edit", "assign", "export")),
                      R("field", "Field operations", ("view", "manage")), R("exception", "Exceptions", ("view", "manage")),
                      R("quality", "Quality, inspections & corrective actions", ("view", "manage")),
                      R("process", "Processes & SOP versions", ("view", "manage")), R("capacity", "Capacity & scheduling", ("view", "manage")),
                      R("plan", "Operating plans, launches & continuity", ("view", "manage")),
                      R("improvement", "Continuous improvement", ("view", "manage")),
                      R("analytics", "Operations analytics & KPIs", ("view", "export")), R("settings", "SLA rules, templates & policies", ("view", "configure"))),
           submodules=("Control Center", "Daily Operations", "Work Queue", "Work Orders", "Field Operations", "Capacity", "Scheduling", "Incidents",
                       "Exceptions", "Root Cause", "Corrective Actions", "Inspections", "Processes", "SOPs", "Checklists", "Operating Plans",
                       "Launch Readiness", "Business Continuity", "Continuous Improvement", "Control Tower", "Analytics", "Settings")),
    Module("services", "Click Services", "business", "sparkle", "Services offered through the ecosystem, bookings, field workforce and SLAs.", "foundation",
           resources=(R("service", "Service catalogue", CRUD), R("booking", "Bookings & reservations", ("view", "edit", "approve")),
                      R("field_worker", "Field workforce", CRUD)),
           submodules=("Service Directory", "Categories", "Providers", "Service Areas", "Pricing", "Availability", "Bookings",
                       "Assignments", "SLA", "Reviews", "Complaints", "Refunds", "Commission", "Field Workers", "Drivers", "Technicians"),
           includes=("Click Services", "Bookings & Reservations", "Field Workforce & Service Personnel")),
    Module("marketing", "Marketing", "business", "tag",
           "Demand generation and engagement: plans and programmes, campaigns and briefs, audiences with consent, content and brand, "
           "journeys, sponsored placements, partner and co-marketing, referrals, affiliates, events, attribution and ROI.",
           "live", path="/marketing", nav_requires=("marketing.campaign.view", "marketing.sponsored.view", "marketing.content.view"),
           resources=(R("campaign", "Campaigns", APPROVE + ("launch",)), R("sponsored", "Sponsored placements & auction", ("view", "configure", "approve")),
                      R("loyalty", "Loyalty, rewards & gift cards", ("view", "configure")), R("content", "Content, social & website", CRUD + ("approve",)),
                      R("plan", "Marketing plans & programmes", ("view", "manage", "approve")), R("audience", "Audiences & suppression", ("view", "manage")),
                      R("automation", "Journeys & automation", ("view", "manage")), R("analytics", "Marketing analytics & attribution", ("view", "export")),
                      R("settings", "Channels, caps, brand & emergency stop", ("view", "configure"))),
           submodules=("Marketing Home", "Calendar", "Plans", "Programmes", "Campaigns", "Briefs", "Audiences", "Suppression", "Content", "Brand",
                       "Journeys", "Email / SMS / Push / In-app", "Sponsored Placements", "Partner & Co-marketing", "Referrals", "Affiliates",
                       "Influencers", "Events", "Lead Forms", "Experiments", "Attribution", "ROI / CAC", "Abuse Flags", "Settings"),
           includes=("Marketing", "Advertising & Sponsored Marketplace", "Loyalty, Rewards & Gift Cards", "Social Media & Digital Presence",
                     "Content & Media", "Website & Digital Platforms")),
    Module("cx", "Customer Experience", "business", "help", "Customer and partner support, contact center, complaints and satisfaction.", "foundation",
           resources=(R("ticket", "Support tickets", ("view", "edit", "assign", "export")), R("call", "Calls & contact center", ("view", "manage")),
                      R("buddy", "Buddy feedback & learning", ("view", "manage"))),
           submodules=("Customer Support", "Partner Support", "Contact Center", "Tickets", "Live Chat", "Call Center", "IVR & Queues",
                       "Complaints", "Refund Requests", "Escalations", "SLA", "Customer Satisfaction", "Support Analytics"),
           includes=("Customer Experience & Support", "Call Assistance & Communications", "Support & Service Desk")),
    Module("projects", "Projects & Work", "business", "target",
           "Strategy to delivery: objectives, initiatives, portfolios, programs and projects; WBS, dependencies and critical path; stage gates, "
           "RAID, change control and baselines; resources, capacity and project time; budget vs actuals from Finance; health, benefits and closure.",
           "live", path="/projects", nav_requires=("projects.project.view", "projects.task.view", "projects.portfolio.view", "projects.timesheet.submit"),
           resources=(R("project", "Projects", CRUD + ("approve", "export")), R("portfolio", "Objectives, initiatives, portfolios & programs", ("view", "manage")),
                      R("task", "Tasks, deliverables & milestones", ("view", "create", "edit", "assign")), R("raid", "Risks, issues, assumptions & decisions", ("view", "manage")),
                      R("change", "Change requests", ("view", "create", "approve")), R("resource", "Resource requests & capacity", ("view", "request", "approve")),
                      R("budget", "Project budgets & financials", ("view", "manage"), sensitive=True),
                      R("timesheet", "Project time", ("submit", "approve", "export")), R("confidential", "Confidential projects", VIEW, sensitive=True),
                      R("analytics", "Portfolio analytics", ("view", "export")), R("settings", "Templates, scoring & automation", ("view", "configure"))),
           submodules=("Command Center", "My Work", "Objectives", "Initiatives", "Portfolios", "Programs", "Projects", "WBS", "Dependencies", "Critical Path",
                       "Stage Gates", "Deliverables", "RAID", "Change Requests", "Baselines", "Resources", "Capacity", "Time", "Budgets", "Status Reports",
                       "Benefits", "Lessons Learned", "Templates", "Settings")),
    Module("legal", "Legal & Contracts", "business", "scale",
           "The legal source of truth: requests and triage, contracts from draft to execution with versions, sign-offs and signatory controls, "
           "obligations with evidence, renewals, amendments and termination, legal matters and deadlines, external counsel, legal holds, IP and "
           "registrations, templates and the clause library.",
           "live", path="/legal", nav_requires=("legal.contract.view", "legal.request.create", "legal.matter.view", "legal.obligation.view"),
           resources=(R("contract", "Contracts", ("view", "create", "edit", "export")), R("request", "Legal requests", ("create", "manage")),
                      R("obligation", "Contract obligations", ("view", "manage")), R("matter", "Legal matters, deadlines & notices", ("view", "create", "manage")),
                      R("confidential", "Confidential contracts & matters", VIEW, sensitive=True), R("privileged", "Privileged legal material", VIEW, sensitive=True),
                      R("template", "Templates, clauses & contract types", ("view", "manage", "approve")), R("entity", "Legal entities & signatories", ("view", "manage")),
                      R("counsel", "External counsel & engagements", ("view", "manage")), R("hold", "Legal holds", ("view", "manage"), sensitive=True),
                      R("ip", "IP & registrations", ("view", "manage")), R("spend", "Legal spend references", VIEW, sensitive=True),
                      R("legal_signoff", "Legal sign-off", ("approve",)), R("business_signoff", "Business sign-off on contracts", ("approve",)),
                      R("finance_signoff", "Finance sign-off on contracts", ("approve",)), R("privacy_signoff", "Privacy sign-off on contracts", ("approve",)),
                      R("executive_signoff", "Executive sign-off on contracts", ("approve",)),
                      R("analytics", "Legal analytics", ("view", "export")), R("settings", "Legal settings", ("view", "configure"))),
           submodules=("Command Center", "Legal Requests", "Contracts", "Versions & Negotiation", "Approvals", "Signatures", "Obligations", "Renewals",
                       "Amendments", "Terminations", "Legal Matters", "Disputes & Litigation", "Deadlines", "Notices", "External Counsel", "Legal Holds",
                       "IP & Registrations", "Templates", "Clause Library", "Legal Entities", "Signatories", "Analytics", "Settings"),
           includes=("Legal & Contracts",)),
    Module("risk", "Risk, Compliance & Security", "business", "shield",
           "Enterprise risk, compliance, policies, internal controls, findings, security, third-party risk, resilience and governance.",
           "live", path="/risk", nav_requires=("risk.risk.view", "risk.compliance.view", "risk.policy.view", "risk.control.view", "risk.security.view",
                                               "risk.incident.view", "risk.incident.create", "risk.third_party.view", "risk.continuity.view", "risk.governance.view"),
           resources=(R("risk", "Risk register", CRUD + ("export",)), R("acceptance", "Risk acceptances", ("view", "create", "approve")),
                      R("appetite", "Risk appetite & tolerance", ("view", "manage", "approve")), R("kri", "Key risk indicators", ("view", "manage")),
                      R("compliance", "Frameworks, requirements & obligations", ("view", "create", "edit")),
                      R("policy", "Policies & standards", ("view", "create", "edit", "approve")), R("control", "Internal controls", ("view", "create", "edit")),
                      R("control_test", "Control tests", ("view", "create", "manage", "approve")), R("evidence", "Compliance evidence", ("view", "create", "approve")),
                      R("assessment", "External, regulatory & security assessments", ("view", "create", "manage")),
                      R("finding", "Findings", ("view", "create", "edit", "approve")), R("action", "Corrective & preventive actions", ("view", "manage", "approve")),
                      R("exception", "Exceptions & waivers", ("view", "create", "approve")), R("security", "Security assets, data inventory & threats", ("view", "manage")),
                      R("vulnerability", "Vulnerabilities", ("view", "create", "manage", "approve")), R("alert", "Security alerts", ("view", "manage")),
                      R("incident", "Security incidents", ("view", "create", "manage", "approve")),
                      R("investigation", "Incident investigation & forensic detail", VIEW, sensitive=True),
                      R("restricted", "Restricted & highly restricted GRC records", VIEW, sensitive=True),
                      R("third_party", "Third-party risk", ("view", "manage", "approve")), R("continuity", "Business continuity & resilience", ("view", "manage", "approve")),
                      R("crisis", "Crisis management", ("view", "manage")), R("governance", "Governance, committees & decisions", ("view", "manage")),
                      R("fraud", "Fraud & trust-safety cases", ("view", "edit", "approve")), R("quality", "Quality", CRUD),
                      R("analytics", "Risk & compliance analytics", ("view", "export")), R("settings", "Risk & compliance settings", ("view", "configure"))),
           submodules=("Command Center", "Risk Register", "Risk Appetite", "KRIs", "Risk Acceptances", "Frameworks", "Requirements", "Regulatory Obligations",
                       "Policies", "Internal Controls", "Control Testing", "Evidence", "Assessments", "Findings", "Corrective Actions", "Exceptions",
                       "Certifications", "Security Assets", "Data Inventory", "Threats", "Vulnerabilities", "Security Alerts", "Security Incidents",
                       "Third-Party Risk", "Business Continuity", "Recovery Tests", "Crisis Management", "Governance", "Awareness", "Analytics", "Settings"),
           includes=("Risk, Compliance & Security", "Trust, Safety & Fraud", "Quality Management", "Corporate Governance")),
    Module("assurance", "Audit & Assurance", "business", "scan",
           "Independent assurance: audit universe, risk-based plans, engagements, programs and fieldwork, evidence and working papers, findings with "
           "management responses, corrective-action validation, reports and the audit committee.",
           "live", path="/assurance", nav_requires=("assurance.engagement.view", "assurance.universe.view", "assurance.plan.view", "assurance.committee.view"),
           resources=(R("universe", "Audit universe", ("view", "manage")), R("plan", "Annual audit plans", ("view", "create", "edit", "approve")),
                      R("engagement", "Audit engagements", ("view", "create", "edit", "approve", "export")),
                      R("fieldwork", "Programs, procedures, requests & sampling", ("view", "manage")),
                      R("workpaper", "Working papers & interview notes", ("view", "manage", "review"), sensitive=True),
                      R("evidence", "Audit evidence", ("view", "review")), R("finding", "Audit findings", ("view", "create", "edit", "approve", "export")),
                      R("action", "Audit corrective actions & validation", ("view", "manage", "validate")), R("extension", "Finding due-date extensions", ("approve",)),
                      R("report", "Audit reports", ("view", "create", "approve")), R("confidential", "Confidential audit engagements", VIEW, sensitive=True),
                      R("auditor", "Auditors, skills & independence", ("view", "manage")), R("committee", "Audit committee", ("view", "manage", "approve")),
                      R("quality", "Audit quality review", ("review",)), R("analytics", "Audit analytics", ("view", "export")),
                      R("settings", "Audit methodology & settings", ("view", "configure"))),
           submodules=("Command Center", "Audit Universe", "Coverage", "Annual Plans", "Engagements", "Programs & Procedures", "Evidence Requests", "Evidence",
                       "Working Papers", "Sampling", "Interviews", "Findings", "Corrective Actions", "Follow-up & Validation", "Reports", "Audit Committee",
                       "Auditors", "Analytics", "Methodology", "Settings"),
           includes=("Internal Audit", "External & Regulatory Audit Coordination", "Third-Party Audits")),

    # ---- PLATFORM ----
    Module("payments", "Payments & Settlements", "platform", "card", "Payment transactions, partner payouts, commission, refunds, reconciliation, billing.", "foundation",
           resources=(R("transaction", "Payment transactions", ("view", "export")), R("settlement", "Settlements & payouts", APPROVE),
                      R("refund", "Refunds & chargebacks", APPROVE), R("billing", "Billing & subscriptions", ("view", "configure"))),
           submodules=("Payment Accounts", "Transactions", "Settlements", "Partner Payouts", "Commission", "Refunds", "Chargebacks",
                       "Reconciliation", "Gateways", "Billing & Subscriptions", "Revenue Streams", "Revenue Recognition"),
           includes=("Treasury & Payments", "Billing & Subscription Management", "Revenue & Commission Management")),
    Module("analytics", "Analytics & BI", "platform", "chart",
           "Governed analytics: one semantic layer for every KPI, certified definitions with versions, dashboards and reports calculated for each "
           "reader, self-service exploration, data catalog, quality, freshness and reconciliation, forecasts, scenarios, insights and Ask Data.",
           "live", path="/analytics", nav_requires=("analytics.business.view", "analytics.kpi.view", "analytics.dashboard.view", "analytics.report.view",
                                                    "analytics.catalog.view"),
           resources=(R("business", "Executive overview", VIEW), R("report", "Reports", ("view", "create", "export", "approve")),
                      R("kpi", "KPIs & metric definitions", ("view", "manage", "approve")), R("dashboard", "Dashboards", ("view", "create", "edit")),
                      R("explore", "Self-service exploration & Ask Data", ("view", "export")), R("catalog", "Data catalog & lineage", ("view", "manage", "certify")),
                      R("quality", "Data quality", ("view", "manage")), R("forecast", "Forecasts & scenarios", ("view", "manage")),
                      R("insight", "Insights & decision log", ("view", "manage")), R("restricted", "Restricted analytics assets", VIEW, sensitive=True),
                      R("workspace", "Analytics workspaces", ("view", "manage")), R("settings", "Analytics settings & jobs", ("view", "configure"))),
           submodules=("Command Center", "Executive Overview", "Click Financials", "KPI Center", "Metric Definitions", "Dashboards", "Reports",
                       "Schedules", "Explore", "Ask Data", "Forecasts", "Scenarios", "Insights", "Decision Log", "Data Catalog", "Data Quality",
                       "Freshness & Reconciliation", "Alerts", "Workspaces", "Settings"),
           includes=("Analytics & Business Intelligence", "Executive Intelligence", "Strategy & Performance")),
    Module("ai", "AI & Automation", "platform", "sparkle",
           "Governed AI and automation: Business AI that inherits your permissions, an AI analyst over governed KPIs, agents limited to what both "
           "they and you may do, recommendations that become tasks or approvals, catalog-only automations with dry runs, versions, approval, "
           "limits, exceptions and an emergency stop — every request and run logged.",
           "live", path="/ai", nav_requires=("ai.assistant.view", "ai.automation.view", "ai.governance.view", "ai.usage.view"),
           resources=(R("assistant", "Business AI", ("view",)), R("automation", "Automations & rules", ("view", "create", "edit", "approve", "configure")),
                      R("run", "Automation runs & exceptions", ("view", "manage")), R("agent", "AI agents", ("view", "use", "manage", "approve")),
                      R("recommendation", "AI recommendations", ("view", "manage")), R("model", "AI providers, models & capabilities", ("view", "manage")),
                      R("governance", "AI governance, evaluations & incidents", ("view", "manage")), R("emergency", "Emergency stop", ("view", "manage")),
                      R("usage", "AI usage & cost", VIEW), R("settings", "AI & automation settings", ("view", "configure"))),
           submodules=("Overview", "Ask Business OS", "AI Analyst", "Agents", "Recommendations", "Automations", "Automation Builder", "Templates",
                       "Runs", "Exceptions", "Process Intelligence", "AI Governance", "Models & Providers", "Evaluations", "Incidents", "Request Log",
                       "Usage & Cost", "Emergency Stop", "Settings")),
    Module("documents", "Documents & Knowledge", "platform", "book",
           "Controlled documents with stable numbers, versions, classification and approval; the knowledge base, SOPs and business glossary; "
           "records management with retention, legal holds and approved disposition; permission-aware search and Ask Knowledge that answers "
           "only from approved, published sources.",
           "live", path="/documents", nav_requires=("documents.document.view",),
           resources=(R("document", "Documents", CRUD + ("approve", "publish", "share", "archive")),
                      R("confidential", "Confidential & restricted documents", VIEW, sensitive=True),
                      R("knowledge", "Knowledge base, SOPs & glossary", ("view", "create", "edit", "approve")),
                      R("record", "Records, retention, legal holds & disposition", ("view", "manage", "dispose")),
                      R("request", "Document requests", ("view", "manage")), R("template", "Templates & generation", ("view", "create", "approve", "use")),
                      R("settings", "Document types, taxonomy & settings", ("view", "configure"))),
           submodules=("Documents Home", "Library", "My Documents", "Shared With Me", "Favorites", "Files Across Modules", "Document Requests", "Reviews",
                       "Templates", "Knowledge Base", "SOPs", "Ask Knowledge", "Policies", "Glossary", "Knowledge Feedback", "Knowledge Quality",
                       "Records", "Retention", "Legal Holds", "Disposition", "Search", "Document Types", "Taxonomy", "Shares & Links", "Usage",
                       "Settings"),
           includes=("Documents & Knowledge",)),
    Module("audit", "Audit", "platform", "history", "Who did what, when, and what changed. Append-only.", "live", path="/settings/audit",
           resources=(R("event", "Audit events", ("view", "export")), R("sensitive", "Sensitive audit events", VIEW, sensitive=True))),
    Module("communications", "Communications", "platform", "send",
           "Messaging, team channels, governed announcements, meetings, formal correspondence, approved templates, controlled broadcasts and "
           "per-recipient delivery tracking across in-app, email, SMS, push and WhatsApp — with preferences, moderation and emergency messaging.",
           "live", path="/communications", nav_requires=("communications.message.create", "communications.channel.view", "communications.announcement.view",
                                                         "communications.delivery.view"),
           resources=(R("announcement", "Announcements", CRUD + ("approve",)), R("channel", "Channels & providers", ("view", "configure")),
                      R("message", "Messages", ("create", "moderate")), R("content", "Review other people's conversations", ("review",), sensitive=True),
                      R("meeting", "Meetings", ("view", "create", "manage")), R("correspondence", "Formal correspondence", ("view", "create", "approve")),
                      R("template", "Communication templates", ("view", "create", "approve")),
                      R("broadcast", "Broadcasts", ("view", "create", "approve", "send")), R("emergency", "Emergency communication", ("send",), sensitive=True),
                      R("delivery", "Delivery logs & health", ("view",)), R("settings", "Communications settings", ("view", "configure"))),
           submodules=("Unified Inbox", "Direct Messages", "Group Conversations", "Team Channels", "Threads & Mentions", "Internal Notes",
                       "Announcements & Acknowledgement", "Emergency Communication", "Meetings & Minutes", "Formal Correspondence", "Templates",
                       "Broadcasts", "Delivery Tracking", "Channels & Providers", "Preferences & Quiet Hours", "Moderation", "Communication History"),
           includes=("Communications", "Customer & Partner Communications")),
    Module("technology", "Technology", "platform", "device", "IT assets, platform operations, APIs and developer platform.", "foundation",
           resources=(R("asset", "IT assets & licences", CRUD), R("platform", "Platform operations", ("view", "manage")),
                      R("api", "APIs & developer platform", ("view", "configure"))),
           submodules=("IT Assets", "Devices", "Software & Licences", "IT Tickets", "Servers & Databases", "Deployments", "Monitoring",
                       "Logs", "Backups", "Disaster Recovery", "API Management", "OAuth", "Rate Limits", "Sandbox"),
           includes=("IT & Internal Technology", "Infrastructure & Platform Operations", "API & Developer Platform")),

    # ---- ADMINISTRATION ----
    Module("organization", "Organization", "administration", "building", "Company, business units, locations, departments and teams.", "live", path="/settings/organization",
           resources=(R("unit", "Units & locations", ("view", "create", "edit", "manage")), R("department", "Departments & teams", ("view", "create", "edit", "manage"))),
           includes=("Locations / Branches",)),
    Module("identity", "Users", "administration", "user", "Accounts, invitations, suspension and sessions.", "live", path="/settings/users",
           resources=(R("user", "User accounts", ("view", "create", "edit", "manage"), sensitive=True),
                      R("service_account", "Service accounts", ("view", "manage"), sensitive=True),
                      R("security", "Security events, sessions & sign-in risk", ("view", "manage"), sensitive=True))),
    Module("access", "Identity & Access", "administration", "key",
           "Who can do what, where: roles, packages, requests, reviews, segregation of duties, emergency access and effective-access tools.",
           "live", path="/access",
           nav_requires=("access.role.view", "access.analysis.view", "access.package.view", "access.review.view", "access.sod.view",
                         "access.emergency.view", "access.emergency.create", "identity.user.view"),
           resources=(R("role", "Roles", ("view", "create", "edit", "delete", "assign"), sensitive=True),
                      R("package", "Access packages", ("view", "manage")),
                      R("request", "Access requests", ("view", "create", "approve")),
                      R("review", "Access reviews & certification", ("view", "manage")),
                      R("analysis", "Effective access, who-has-access, simulator & role comparison", ("view",)),
                      R("sod", "Segregation of duties (rules & exceptions)", ("view", "configure", "approve"), sensitive=True),
                      R("emergency", "Emergency (break-glass) access", ("view", "create", "manage"), sensitive=True)),
           submodules=("Identity Directory", "Service Accounts", "Role Directory", "Role Comparison", "Access Packages", "Access Requests",
                       "Temporary Access", "Delegations", "Access Reviews", "Approval Authority", "Effective Access", "Permission Simulator",
                       "Who Has Access", "Segregation of Duties", "Privileged Access", "Emergency Access", "Security Events", "Orphaned & Unused Access")),
    Module("workflows", "Workflows", "administration", "flow", "Approval policies, levels, limits and escalation.", "live", path="/settings/workflows",
           nav_requires=("workflows.policy.view", "workflows.policy.configure"),
           resources=(R("policy", "Approval policies", ("view", "configure")), R("request", "Approval requests", ("view", "create")),
                      R("task", "Tasks", ("view", "assign")))),
    Module("integrations", "Integrations", "administration", "plug",
           "How Click connects its systems and external systems: connectors and connections, APIs and clients, events and webhooks, data sync, "
           "mapping and reconciliation, monitoring.", "live", path="/integrations",
           nav_requires=("integrations.integration.view", "integrations.monitor.view"),
           resources=(R("integration", "Integrations", ("view", "configure", "approve"), sensitive=True),
                      R("connection", "Connections & authentication", ("view", "manage"), sensitive=True),
                      R("api", "APIs & API clients", ("view", "manage"), sensitive=True),
                      R("event", "Events & deliveries", ("view", "manage", "replay")),
                      R("webhook", "Webhook endpoints", ("view", "manage"), sensitive=True),
                      R("sync", "Data sync, mapping & reconciliation", ("view", "run", "manage")),
                      R("monitor", "Monitoring & logs", VIEW)),
           submodules=("Integration Home", "Connector Catalog", "Integrations", "Dependency Map", "Connections", "API Catalog", "API Clients",
                       "Event Catalog", "Event Stream", "Subscriptions", "Webhook Endpoints", "Deliveries & Dead Letters", "Incoming Calls", "Mappings",
                       "Sync Jobs", "Conflicts", "Reconciliation", "Monitoring", "Logs", "Test Console")),
    Module("system", "Administration & System Settings", "administration", "settings",
           "How Business OS is configured, governed, secured and maintained: settings, changes, feature flags, modules, customization, health, "
           "jobs, maintenance and credentials.", "live", path="/administration",
           nav_requires=("system.health.view", "system.settings.view", "system.flag.view", "system.customization.view", "system.maintenance.view",
                         "system.job.view", "system.credential.view"),
           resources=(R("health", "System health", VIEW), R("settings", "Settings & configuration changes", ("view", "configure", "approve"), sensitive=True),
                      R("flag", "Feature flags", ("view", "manage")), R("module", "Module enablement", ("view", "manage"), sensitive=True),
                      R("customization", "Custom fields, picklists & layouts", ("view", "manage", "approve")),
                      R("maintenance", "Maintenance windows", ("view", "manage")),
                      R("credential", "Certificates & credentials (references only)", ("view", "manage"), sensitive=True),
                      R("job", "Jobs & queues", ("view", "run")), R("diagnostics", "Diagnostics", VIEW),
                      R("configuration", "Configuration export & import", ("export", "import"), sensitive=True)),
           submodules=("Administration Home", "Settings & Inheritance", "Change Management", "Numbering", "Module Enablement", "Feature Flags",
                       "Module Settings Directory", "Custom Fields", "Picklists", "Form Layouts", "System Health", "Jobs & Queues", "Maintenance",
                       "Certificates & Credentials", "Diagnostics", "Export, Import & Drift", "Change History")),
)

MODULE_BY_KEY = {m.key: m for m in MODULES}

# What makes someone an administrator (for the "Administrator" sign-in path and admin badges). Raising requests or
# assigning tasks lives in the workflows module too, but that is everyday work, not administration.
ADMIN_CODE_PREFIXES = ("organization.", "identity.", "access.role.", "access.package.", "access.review.", "access.analysis.", "access.sod.",
                       "access.emergency.", "workflows.policy.", "integrations.", "system.", "audit.")
# Requesting access for yourself ("access.request.create") and managers approving their reports' requests are everyday
# work, not administration: they never make someone an administrator or put Identity & Access in their sidebar.


def is_admin_code(code: str) -> bool:
    return code.startswith(ADMIN_CODE_PREFIXES)
GROUPS = (("core", "Core"), ("business", "Business"), ("platform", "Platform"), ("administration", "Administration"))


def all_permissions() -> dict[str, tuple[Module, Resource, str]]:
    out = {}
    for module in MODULES:
        for res in module.resources:
            for action in res.actions:
                out[f"{module.key}.{res.key}.{action}"] = (module, res, action)
    return out


PERMISSIONS = all_permissions()


def is_known(code: str) -> bool:
    return code in PERMISSIONS


def is_sensitive(code: str) -> bool:
    entry = PERMISSIONS.get(code)
    return bool(entry and entry[1].sensitive)


def sync_permissions(using: str = "default") -> None:
    """Mirror the catalogue into the Permission table. Removed codes are deactivated, never deleted (roles keep history)."""
    from .models import Permission

    existing = {p.code: p for p in Permission.objects.using(using).all()}
    for code, (module, res, action) in PERMISSIONS.items():
        label = f"{action.capitalize()} · {res.label}"
        p = existing.get(code)
        if p is None:
            Permission.objects.using(using).create(code=code, module=module.key, resource=res.key, action=action,
                                                   label=label, sensitive=res.sensitive)
        elif (p.label, p.sensitive, p.is_active) != (label, res.sensitive, True):
            p.label, p.sensitive, p.is_active = label, res.sensitive, True
            p.save(using=using, update_fields=["label", "sensitive", "is_active", "updated_at"])
    Permission.objects.using(using).exclude(code__in=PERMISSIONS.keys()).filter(is_active=True).update(is_active=False)
