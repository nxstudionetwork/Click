"""
Click Business OS — Module 6: Inventory & Warehouse. The source of truth for physical stock:

    what item (InventoryItem, linked to the central catalog when it is a catalog product)
    → where (Warehouse → Location: zone / aisle / rack / shelf / bin)
    → whose (StockOwner: Click, a partner, a consignor, a third party — never assumed)
    → in what state (StockBalance.state: available, inspection, quarantine, damaged, expired, blocked, in transit)
    → how it got there (StockMove: the immutable ledger — balances change ONLY through a move)

Referenced, never copied: purchase orders and receipts (Procurement), accounting and valuation postings (Finance),
customer orders and returns (Orders), partners (partners app), people (People & HR), access (Identity).
Marketplace products stay in the catalog with the partner's own stock figure; they are shown read-only as
partner-owned and never become Click inventory or Click asset value.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

ZERO = Decimal("0")
QTY = {"max_digits": 16, "decimal_places": 3, "default": ZERO}
MONEY = {"max_digits": 16, "decimal_places": 2, "default": ZERO}
COST = {"max_digits": 16, "decimal_places": 4, "default": ZERO}


class InventoryPolicy(BaseModel):
    """Configurable inventory rules (one per organization). Thresholds are data, not code."""

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="inventory_policy")
    adjustment_approval_value = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("10000"),
                                                    help_text="Adjustments / write-offs at or above this value need approval.")
    adjustment_approval_qty = models.DecimalField(max_digits=16, decimal_places=3, default=Decimal("50"))
    transfer_approval_value = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("100000"))
    count_recount_pct = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("5"), help_text="Variance % that triggers a recount.")
    expiry_alert_days = models.JSONField(default=list, blank=True)
    aging_buckets = models.JSONField(default=list, blank=True)
    reservation_hours = models.PositiveSmallIntegerField(default=48)
    default_rotation = models.CharField(max_length=4, choices=[("fifo", "FIFO"), ("fefo", "FEFO")], default="fifo")
    unavailable_states = models.JSONField(default=list, blank=True, help_text="States excluded from available stock besides reservations.")
    counter_not_approver = models.BooleanField(default=True)
    receiver_not_adjuster = models.BooleanField(default=True)
    allow_negative = models.BooleanField(default=False)
    default_receiving_warehouse = models.ForeignKey("Warehouse", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                                    help_text="Where Procurement receipts land when the order's branch has no warehouse.")
    slow_moving_days = models.PositiveSmallIntegerField(default=90)
    dead_stock_days = models.PositiveSmallIntegerField(default=180)


class UnitOfMeasure(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=12)
    name = models.CharField(max_length=40)
    kind = models.CharField(max_length=10, choices=[("count", "Count"), ("weight", "Weight"), ("volume", "Volume"), ("length", "Length")], default="count")
    decimals = models.PositiveSmallIntegerField(default=0, help_text="0 = whole units only.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="inv_uom_unique")]
        ordering = ["code"]

    def __str__(self):
        return self.code


class UomConversion(BaseModel):
    """1 from_uom = factor × to_uom, optionally for one item (carton → box → unit). Changes are audited."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    item = models.ForeignKey("InventoryItem", on_delete=models.CASCADE, null=True, blank=True, related_name="conversions")
    from_uom = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    to_uom = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    factor = models.DecimalField(max_digits=16, decimal_places=6)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(factor__gt=0), name="inv_uom_factor_positive")]


class WarehouseType(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=60)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="inv_whtype_unique")]
        ordering = ["name"]


