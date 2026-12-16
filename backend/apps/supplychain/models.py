"""
Click Business OS — Module 7: Supply Chain & Logistics. The orchestration layer for movement:

    where things come from and go to (SupplyNode — references warehouses, suppliers, partners; never copies them)
    → who moves them (Carrier, Vehicle, driver reference — a carrier is not an employee, a partner or a supplier
      unless that relationship is explicit)
    → each movement (Shipment: goods owner ≠ operator ≠ carrier ≠ customer ≠ Click, all explicit)
    → what happened (TrackingEvent — idempotent per event id; EtaChange — predictions flagged; DeliveryAttempt + proof)
    → what it cost (LogisticsCost — operational data; Finance posts)
    → what went wrong (LogisticsException with responsible party, SupplyRisk, Scenario simulations)

Source of truth elsewhere: purchase orders (Procurement), stock (Inventory), customer orders (Orders), partners
(partners app), accounting (Finance), files (Documents). No fake tracking, sensors, traffic or routing intelligence.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

ZERO = Decimal("0")
MONEY = {"max_digits": 16, "decimal_places": 2, "default": ZERO}

PARTY = [("click", "Click"), ("partner", "Partner"), ("supplier", "Supplier"), ("carrier", "Carrier / 3PL"), ("customer", "Customer"),
         ("third_party", "Other third party")]
RESPONSIBLE = [("click", "Click"), ("partner", "Partner"), ("carrier", "Carrier"), ("warehouse", "Warehouse"), ("supplier", "Supplier"),
               ("customer", "Customer"), ("external", "External disruption"), ("unknown", "Not yet determined")]


class ScPolicy(BaseModel):
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="sc_policy")
    default_delivery_hours = models.PositiveSmallIntegerField(default=48)
    max_attempts = models.PositiveSmallIntegerField(default=3)
    otp_above_value = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("2000"), help_text="Deliveries of goods worth more need OTP or signature.")
    reattempt_cost_approval = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("500"))
    eta_slip_minutes = models.PositiveIntegerField(default=60, help_text="ETA moving later by more than this raises an exception.")
    tracking_silence_hours = models.PositiveSmallIntegerField(default=12)
    inbound_grace_days = models.PositiveSmallIntegerField(default=1)
    planner_not_approver = models.BooleanField(default=True)


class TransportMode(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=60)
    max_weight_kg = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="sc_mode_unique")]


class SupplyNode(BaseModel):
    """A place in the network. Warehouses, suppliers and partners are referenced, never duplicated."""

    class Kind(models.TextChoices):
        SUPPLIER = "supplier", "Supplier site"
        MANUFACTURER = "manufacturer", "Manufacturer"
        WAREHOUSE = "warehouse", "Warehouse"
        FULFILLMENT = "fulfillment", "Fulfillment center"
        DARK_STORE = "dark_store", "Dark store"
        STORE = "store", "Store / center"
        PARTNER = "partner", "Partner facility"
        THREE_PL = "3pl", "3PL facility"
        CROSS_DOCK = "cross_dock", "Cross-dock"
        HUB = "hub", "Logistics hub"
        CUSTOMER_ZONE = "customer_zone", "Customer delivery zone"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=24)
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=14, choices=Kind.choices)
    warehouse = models.OneToOneField("inventory.Warehouse", on_delete=models.PROTECT, null=True, blank=True, related_name="sc_node")
    supplier = models.ForeignKey("procurement.Supplier", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    owner_kind = models.CharField(max_length=12, choices=PARTY, default="click")
    operator_kind = models.CharField(max_length=12, choices=PARTY, default="click")
    operator_name = models.CharField(max_length=150, blank=True)
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    address = models.CharField(max_length=300, blank=True)
    capacity_per_day = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, help_text="Shipments / units per day.")
    services = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="sc_node_code_unique")]
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Carrier(BaseModel):
    """A company or network that moves goods. Commercial terms come from Procurement (supplier + contract) when Click
    buys the service; a marketplace courier / driver partner is linked to the partners app. Never an employee."""

    class Kind(models.TextChoices):
        COMPANY = "company", "Courier / transport company"
        THREE_PL = "3pl", "Third-party logistics provider"
        PARTNER_NETWORK = "partner_network", "Click partner network (drivers / couriers)"
        OWN_FLEET = "own_fleet", "Click-operated fleet"
        SUPPLIER_DELIVERY = "supplier_delivery", "Supplier-managed delivery"
        PARTNER_DELIVERY = "partner_delivery", "Partner-managed delivery"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=24)
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=18, choices=Kind.choices)
    supplier = models.ForeignKey("procurement.Supplier", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
                                 help_text="When Click buys this carrier's services (bills go through Procurement / Finance).")
    contract = models.ForeignKey("procurement.ProcurementContract", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    modes = models.JSONField(default=list, blank=True)
    service_areas = models.JSONField(default=list, blank=True, help_text="Cities / states / PIN prefixes served.")
    contact_name = models.CharField(max_length=120, blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    contact_email = models.EmailField(blank=True)
    daily_capacity = models.PositiveIntegerField(null=True, blank=True)
    insurance_expiry = models.DateField(null=True, blank=True)
    tracking_integration = models.CharField(max_length=60, blank=True, help_text="Configured integration key; empty = manual / scan updates only.")
    status = models.CharField(max_length=12, choices=[("pending", "Pending approval"), ("active", "Active"), ("suspended", "Suspended"),
                                                      ("inactive", "Inactive")], default="pending")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="sc_carrier_code_unique")]
        ordering = ["name"]

    def __str__(self):
        return self.name


class ServiceLevel(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=24)
    name = models.CharField(max_length=80)
    carrier = models.ForeignKey(Carrier, on_delete=models.CASCADE, null=True, blank=True, related_name="service_levels")
    direction = models.CharField(max_length=10, choices=[("outbound", "Outbound / last mile"), ("inbound", "Inbound"), ("transfer", "Transfer"),
                                                         ("return", "Return")], default="outbound")
    pickup_hours = models.PositiveSmallIntegerField(default=4)
    delivery_hours = models.PositiveSmallIntegerField(default=48)
    proof_required = models.JSONField(default=list, blank=True, help_text="otp | signature | photo")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="sc_service_level_unique")]


class RateCard(BaseModel):
    """Configurable freight pricing: base + per km / kg / package, zone, minimum, fuel surcharge."""

    carrier = models.ForeignKey(Carrier, on_delete=models.CASCADE, related_name="rate_cards")
    name = models.CharField(max_length=80)
    mode = models.CharField(max_length=20, blank=True)
    zone = models.CharField(max_length=60, blank=True, help_text="Blank = any zone.")
    base = models.DecimalField(**MONEY)
    per_km = models.DecimalField(**MONEY)
    per_kg = models.DecimalField(**MONEY)
    per_package = models.DecimalField(**MONEY)
    minimum = models.DecimalField(**MONEY)
    fuel_surcharge_pct = models.DecimalField(max_digits=6, decimal_places=2, default=ZERO)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)


class Vehicle(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    registration = models.CharField(max_length=20)
    kind = models.CharField(max_length=20, help_text="Transport mode code (bike, van, truck …).")
    capacity_kg = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    capacity_packages = models.PositiveIntegerField(null=True, blank=True)
    owner_kind = models.CharField(max_length=12, choices=PARTY, default="click")
    carrier = models.ForeignKey(Carrier, on_delete=models.SET_NULL, null=True, blank=True, related_name="vehicles")
    insurance_expiry = models.DateField(null=True, blank=True)
    fitness_expiry = models.DateField(null=True, blank=True)
    temperature_controlled = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=[("available", "Available"), ("in_use", "In use"), ("maintenance", "Maintenance"),
                                                      ("inactive", "Inactive")], default="available")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "registration"], name="sc_vehicle_reg_unique")]


class Route(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    date = models.DateField()
    origin = models.ForeignKey(SupplyNode, on_delete=models.PROTECT, related_name="+")
    carrier = models.ForeignKey(Carrier, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    driver_kind = models.CharField(max_length=12, choices=[("employee", "Click employee"), ("contractor", "Contractor"), ("partner", "Click partner"),
                                                           ("carrier", "Carrier worker")], blank=True)
    driver_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    driver_partner = models.ForeignKey("partners.Partner", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    driver_name = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=12, choices=[("planned", "Planned"), ("in_progress", "In progress"), ("completed", "Completed"),
                                                      ("cancelled", "Cancelled")], default="planned")
    estimated_km = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="Entered by the planner — no live routing is connected.")
    planned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-date", "number"]


class Shipment(BaseModel):
    class Direction(models.TextChoices):
        INBOUND = "inbound", "Inbound (supplier → Click)"
        OUTBOUND = "outbound", "Outbound (to customer / partner)"
        TRANSFER = "transfer", "Transfer between nodes"
        RETURN = "return", "Return"
        CROSS_DOCK = "cross_dock", "Cross-dock"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PLANNED = "planned", "Planned"
        READY = "ready", "Ready"
        PICKUP_ASSIGNED = "pickup_assigned", "Pickup assigned"
        PICKED_UP = "picked_up", "Picked up"
        IN_TRANSIT = "in_transit", "In transit"
        AT_HUB = "at_hub", "At hub"
        OUT_FOR_DELIVERY = "out_for_delivery", "Out for delivery"
        DELIVERED = "delivered", "Delivered"
        FAILED = "failed", "Delivery failed"
        CANCELLED = "cancelled", "Cancelled"
        RETURNED = "returned", "Returned"
        LOST = "lost", "Lost"
        DAMAGED = "damaged", "Damaged"
        EXCEPTION = "exception", "Exception"

    TERMINAL = ("delivered", "cancelled", "returned", "lost")
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    source = models.ForeignKey(SupplyNode, on_delete=models.PROTECT, related_name="outgoing")
    destination = models.ForeignKey(SupplyNode, on_delete=models.PROTECT, null=True, blank=True, related_name="incoming")
    destination_text = models.CharField(max_length=300, blank=True, help_text="Customer / partner address (masked for people without delivery access).")
    reference_type = models.CharField(max_length=40, blank=True)
    reference_id = models.CharField(max_length=64, blank=True)
    reference_label = models.CharField(max_length=80, blank=True)
    order = models.ForeignKey("orders.Order", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    purchase_order = models.ForeignKey("procurement.PurchaseOrder", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    transfer = models.ForeignKey("inventory.TransferOrder", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    fulfillment = models.ForeignKey("inventory.FulfillmentOrder", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    goods_owner_kind = models.CharField(max_length=12, choices=PARTY)
    goods_owner_name = models.CharField(max_length=150)
    operator_kind = models.CharField(max_length=12, choices=PARTY, help_text="Who is responsible for moving it.")
    carrier = models.ForeignKey(Carrier, on_delete=models.PROTECT, null=True, blank=True, related_name="shipments")
    service_level = models.ForeignKey(ServiceLevel, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    mode = models.CharField(max_length=20, blank=True)
    route = models.ForeignKey(Route, on_delete=models.SET_NULL, null=True, blank=True, related_name="shipments")
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    driver_name = models.CharField(max_length=120, blank=True)
    driver_partner = models.ForeignKey("partners.Partner", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    tracking_number = models.CharField(max_length=80, blank=True, db_index=True)
    package_count = models.PositiveIntegerField(default=1)
    weight_kg = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    dimensions_cm = models.CharField(max_length=40, blank=True)
    declared_value = models.DecimalField(**MONEY)
    special_handling = models.JSONField(default=list, blank=True, help_text="fragile | perishable | chilled | frozen | high_value | hazardous …")
    temperature_min = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    temperature_max = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    status = models.CharField(max_length=18, choices=Status.choices, default=Status.PLANNED)
    planned_pickup = models.DateTimeField(null=True, blank=True)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    promised_at = models.DateTimeField(null=True, blank=True, help_text="Committed delivery time (SLA).")
    eta = models.DateTimeField(null=True, blank=True)
    eta_is_estimate = models.BooleanField(default=False)
    delivered_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    delay_reason = models.CharField(max_length=40, blank=True)
    responsible_party = models.CharField(max_length=10, choices=RESPONSIBLE, blank=True)
    cost_estimate = models.DecimalField(**MONEY)
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    last_event_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "reference_type", "reference_id", "direction"], condition=~Q(reference_id=""),
                                               name="sc_shipment_ref_unique"),
                       models.CheckConstraint(condition=Q(destination__isnull=False) | ~Q(destination_text=""), name="sc_shipment_has_destination")]
        indexes = [models.Index(fields=["organization", "status"], name="sc_ship_status_idx"), models.Index(fields=["promised_at"], name="sc_ship_promised_idx")]
        ordering = ["-created_at"]

    def __str__(self):
        return self.number


class ShipmentLine(BaseModel):
    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey("inventory.InventoryItem", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    description = models.CharField(max_length=200)
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    batch_no = models.CharField(max_length=60, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="sc_line_qty_positive")]


class TrackingEvent(BaseModel):
    """Immutable. event_id makes carrier webhooks, scans and retries idempotent."""

    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name="events")
    event_id = models.CharField(max_length=120)
    status = models.CharField(max_length=18, choices=Shipment.Status.choices)
    occurred_at = models.DateTimeField()
    location = models.CharField(max_length=150, blank=True)
    source = models.CharField(max_length=12, choices=[("scan", "Scan"), ("manual", "Manual update"), ("carrier", "Carrier integration"),
                                                      ("partner", "Partner app"), ("system", "System")])
    note = models.CharField(max_length=300, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["shipment", "event_id"], name="sc_event_idempotent")]
        ordering = ["occurred_at"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Tracking events are immutable.")
        super().save(*args, **kwargs)


class EtaChange(BaseModel):
    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name="eta_changes")
    old_eta = models.DateTimeField(null=True, blank=True)
    new_eta = models.DateTimeField()
    is_prediction = models.BooleanField(default=False, help_text="An estimate (model / rule), not a carrier commitment.")
    reason = models.CharField(max_length=200, blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class DeliveryAttempt(BaseModel):
    class Failure(models.TextChoices):
        UNAVAILABLE = "customer_unavailable", "Customer unavailable"
        WRONG_ADDRESS = "wrong_address", "Wrong address"
        REFUSED = "refused", "Customer refused"
        DAMAGED = "damaged_package", "Damaged package"
        VEHICLE = "vehicle_issue", "Vehicle issue"
        WEATHER = "weather", "Weather / disruption"
        CARRIER = "carrier_issue", "Carrier issue"
        OPERATIONAL = "operational", "Operational issue"
        PAYMENT = "payment", "Payment issue"
        OTHER = "other", "Other approved reason"

    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name="delivery_attempts")
    number = models.PositiveSmallIntegerField()
    outcome = models.CharField(max_length=10, choices=[("delivered", "Delivered"), ("failed", "Failed")])
    failure_reason = models.CharField(max_length=22, choices=Failure.choices, blank=True)
    proof_method = models.CharField(max_length=10, choices=[("otp", "OTP"), ("signature", "Signature"), ("photo", "Photo"), ("none", "None")], default="none")
    proof_document = models.ForeignKey("documents.Document", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    otp_verified = models.BooleanField(default=False)
    recipient_name = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=300, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    next_action = models.CharField(max_length=12, blank=True, choices=[("reattempt", "Reattempt"), ("return", "Return to origin"), ("cancel", "Cancel")])
    reattempt_at = models.DateTimeField(null=True, blank=True)
    reattempt_cost = models.DecimalField(**MONEY)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["shipment", "number"], name="sc_attempt_unique")]


class DeliveryOtp(BaseModel):
    shipment = models.OneToOneField(Shipment, on_delete=models.CASCADE, related_name="otp")
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    tries = models.PositiveSmallIntegerField(default=0)


class RouteStop(BaseModel):
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    sequence = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=10, choices=[("pickup", "Pickup"), ("delivery", "Delivery"), ("hub", "Hub"), ("return", "Return")])
    shipment = models.ForeignKey(Shipment, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    node = models.ForeignKey(SupplyNode, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    address = models.CharField(max_length=300, blank=True)
    planned_at = models.DateTimeField(null=True, blank=True)
    arrived_at = models.DateTimeField(null=True, blank=True)
    departed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=[("pending", "Pending"), ("arrived", "Arrived"), ("done", "Done"), ("skipped", "Skipped")], default="pending")

    class Meta:
        ordering = ["sequence"]
        constraints = [models.UniqueConstraint(fields=["route", "sequence"], name="sc_stop_seq_unique")]


class Asn(BaseModel):
    """Advance shipping notice from a supplier against a purchase order (entered by procurement / the supplier portal)."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    purchase_order = models.ForeignKey("procurement.PurchaseOrder", on_delete=models.PROTECT, related_name="+")
    shipment = models.OneToOneField(Shipment, on_delete=models.PROTECT, related_name="asn")
    supplier_reference = models.CharField(max_length=80, blank=True)
    expected_at = models.DateTimeField()
    lines = models.JSONField(default=list, help_text="[{po_line_id, sku, quantity, batch, serials}]")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class LogisticsCost(BaseModel):
    """Operational cost data. Finance owns accounting: a carrier invoice becomes a Finance vendor bill."""

    class Kind(models.TextChoices):
        TRANSPORT = "transport", "Transportation"
        DELIVERY = "delivery", "Last-mile delivery"
        FUEL = "fuel", "Fuel"
        CARRIER = "carrier_charge", "Carrier charges"
        HANDLING = "handling", "Warehouse handling"
        PACKAGING = "packaging", "Packaging"
        RETURN = "return", "Return transportation"
        FAILED = "failed_delivery", "Failed delivery / reattempt"
        STORAGE = "storage", "Storage"
        EXPEDITE = "expedite", "Expedited shipment"
        CROSS_DOCK = "cross_dock", "Cross-docking"
        OTHER = "other", "Other approved cost"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, null=True, blank=True, related_name="costs")
    carrier = models.ForeignKey(Carrier, on_delete=models.SET_NULL, null=True, blank=True, related_name="costs")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    basis = models.CharField(max_length=12, choices=[("estimate", "Estimate (rate card)"), ("actual", "Actual"), ("invoice", "Carrier invoice")])
    bearer = models.CharField(max_length=12, choices=PARTY, default="click", help_text="Who pays it.")
    note = models.CharField(max_length=300, blank=True)
    finance_bill = models.ForeignKey("finance.Invoice", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gte=0), name="sc_cost_non_negative")]


