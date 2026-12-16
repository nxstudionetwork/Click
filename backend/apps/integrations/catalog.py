"""The Integrations catalog: providers (the external company), connectors (the reusable capability), the event catalog
(owner, schema, version, PII) and Click's own API catalog. Code-defined so every environment agrees; organizations
add their own connections, integrations, event types and APIs on top.

`server` on a connector names the server setting that makes it live in this deployment (configured on the server,
never in the browser); `sandbox` connectors can always be exercised with simulated responses."""

from __future__ import annotations

from dataclasses import dataclass, field

CATEGORIES = ["payments", "banking", "accounting", "tax", "erp", "crm", "hr", "procurement", "inventory", "logistics", "communication", "email",
              "sms", "push", "identity", "storage", "analytics", "ai", "maps", "travel", "food", "commerce", "marketplace", "government",
              "developer"]


@dataclass(frozen=True)
class Provider:
    key: str
    name: str
    website: str = ""
    region: str = "India"


@dataclass(frozen=True)
class Connector:
    key: str
    name: str
    provider: str
    category: str
    operations: tuple = ()
    auth: tuple = ("api_key",)
    events: tuple = ()
    entities: tuple = ()  # Click entities it can map
    environments: tuple = ("sandbox", "staging", "production")
    version: str = "1.0"
    status: str = "available"  # available | beta | deprecated
    security: tuple = ()
    docs: str = ""
    server: str = ""  # server setting that configures the live connector here
    financial: bool = False
    personal_data: bool = False
    internal: bool = False
    tags: tuple = field(default_factory=tuple)


PROVIDERS = {p.key: p for p in [
    Provider("click", "Click (internal)", "https://click.in"),
    Provider("razorpay", "Razorpay", "https://razorpay.com"),
    Provider("msg91", "MSG91", "https://msg91.com"),
    Provider("sendgrid", "Twilio SendGrid", "https://sendgrid.com", "Global"),
    Provider("google", "Google", "https://cloud.google.com", "Global"),
    Provider("tally", "Tally Solutions", "https://tallysolutions.com"),
    Provider("zoho", "Zoho", "https://zoho.com"),
    Provider("shiprocket", "Shiprocket", "https://shiprocket.in"),
    Provider("delhivery", "Delhivery", "https://delhivery.com"),
    Provider("icici", "ICICI Bank", "https://icicibank.com"),
    Provider("gstn", "GST Network (via GSP)", "https://gst.gov.in"),
    Provider("mixpanel", "Mixpanel", "https://mixpanel.com", "Global"),
    Provider("okta", "Okta", "https://okta.com", "Global"),
    Provider("aws", "Amazon Web Services", "https://aws.amazon.com", "Global"),
    Provider("anthropic", "Anthropic", "https://anthropic.com", "Global"),
    Provider("whatsapp", "WhatsApp Business (Meta)", "https://business.whatsapp.com", "Global"),
    Provider("fcm", "Firebase Cloud Messaging", "https://firebase.google.com", "Global"),
    Provider("generic", "Any system", ""),
]}