class Warehouse(BaseModel):
    """Physical facility. Ownership and operator are explicit: a partner or 3PL facility is not a Click asset."""

    class Ownership(models.TextChoices):
        CLICK_OWNED = "click_owned", "Click-owned"
        LEASED = "leased", "Leased by Click"
        PARTNER = "partner", "Partner facility"
        THIRD_PARTY = "third_party", "Third-party (3PL) facility"

    class Operator(models.TextChoices):
        CLICK = "click", "Operated by Click"
        PARTNER = "partner", "Operated by a partner"
        THIRD_PARTY = "third_party", "Operated by a 3PL"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    type = models.ForeignKey(WarehouseType, on_delete=models.PROTECT, related_name="warehouses")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.PROTECT, related_name="+", help_text="Branch / region that owns it (drives access scope).")
    address = models.CharField(max_length=300, blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    country = models.CharField(max_length=2, default="IN")
    manager = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    operating_hours = models.CharField(max_length=120, blank=True)
    capacity_units = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, help_text="Storage capacity in units / pallet places.")
    ownership = models.CharField(max_length=12, choices=Ownership.choices, default=Ownership.CLICK_OWNED)
    operator = models.CharField(max_length=12, choices=Operator.choices, default=Operator.CLICK)
    operator_name = models.CharField(max_length=150, blank=True)
    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    temperature_zones = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("inactive", "Inactive"), ("closed", "Closed")], default="active")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="inv_warehouse_code_unique")]
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Location(BaseModel):
    """Warehouse → Zone → Aisle → Rack → Shelf → Bin, plus operational areas (receiving, dispatch, quarantine …)."""

    class Kind(models.TextChoices):
        ZONE = "zone", "Zone"
        AISLE = "aisle", "Aisle"
        RACK = "rack", "Rack"
        SHELF = "shelf", "Shelf"
        BIN = "bin", "Bin"
        RECEIVING = "receiving", "Receiving dock"
        STAGING = "staging", "Packing / staging"
        DISPATCH = "dispatch", "Dispatch area"
        QUARANTINE = "quarantine", "Quarantine area"
        RETURNS = "returns", "Returns area"
        TRANSIT = "transit", "In transit (virtual)"

    STORABLE = ("zone", "aisle", "rack", "shelf", "bin")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name="locations")
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=80, blank=True)
    barcode = models.CharField(max_length=60, blank=True, db_index=True)
    capacity_units = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    temperature = models.CharField(max_length=10, blank=True, choices=[("ambient", "Ambient"), ("chilled", "Chilled"), ("frozen", "Frozen")])
    hazardous_allowed = models.BooleanField(default=False)
    allowed_item_types = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["warehouse", "code"], name="inv_location_code_unique")]
        ordering = ["code"]

    def __str__(self):
        return f"{self.warehouse.code}/{self.code}"


class InventoryItem(BaseModel):
    """What Inventory holds. For catalog products this links to the catalog (the product source of truth) instead of
    copying it; operational items (packaging, spares, consumables) that are never sold have their own SKU here."""

    class ItemType(models.TextChoices):
        GOODS = "goods", "Goods for sale"
        PACKAGING = "packaging", "Packaging material"
        CONSUMABLE = "consumable", "Consumable / supplies"
        SPARE = "spare", "Spare part"
        EQUIPMENT = "equipment", "Equipment"
        RAW = "raw", "Raw material / ingredient"
        PRODUCE = "produce", "Organic / agri produce"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    sku = models.CharField(max_length=60)
    name = models.CharField(max_length=200)
    item_type = models.CharField(max_length=12, choices=ItemType.choices, default=ItemType.GOODS)
    category = models.CharField(max_length=80, blank=True)
    brand = models.CharField(max_length=80, blank=True)
    catalog_product = models.ForeignKey("catalog.Product", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    catalog_variant = models.ForeignKey("catalog.ProductVariant", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    barcode = models.CharField(max_length=40, blank=True, db_index=True, help_text="Internal / warehouse barcode.")
    gtin = models.CharField(max_length=14, blank=True, db_index=True, help_text="UPC / EAN / GTIN.")
    uom = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    weight_kg = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    dimensions_cm = models.CharField(max_length=40, blank=True)
    storage = models.CharField(max_length=10, choices=[("ambient", "Ambient"), ("chilled", "Chilled"), ("frozen", "Frozen")], default="ambient")
    hazardous = models.BooleanField(default=False)
    shelf_life_days = models.PositiveIntegerField(null=True, blank=True)
    track_batch = models.BooleanField(default=False)
    track_serial = models.BooleanField(default=False)
    track_expiry = models.BooleanField(default=False)
    rotation = models.CharField(max_length=7, choices=[("default", "Policy default"), ("fifo", "FIFO"), ("fefo", "FEFO")], default="default")
    tax_class = models.CharField(max_length=20, blank=True)
    abc_class = models.CharField(max_length=1, blank=True)
    avg_cost = models.DecimalField(**COST, help_text="Moving weighted average cost of Click-owned stock (Finance owns postings).")
    procurement_category = models.ForeignKey("procurement.ProcurementCategory", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "sku"], name="inv_item_sku_unique")]
        ordering = ["sku"]

    def __str__(self):
        return f"{self.sku} · {self.name}"