class SensorReading(BaseModel):
    """Only from a connected device / integration. Nothing is ever simulated into this table."""

    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name="readings")
    kind = models.CharField(max_length=12, choices=[("temperature", "Temperature"), ("humidity", "Humidity"), ("gps", "GPS")])
    value = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    device = models.CharField(max_length=80)
    reading_id = models.CharField(max_length=120)
    at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["shipment", "reading_id"], name="sc_reading_idempotent")]


class LogisticsException(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=30)
    severity = models.CharField(max_length=8, choices=[("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")], default="medium")
    shipment = models.ForeignKey(Shipment, on_delete=models.SET_NULL, null=True, blank=True, related_name="exceptions")
    description = models.CharField(max_length=500)
    responsible_party = models.CharField(max_length=10, choices=RESPONSIBLE, default="unknown")
    source_type = models.CharField(max_length=40, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    detected = models.BooleanField(default=True)
    dedupe_key = models.CharField(max_length=160, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    due_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=[("open", "Open"), ("in_progress", "In progress"), ("resolved", "Resolved"), ("dismissed", "Dismissed")],
                              default="open")
    notes = models.JSONField(default=list, blank=True)
    resolution = models.CharField(max_length=500, blank=True)
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "dedupe_key"], condition=Q(status__in=["open", "in_progress"]) & ~Q(dedupe_key=""),
                                               name="sc_exception_open_dedupe")]
        ordering = ["-created_at"]