CONNECTORS = {c.key: c for c in [
    Connector("razorpay", "Razorpay payments", "razorpay", "payments", ("create_order", "capture", "refund", "settlements"), ("api_key", "hmac"),
              ("payment.completed", "payment.failed", "refund.created", "settlement.processed"), ("payment",), server="CLICK_PAYMENT_PROVIDER",
              security=("Signed webhooks (HMAC-SHA256)", "PCI scope stays with the provider"), docs="https://razorpay.com/docs/api/", financial=True,
              personal_data=True),
    Connector("msg91-sms", "MSG91 SMS & OTP", "msg91", "sms", ("send_sms", "send_otp", "delivery_report"), ("api_key",), ("message.delivered",),
              server="CLICK_SMS_PROVIDER", docs="https://docs.msg91.com", personal_data=True),
    Connector("whatsapp", "WhatsApp Business", "whatsapp", "communication", ("send_template", "receive_message"), ("oauth2", "hmac"),
              ("message.delivered", "message.received"), status="beta", personal_data=True),
    Connector("sendgrid", "SendGrid email", "sendgrid", "email", ("send_email", "events"), ("api_key", "hmac"), ("message.delivered", "message.bounced"),
              docs="https://docs.sendgrid.com", personal_data=True),
    Connector("fcm", "Push notifications", "fcm", "push", ("send_push",), ("certificate",), personal_data=True),
    Connector("google-maps", "Google Maps Platform", "google", "maps", ("geocode", "distance_matrix", "places"), ("api_key",),
              docs="https://developers.google.com/maps"),
    Connector("tally", "Tally accounting export", "tally", "accounting", ("export_vouchers", "import_ledgers"), ("basic",), (),
              ("supplier", "customer", "journal"), financial=True),
    Connector("zoho-books", "Zoho Books", "zoho", "accounting", ("contacts", "invoices", "payments"), ("oauth2",), ("invoice.updated",),
              ("customer", "supplier", "invoice"), financial=True, personal_data=True),
    Connector("zoho-crm", "Zoho CRM", "zoho", "crm", ("contacts", "leads", "deals"), ("oauth2",), ("contact.updated",), ("customer", "lead"),
              personal_data=True),
    Connector("shiprocket", "Shiprocket logistics", "shiprocket", "logistics", ("create_shipment", "track", "rates"), ("api_key", "hmac"),
              ("shipment.dispatched", "shipment.delivered"), ("order", "shipment"), personal_data=True),
    Connector("delhivery", "Delhivery logistics", "delhivery", "logistics", ("create_shipment", "track"), ("api_key",), ("shipment.dispatched",),
              ("order", "shipment"), personal_data=True),
    Connector("icici-banking", "ICICI corporate banking", "icici", "banking", ("statement", "payouts", "balance"), ("certificate", "oauth2"),
              ("statement.available",), ("bank_transaction",), status="beta", financial=True,
              security=("Mutual TLS", "IP allow-list", "Two-person approval for payouts")),
    Connector("gst-gsp", "GST e-invoicing (GSP)", "gstn", "tax", ("generate_irn", "eway_bill", "gstin_lookup"), ("oauth2",), (), ("invoice", "supplier"),
              financial=True),
    Connector("mixpanel", "Mixpanel analytics", "mixpanel", "analytics", ("track", "export"), ("api_key",), (), (), personal_data=True),
    Connector("okta-scim", "Okta SSO & SCIM", "okta", "identity", ("sso", "scim_users", "scim_groups"), ("oauth2",), ("user.provisioned",), ("employee",),
              personal_data=True),
    Connector("s3", "Amazon S3 storage", "aws", "storage", ("put_object", "get_object"), ("api_key",), ()),
    Connector("sftp", "SFTP file exchange", "generic", "developer", ("upload", "download", "list"), ("sftp_key",), (), ("product", "inventory_item")),
    Connector("anthropic", "Claude (Business AI)", "anthropic", "ai", ("messages",), ("api_key",), (), server="CLICK_AI_PROVIDER"),
    Connector("webhook", "Generic webhook", "generic", "developer", ("receive", "send"), ("hmac",), ()),
    Connector("rest", "Generic REST API", "generic", "developer", ("request",), ("api_key", "oauth2", "basic"), (), ("customer", "supplier", "product")),
    Connector("click-apps", "Click customer & partner apps", "click", "marketplace", ("orders", "payments", "partners"), ("none",),
              ("order.created", "order.completed", "order.cancelled", "payment.completed", "partner.approved"), ("order", "partner"), internal=True,
              personal_data=True),
]}

# Click entities that integrations can map (the owning module stays the source of truth).
ENTITIES = {
    "customer": ("Customer", "customers"), "partner": ("Partner", "partners"), "supplier": ("Supplier", "procurement"),
    "product": ("Product", "catalog"), "inventory_item": ("Inventory item", "inventory"), "order": ("Order", "orders"),
    "invoice": ("Invoice", "finance"), "payment": ("Payment", "payments"), "journal": ("Journal", "finance"), "employee": ("Employee", "people"),
    "lead": ("Lead", "sales"), "shipment": ("Shipment", "supplychain"), "bank_transaction": ("Bank transaction", "finance"),
}

TRANSFORMS = {
    "trim": "Trim spaces", "upper": "Upper case", "lower": "Lower case", "title": "Title case", "digits": "Digits only", "phone_in": "Indian phone (+91)",
    "paise_to_rupees": "Paise → rupees", "rupees_to_paise": "Rupees → paise", "date_iso": "Date (YYYY-MM-DD)", "bool": "Yes / no",
}