class ItemSupplier(BaseModel):
    """Supplier-specific identifiers and terms (Procurement and Partners & Suppliers stay the source of truth for the supplier)."""

    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="suppliers")
    supplier = models.ForeignKey("procurement.Supplier", on_delete=models.CASCADE, related_name="+")
    supplier_sku = models.CharField(max_length=60, blank=True)
    lead_time_days = models.PositiveSmallIntegerField(null=True, blank=True)
    moq = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    last_price = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    is_preferred = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["item", "supplier"], name="inv_item_supplier_unique")]


class StockPolicy(BaseModel):
    """Min / max / reorder point / safety stock per item, optionally per warehouse (warehouse-specific wins)."""

    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="policies")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    min_qty = models.DecimalField(**QTY)
    max_qty = models.DecimalField(**QTY)
    reorder_point = models.DecimalField(**QTY)
    safety_stock = models.DecimalField(**QTY)
    lead_time_days = models.PositiveSmallIntegerField(default=7)
    preferred_supplier = models.ForeignKey("procurement.Supplier", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["item", "warehouse"], name="inv_policy_item_wh_unique")]


class StockOwner(BaseModel):
    """Whose stock it is. Click is one row per organization; partner, consignment and third-party owners are explicit."""

    class Kind(models.TextChoices):
        CLICK = "click", "Click-owned"
        PARTNER = "partner", "Partner-owned"
        CONSIGNMENT = "consignment", "Consignment (owned by consignor)"
        THIRD_PARTY = "third_party", "Third-party / fulfillment client"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    name = models.CharField(max_length=150)
    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    supplier = models.ForeignKey("procurement.Supplier", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    agreement_reference = models.CharField(max_length=120, blank=True, help_text="Commercial agreement governing custody / settlement.")
    ownership_transfer_rule = models.CharField(max_length=200, blank=True, help_text="When ownership passes to Click (consignment).")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization"], condition=Q(kind="click"), name="inv_one_click_owner")]

    def __str__(self):
        return self.name

    @property
    def is_click(self):
        return self.kind == self.Kind.CLICK


class Batch(BaseModel):
    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="batches")
    number = models.CharField(max_length=60)
    supplier = models.ForeignKey("procurement.Supplier", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    manufactured_on = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True, db_index=True)
    received_on = models.DateField(null=True, blank=True)
    unit_cost = models.DecimalField(**COST)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["item", "number"], name="inv_batch_unique")]


class SerialNumber(BaseModel):
    class Status(models.TextChoices):
        IN_STOCK = "in_stock", "In stock"
        RESERVED = "reserved", "Reserved"
        DISPATCHED = "dispatched", "Dispatched"
        RETURNED = "returned", "Returned"
        QUARANTINE = "quarantine", "Quarantine"
        DISPOSED = "disposed", "Disposed"
        LOST = "lost", "Lost"

    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="serials")
    serial = models.CharField(max_length=80)
    batch_no = models.CharField(max_length=60, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.IN_STOCK)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    warranty_until = models.DateField(null=True, blank=True)
    history = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["item", "serial"], name="inv_serial_unique")]