class SupplyRisk(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    category = models.CharField(max_length=30)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    probability = models.PositiveSmallIntegerField(default=3, help_text="1 (rare) – 5 (almost certain)")
    impact = models.PositiveSmallIntegerField(default=3, help_text="1 (minor) – 5 (severe)")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    mitigation = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("mitigating", "Mitigating"), ("accepted", "Accepted"), ("closed", "Closed")], default="open")
    supplier = models.ForeignKey("procurement.Supplier", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    carrier = models.ForeignKey(Carrier, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    node = models.ForeignKey(SupplyNode, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    detected = models.BooleanField(default=False)

    @property
    def score(self):
        return self.probability * self.impact

    @property
    def severity(self):
        s = self.score
        return "critical" if s >= 20 else "high" if s >= 12 else "medium" if s >= 6 else "low"


class PlanRun(BaseModel):
    """A saved supply plan (actuals + estimate, clearly separated). Recommendations only; people act on them."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    horizon_days = models.PositiveSmallIntegerField(default=30)
    method = models.CharField(max_length=200)
    lines = models.JSONField(default=list)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class Scenario(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=20, choices=[("demand_change", "Demand changes"), ("supplier_unavailable", "Supplier unavailable"),
                                                    ("warehouse_capacity", "Warehouse capacity"), ("cost_change", "Delivery cost changes"),
                                                    ("carrier_failure", "Carrier fails")])
    inputs = models.JSONField(default=dict)
    result = models.JSONField(default=dict)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