# The event catalog: key → (name, owner module, fields, required, PII fields, financial)
EVENTS = {
    "customer.created": ("Customer created", "customers", {"customer_id": "string", "city": "string", "email": "string", "phone": "string"},
                         ["customer_id"], ["email", "phone"], False),
    "customer.updated": ("Customer updated", "customers", {"customer_id": "string", "changed": "list"}, ["customer_id"], [], False),
    "partner.approved": ("Partner approved", "partners", {"partner_id": "string", "type": "string", "city": "string"}, ["partner_id"], [], False),
    "order.created": ("Order created", "orders", {"order_id": "string", "store": "string", "amount": "number", "city": "string"}, ["order_id"], [], False),
    "order.completed": ("Order completed", "orders", {"order_id": "string", "amount": "number"}, ["order_id"], [], False),
    "order.cancelled": ("Order cancelled", "orders", {"order_id": "string", "reason": "string"}, ["order_id"], [], False),
    "payment.completed": ("Payment completed", "payments", {
        "payment_id": "string", "order_id": "string", "transaction_value": "number", "customer_payment": "number", "partner_amount": "number",
        "click_commission": "number", "click_platform_fee": "number", "taxes": "number", "gateway_fee": "number", "net_payable": "number"},
        ["payment_id", "customer_payment"], [], True),
    "payment.failed": ("Payment failed", "payments", {"payment_id": "string", "reason": "string"}, ["payment_id"], [], True),
    "refund.created": ("Refund created", "payments", {"refund_id": "string", "payment_id": "string", "amount": "number"}, ["refund_id", "amount"], [], True),
    "settlement.processed": ("Settlement processed", "finance", {"settlement_id": "string", "gross": "number", "fees": "number", "net": "number"},
                             ["settlement_id"], [], True),
    "inventory.updated": ("Inventory updated", "inventory", {"item": "string", "location": "string", "on_hand": "number"}, ["item"], [], False),
    "shipment.dispatched": ("Shipment dispatched", "supplychain", {"shipment_id": "string", "carrier": "string", "awb": "string"}, ["shipment_id"], [], False),
    "shipment.delivered": ("Shipment delivered", "supplychain", {"shipment_id": "string"}, ["shipment_id"], [], False),
    "project.created": ("Project created", "projects", {"project_id": "string", "name": "string"}, ["project_id"], [], False),
    "employee.joined": ("Employee joined", "people", {"employee_id": "string", "department": "string", "email": "string"}, ["employee_id"], ["email"], False),
    "lead.created": ("Lead created", "sales", {"lead": "string"}, ["lead"], [], False),
    "opportunity.created": ("Opportunity created", "sales", {"opportunity": "string"}, ["opportunity"], [], False),
    "campaign.approved": ("Campaign approved", "marketing", {"campaign": "string"}, ["campaign"], [], False),
    "location.created": ("Location created", "locations", {"location": "string"}, ["location"], [], False),
    "branch.opened": ("Branch opened", "locations", {"branch": "string"}, ["branch"], [], False),
    "operation.created": ("Operation created", "operations", {"work": "string"}, ["work"], [], False),
    "sla.breached": ("SLA breached", "operations", {"work": "string"}, ["work"], [], False),
    "incident.created": ("Operational incident created", "operations", {"incident": "string"}, ["incident"], [], False),
}

# Click's API catalog (seeded per organization; versions and deprecation are managed in the register)
APIS = [
    ("orders", "Orders API", "/api/v1/orders", "orders", "partner", ["orders.read", "orders.write"], 120),
    ("catalog", "Catalog & menus API", "/api/v1/catalog", "catalog", "partner", ["catalog.read", "catalog.write"], 240),
    ("inventory", "Inventory API", "/api/v1/os/inventory", "inventory", "internal", ["inventory.read", "inventory.write"], 120),
    ("payments", "Payments API", "/api/v1/payments", "payments", "internal", ["payments.read"], 60),
    ("partners", "Partner onboarding API", "/api/v1/partners", "partners", "partner", ["partners.read", "partners.write"], 60),
    ("finance", "Finance export API", "/api/v1/os/finance", "finance", "internal", ["finance.read"], 30),
    ("events", "Events & webhooks API", "/api/v1/os/integrations", "integrations", "partner", ["events.read", "webhooks.manage"], 120),
]
SCOPES = sorted({s for a in APIS for s in a[5]})