class StockState(models.TextChoices):
    AVAILABLE = "available", "Available"
    INSPECTION = "inspection", "Inspection pending"
    QUARANTINE = "quarantine", "Quarantine"
    DAMAGED = "damaged", "Damaged"
    EXPIRED = "expired", "Expired"
    BLOCKED = "blocked", "Blocked"
    RETURNED = "returned", "Awaiting return inspection"
    IN_TRANSIT = "in_transit", "In transit"
    MISSING = "missing", "Missing / under investigation"


class StockBalance(BaseModel):
    """Current quantity per item / location / owner / batch / state. Written ONLY by apps.inventory.stock.move()."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="balances")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="balances")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="balances")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="balances")
    batch_no = models.CharField(max_length=60, blank=True, default="")
    expiry_date = models.DateField(null=True, blank=True)
    state = models.CharField(max_length=12, choices=StockState.choices, default=StockState.AVAILABLE)
    quantity = models.DecimalField(**QTY)
    first_received_at = models.DateTimeField(null=True, blank=True)
    last_moved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["item", "location", "owner", "batch_no", "state"], name="inv_balance_key_unique"),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="inv_balance_non_negative"),
        ]
        indexes = [models.Index(fields=["organization", "item", "state"], name="inv_bal_item_state_idx"),
                   models.Index(fields=["warehouse", "state"], name="inv_bal_wh_state_idx"),
                   models.Index(fields=["expiry_date"], name="inv_bal_expiry_idx")]


class StockMove(BaseModel):
    """The immutable inventory ledger. Never updated or deleted; corrections are new moves."""

    class Kind(models.TextChoices):
        OPENING = "opening", "Opening balance"
        RECEIPT = "receipt", "Purchase / goods receipt"
        PUTAWAY = "putaway", "Put-away"
        MOVE = "move", "Internal movement"
        PICK = "pick", "Pick"
        PACK = "pack", "Pack"
        DISPATCH = "dispatch", "Dispatch"
        TRANSFER_OUT = "transfer_out", "Transfer dispatched"
        TRANSFER_IN = "transfer_in", "Transfer received"
        RETURN_IN = "return_in", "Return received"
        SUPPLIER_RETURN = "supplier_return", "Returned to supplier"
        ADJUSTMENT = "adjustment", "Adjustment"
        COUNT = "count", "Count adjustment"
        STATE = "state", "Status change (quarantine / damage / release)"
        EXPIRY = "expiry", "Expired"
        DISPOSAL = "disposal", "Disposal / write-off"
        OWNERSHIP = "ownership", "Ownership transfer"
        CORRECTION = "correction", "Correction"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="moves")
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    uom = models.CharField(max_length=12)
    from_location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    from_state = models.CharField(max_length=12, blank=True)
    to_location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    to_state = models.CharField(max_length=12, blank=True)
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    to_owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    batch_no = models.CharField(max_length=60, blank=True)
    serials = models.JSONField(default=list, blank=True)
    unit_cost = models.DecimalField(**COST)
    value = models.DecimalField(**MONEY)
    reason_code = models.CharField(max_length=30, blank=True)
    note = models.CharField(max_length=300, blank=True)
    reference_type = models.CharField(max_length=40, blank=True)
    reference_id = models.CharField(max_length=64, blank=True)
    reference_label = models.CharField(max_length=80, blank=True)
    idempotency_key = models.CharField(max_length=120, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    journal = models.ForeignKey("finance.Journal", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    occurred_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="inv_move_qty_positive"),
            models.CheckConstraint(condition=Q(from_location__isnull=False) | Q(to_location__isnull=False), name="inv_move_has_side"),
            models.UniqueConstraint(fields=["organization", "idempotency_key"], condition=~Q(idempotency_key=""), name="inv_move_idempotent"),
        ]
        indexes = [models.Index(fields=["organization", "item", "occurred_at"], name="inv_move_item_time_idx"),
                   models.Index(fields=["reference_type", "reference_id"], name="inv_move_ref_idx")]
        ordering = ["-occurred_at"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Stock moves are immutable. Post a correcting move instead.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Stock moves are immutable.")


class Reservation(BaseModel):
    """Holds available stock for an order / transfer without reducing on-hand. Available = on hand − reserved − blocked."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="reservations")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="reservations")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    consumed_qty = models.DecimalField(**QTY)
    reference_type = models.CharField(max_length=40)
    reference_id = models.CharField(max_length=64)
    reference_label = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=10, choices=[("active", "Active"), ("consumed", "Consumed"), ("released", "Released"), ("expired", "Expired")],
                              default="active")
    expires_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="inv_reservation_positive")]
        indexes = [models.Index(fields=["item", "warehouse", "status"], name="inv_res_item_wh_idx")]


class InventoryReceipt(BaseModel):
    """Receiving document. From a Procurement goods receipt, a transfer, a return or an approved opening balance."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="receipts")
    source = models.CharField(max_length=12, choices=[("purchase", "Purchase order"), ("transfer", "Transfer"), ("return", "Return"),
                                                      ("opening", "Opening balance"), ("other", "Other")])
    source_type = models.CharField(max_length=40, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    source_label = models.CharField(max_length=80, blank=True)
    supplier = models.ForeignKey("procurement.Supplier", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=12, choices=[("mapping", "SKU mapping needed"), ("putaway", "Put-away pending"), ("completed", "Completed")],
                              default="putaway")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "source_type", "source_id"], condition=~Q(source_id=""), name="inv_receipt_source_unique")]
        ordering = ["-created_at"]


class InventoryReceiptLine(BaseModel):
    receipt = models.ForeignKey(InventoryReceipt, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    description = models.CharField(max_length=200)
    sku_reference = models.CharField(max_length=60, blank=True)
    source_line_id = models.CharField(max_length=64, blank=True)
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    putaway_qty = models.DecimalField(**QTY)
    unit_cost = models.DecimalField(**COST)
    batch_no = models.CharField(max_length=60, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    serials = models.JSONField(default=list, blank=True)
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    posted = models.BooleanField(default=False, help_text="Stock posted to the receiving dock.")


class InventoryTask(BaseModel):
    """Put-away, pick, pack, move and replenishment work for warehouse staff (the operator screen lists these)."""

    class Kind(models.TextChoices):
        PUTAWAY = "putaway", "Put-away"
        PICK = "pick", "Pick"
        MOVE = "move", "Move"
        REPLENISH = "replenish", "Replenish pick face"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="tasks")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="+")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    done_qty = models.DecimalField(**QTY)
    batch_no = models.CharField(max_length=60, blank=True)
    from_location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    from_state = models.CharField(max_length=12, default="available")
    to_location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    suggested_location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    reference_type = models.CharField(max_length=40, blank=True)
    reference_id = models.CharField(max_length=64, blank=True)
    reference_label = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("done", "Done"), ("cancelled", "Cancelled")], default="open")
    priority = models.PositiveSmallIntegerField(default=3)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    done_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    done_at = models.DateTimeField(null=True, blank=True)
    override_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        indexes = [models.Index(fields=["warehouse", "kind", "status"], name="inv_task_wh_kind_idx")]
        ordering = ["priority", "created_at"]


class TransferOrder(BaseModel):
    """Warehouse A → approval → pick → dispatch (in transit) → Warehouse B receipt. Stock is never available at the
    destination before it is received."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    from_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="transfers_out")
    to_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="transfers_in")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=20, choices=[("draft", "Draft"), ("pending_approval", "Awaiting approval"), ("approved", "Approved"),
                                                      ("in_transit", "In transit"), ("partially_received", "Partially received"),
                                                      ("received", "Received"), ("rejected", "Rejected"), ("cancelled", "Cancelled")], default="draft")
    value = models.DecimalField(**MONEY)
    needed_by = models.DateField(null=True, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    shipped_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    shipped_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    carrier = models.CharField(max_length=80, blank=True)
    tracking = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(from_warehouse=models.F("to_warehouse")), name="inv_transfer_distinct_wh")]
        ordering = ["-created_at"]


class TransferLine(BaseModel):
    transfer = models.ForeignKey(TransferOrder, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    shipped_qty = models.DecimalField(**QTY)
    received_qty = models.DecimalField(**QTY)
    discrepancy_qty = models.DecimalField(**QTY)
    batch_no = models.CharField(max_length=60, blank=True)


class CycleCount(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="counts")
    kind = models.CharField(max_length=12, choices=[("scheduled", "Scheduled"), ("random", "Random"), ("abc", "ABC class"), ("high_value", "High value"),
                                                    ("discrepancy", "Discrepancy-triggered"), ("full", "Full physical inventory")], default="scheduled")
    blind = models.BooleanField(default=True, help_text="Counters don't see the system quantity.")
    status = models.CharField(max_length=20, choices=[("counting", "Counting"), ("review", "Variance review"), ("pending_approval", "Awaiting approval"),
                                                      ("completed", "Completed"), ("rejected", "Rejected"), ("cancelled", "Cancelled")], default="counting")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    variance_value = models.DecimalField(**MONEY)
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class CountLine(BaseModel):
    count = models.ForeignKey(CycleCount, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    batch_no = models.CharField(max_length=60, blank=True)
    system_qty = models.DecimalField(**QTY)
    counted_qty = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True)
    recount_qty = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True)
    counted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    counted_at = models.DateTimeField(null=True, blank=True)

    @property
    def final_qty(self):
        return self.recount_qty if self.recount_qty is not None else self.counted_qty


class ReasonCode(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=30)
    label = models.CharField(max_length=80)
    applies_to = models.JSONField(default=list, help_text="adjustment | damage | quarantine | disposal | return | count")
    requires_evidence = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="inv_reason_unique")]


class StockAdjustment(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="adjustments")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    batch_no = models.CharField(max_length=60, blank=True)
    state = models.CharField(max_length=12, default="available")
    delta = models.DecimalField(max_digits=16, decimal_places=3)
    before_qty = models.DecimalField(**QTY)
    after_qty = models.DecimalField(**QTY)
    value = models.DecimalField(**MONEY)
    reason_code = models.CharField(max_length=30)
    note = models.CharField(max_length=500)
    evidence = models.CharField(max_length=300, blank=True)
    reference = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=20, choices=[("pending_approval", "Awaiting approval"), ("posted", "Posted"), ("rejected", "Rejected")])
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    count = models.ForeignKey(CycleCount, on_delete=models.SET_NULL, null=True, blank=True, related_name="adjustments")

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(delta=0), name="inv_adjustment_nonzero")]
        ordering = ["-created_at"]


class QualityCase(BaseModel):
    """Quarantine / damage / expiry case: reason, evidence, inspection and a decision (release, supplier return,
    repair, rework, dispose, write-off). Disposal and write-off go through approval and Finance."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=12, choices=[("quarantine", "Quarantine"), ("damaged", "Damaged"), ("expired", "Expired")])
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    batch_no = models.CharField(max_length=60, blank=True)
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    reason_code = models.CharField(max_length=30)
    note = models.CharField(max_length=500, blank=True)
    evidence = models.CharField(max_length=300, blank=True)
    inspection_notes = models.TextField(blank=True)
    decision = models.CharField(max_length=20, blank=True, choices=[("release", "Release to available"), ("supplier_return", "Return to supplier"),
                                                                  ("repair", "Repair"), ("rework", "Rework"), ("dispose", "Dispose"),
                                                                  ("write_off", "Write off")])
    value = models.DecimalField(**MONEY)
    status = models.CharField(max_length=20, choices=[("open", "Open"), ("pending_approval", "Awaiting approval"), ("closed", "Closed"),
                                                      ("rejected", "Decision rejected")], default="open")
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)


class ReturnOrder(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=10, choices=[("customer", "Customer return"), ("partner", "Partner return"), ("supplier", "Return to supplier")])
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    order_return = models.ForeignKey("orders.ReturnRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    supplier = models.ForeignKey("procurement.Supplier", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    purchase_order = models.ForeignKey("procurement.PurchaseOrder", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=20, choices=[("authorized", "Authorized"), ("received", "Received — inspection"), ("pending_approval", "Awaiting approval"),
                                                      ("dispatched", "Dispatched to supplier"), ("closed", "Closed"), ("cancelled", "Cancelled")],
                              default="authorized")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    value = models.DecimalField(**MONEY)
    closed_at = models.DateTimeField(null=True, blank=True)


class ReturnLine(BaseModel):
    ret = models.ForeignKey(ReturnOrder, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    received_qty = models.DecimalField(**QTY)
    batch_no = models.CharField(max_length=60, blank=True)
    from_location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    condition = models.CharField(max_length=12, blank=True, choices=[("good", "Good"), ("damaged", "Damaged"), ("expired", "Expired"), ("opened", "Opened")])
    decision = models.CharField(max_length=16, blank=True, choices=[("restock", "Restock"), ("quarantine", "Quarantine"), ("damaged", "Damaged"),
                                                                  ("dispose", "Dispose"), ("supplier_return", "Return to supplier")])


class StoreFulfillment(BaseModel):
    """Which Click-held stock fulfils a store's orders. Only for stores whose goods Click holds (Click-owned stock,
    consignment or fulfillment service); marketplace partners fulfil their own orders and are never mapped here."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    store = models.OneToOneField("stores.Store", on_delete=models.CASCADE, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    is_active = models.BooleanField(default=True)


class FulfillmentOrder(BaseModel):
    """Warehouse work for one customer order (or internal issue): reserve → pick → pack → dispatch. The customer order
    itself stays in Orders; this is the warehouse view of it."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="fulfillments")
    owner = models.ForeignKey(StockOwner, on_delete=models.PROTECT, related_name="+")
    order = models.ForeignKey("orders.Order", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reference_type = models.CharField(max_length=40, blank=True)
    reference_id = models.CharField(max_length=64, blank=True)
    reference_label = models.CharField(max_length=80, blank=True)
    destination = models.CharField(max_length=300, blank=True)
    priority = models.PositiveSmallIntegerField(default=3)
    status = models.CharField(max_length=14, choices=[("open", "Open"), ("reserved", "Reserved"), ("backordered", "Backordered"), ("picking", "Picking"),
                                                      ("picked", "Picked"), ("packed", "Packed"), ("dispatched", "Dispatched"),
                                                      ("cancelled", "Cancelled")], default="open")
    carrier = models.CharField(max_length=80, blank=True)
    tracking = models.CharField(max_length=80, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    dispatched_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "reference_type", "reference_id"], condition=~Q(reference_id=""),
                                               name="inv_fulfillment_ref_unique")]
        ordering = ["priority", "created_at"]


class FulfillmentLine(BaseModel):
    fulfillment = models.ForeignKey(FulfillmentOrder, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    reserved_qty = models.DecimalField(**QTY)
    picked_qty = models.DecimalField(**QTY)
    packed_qty = models.DecimalField(**QTY)
    dispatched_qty = models.DecimalField(**QTY)


class Package(BaseModel):
    fulfillment = models.ForeignKey(FulfillmentOrder, on_delete=models.CASCADE, related_name="packages")
    number = models.CharField(max_length=24)
    weight_kg = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    dimensions_cm = models.CharField(max_length=40, blank=True)
    material = models.ForeignKey(InventoryItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    contents = models.JSONField(default=list, blank=True)
    packed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class InventoryException(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=30)
    severity = models.CharField(max_length=8, choices=[("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")], default="medium")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    item = models.ForeignKey(InventoryItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    description = models.CharField(max_length=500)
    source_type = models.CharField(max_length=40, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    detected = models.BooleanField(default=True)
    dedupe_key = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("resolved", "Resolved"), ("dismissed", "Dismissed")], default="open")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    resolution = models.CharField(max_length=500, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "dedupe_key"], condition=Q(status="open") & ~Q(dedupe_key=""),
                                               name="inv_exception_open_dedupe")]
        ordering = ["-created_at"]
