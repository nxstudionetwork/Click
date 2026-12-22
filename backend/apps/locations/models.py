"""Locations & Branches — the place master. A Location is a physical / geographic place; a Branch is a business operating
unit established at a location (and is the organization's OrgUnit, never a copy of it). Warehouses (Inventory), supply
nodes (Supply Chain), partner sites (Partners & Suppliers) and stores stay in their modules and are *linked* to a Location.

Owns: where Click operates, what exists at each place, who is responsible, what can happen there and its status.
Does not own: employees, stock, shipments, purchases, accounting, customers, sales or support cases."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.organization.models import Organization, OrgUnit

USER = settings.AUTH_USER_MODEL

OWNERSHIP = [("click_owned", "Click-owned"), ("click_leased", "Click-leased"), ("click_operated", "Click-operated"), ("partner_owned", "Partner-owned"),
             ("partner_operated", "Partner-operated"), ("third_party", "Third-party operated"), ("shared", "Shared"), ("temporary", "Temporary"),
             ("public", "Government / public facility")]


class LocationType(BaseModel):
    """Configurable location types (headquarters, dark store, hub, partner restaurant …)."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    key = models.SlugField(max_length=40)
    name = models.CharField(max_length=80)
    category = models.CharField(max_length=12, choices=[("corporate", "Corporate"), ("commerce", "Commerce"), ("logistics", "Logistics"), ("services", "Services"),
                                                        ("operations", "Operations"), ("partner", "Partner"), ("other", "Other")])
    default_capabilities = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category", "name"]
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="loc_type_key_unique")]

    def __str__(self):
        return self.name


class GeoArea(BaseModel):
    """Configurable geographic hierarchy (country → state → district → city → area). Separate from the organizational
    hierarchy (OrgUnit). Levels are optional: a city can sit directly under a state."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    level = models.CharField(max_length=10, choices=[("country", "Country"), ("state", "State"), ("region", "Geographic region"), ("district", "District"),
                                                     ("city", "City"), ("area", "Area / locality")])
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=120)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    path = models.CharField(max_length=600, blank=True, db_index=True)
    timezone = models.CharField(max_length=64, blank=True)
    postal_prefixes = models.JSONField(default=list, blank=True, help_text="Postal-code prefixes valid in this area (used for validation).")

    class Meta:
        ordering = ["path"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="loc_geo_code_unique")]

    def save(self, *a, **kw):
        self.path = (self.parent.path if self.parent_id else "/") + f"{self.code}/"
        super().save(*a, **kw)

    def __str__(self):
        return self.name


class Location(BaseModel):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        PENDING = "pending_approval", "Awaiting approval"
        ACTIVE = "active", "Active"
        RESTRICTED = "restricted", "Restricted"
        UNAVAILABLE = "unavailable", "Temporarily unavailable"
        MAINTENANCE = "maintenance", "Under maintenance"
        RENOVATION = "renovation", "Under renovation"
        CLOSED = "closed", "Closed"
        DECOMMISSIONED = "decommissioned", "Decommissioned"
        ARCHIVED = "archived", "Archived"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=24, help_text="Stable ID, e.g. LOC-HYD-0001. Never the name.")
    name = models.CharField(max_length=150)
    display_name = models.CharField(max_length=150, blank=True)
    location_type = models.ForeignKey(LocationType, on_delete=models.PROTECT, related_name="locations")
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    business_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", help_text="Organizational context (not geography).")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                 help_text="Organizational region / unit responsible (drives access scope).")
    geo_area = models.ForeignKey(GeoArea, on_delete=models.SET_NULL, null=True, blank=True, related_name="locations")
    address_line1 = models.CharField(max_length=200, blank=True)
    address_line2 = models.CharField(max_length=200, blank=True)
    landmark = models.CharField(max_length=120, blank=True)
    area = models.CharField(max_length=120, blank=True)
    city = models.CharField(max_length=80, blank=True, db_index=True)
    district = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    country = models.CharField(max_length=2, default="IN")
    postal_code = models.CharField(max_length=12, blank=True, db_index=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    locale = models.CharField(max_length=10, default="en-IN")
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    contacts = models.JSONField(default=dict, blank=True, help_text="{emergency, operations, support}: name / phone; people are user references.")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PLANNED)
    status_reason = models.CharField(max_length=300, blank=True)
    effective_from = models.DateField(null=True, blank=True)
    closed_on = models.DateField(null=True, blank=True)
    ownership = models.CharField(max_length=18, choices=OWNERSHIP)
    operator_partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    operator_org = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", help_text="Accountable person (an existing user).")
    responsible_team = models.ForeignKey("organization.Team", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    capabilities = models.JSONField(default=list, blank=True)
    accessibility = models.JSONField(default=dict, blank=True, help_text="Recorded features only — never inferred from the type.")
    safety = models.JSONField(default=dict, blank=True, help_text="Restricted: exits, fire status, inspection. Needs locations.security.view.")
    capacity = models.JSONField(default=dict, blank=True, help_text="Configured capacity (customers/day, orders/hour, slots …). Stock capacity stays in Inventory.")
    service_radius_km = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    service_postcodes = models.JSONField(default=list, blank=True)
    service_cities = models.JSONField(default=list, blank=True)
    service_polygon = models.JSONField(default=list, blank=True, help_text="[[lat, lng], …] where a radius is not precise enough.")
    cost_center = models.ForeignKey("finance.CostCenter", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    profit_center = models.CharField(max_length=40, blank=True)
    is_temporary = models.BooleanField(default=False)
    temporary_until = models.DateField(null=True, blank=True)
    closure_plan = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    source = models.CharField(max_length=20, default="manual", help_text="manual | import | linked:<module>")
    warehouse = models.OneToOneField("inventory.Warehouse", on_delete=models.SET_NULL, null=True, blank=True, related_name="place")
    supply_node = models.OneToOneField("supplychain.SupplyNode", on_delete=models.SET_NULL, null=True, blank=True, related_name="place")
    partner_location = models.OneToOneField("relationships.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="place")
    store = models.OneToOneField("stores.Store", on_delete=models.SET_NULL, null=True, blank=True, related_name="place")
    merged_into = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="merged_from")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="loc_code_unique")]
        indexes = [models.Index(fields=["organization", "status"], name="loc_status_idx"), models.Index(fields=["latitude", "longitude"], name="loc_coords_idx")]

    def __str__(self):
        return f"{self.name} ({self.code})"


class Branch(BaseModel):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        SETUP = "under_setup", "Under setup"
        READY = "ready", "Ready for launch"
        ACTIVE = "active", "Active"
        TEMP_CLOSED = "temporarily_closed", "Temporarily closed"
        SUSPENDED = "suspended", "Suspended"
        RENOVATION = "renovation", "Under renovation"
        RELOCATING = "relocating", "Relocating"
        CONSOLIDATING = "consolidating", "Consolidating"
        DECOMMISSIONING = "decommissioning", "Decommissioning"
        CLOSED = "closed", "Closed"
        ARCHIVED = "archived", "Archived"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=24, help_text="Stable ID, e.g. BR-HYD-0001.")
    name = models.CharField(max_length=150)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="branches")
    org_unit = models.OneToOneField(OrgUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="branch_record",
                                    help_text="The branch in the organizational hierarchy (one record, shared).")
    business_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    department = models.ForeignKey("organization.Department", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    branch_type = models.CharField(max_length=20, choices=[("retail", "Retail / store"), ("service", "Service branch"), ("office", "Office"), ("hub", "Operations hub"),
                                                           ("pickup", "Pickup point"), ("popup", "Pop-up / temporary"), ("regional", "Regional branch")])
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    status_reason = models.CharField(max_length=300, blank=True)
    customer_status = models.CharField(max_length=10, choices=[("open", "Open to customers"), ("closed", "Closed to customers"), ("na", "Not customer-facing")], default="closed")
    operational_status = models.CharField(max_length=12, choices=[("operating", "Operating"), ("limited", "Limited"), ("down", "Not operating")], default="down")
    commercial_status = models.CharField(max_length=12, choices=[("selling", "Selling"), ("not_selling", "Not selling")], default="not_selling")
    lifecycle_stage = models.CharField(max_length=24, default="planning")
    is_temporary = models.BooleanField(default=False)
    temporary_until = models.DateField(null=True, blank=True)
    proposal = models.JSONField(default=dict, blank=True, help_text="Purpose, target area, expected demand, services, capacity, staff/equipment/inventory references, "
                                                                     "investment reference, operating model, partner involvement, risks, justification.")
    capacity = models.JSONField(default=dict, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    cost_center = models.ForeignKey("finance.CostCenter", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    profit_center = models.CharField(max_length=40, blank=True)
    expected_launch = models.DateField(null=True, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    opened_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    temp_closed_on = models.DateField(null=True, blank=True)
    reopen_planned_on = models.DateField(null=True, blank=True)
    closed_on = models.DateField(null=True, blank=True)
    relocated_from = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
                                       help_text="Previous site after a relocation (history keeps every move).")
    consolidated_into = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="consolidated_from")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="branch_code_unique")]

    def __str__(self):
        return f"{self.name} ({self.code})"


class LifecycleRequest(BaseModel):
    """Every controlled change goes through one of these: new branch launch, location approval, temporary / permanent
    closure, reopening, relocation, consolidation, address / ownership / coverage changes. Approved by someone else."""
    KINDS = [("location_approval", "New location"), ("branch_proposal", "Branch proposal"), ("launch", "Branch launch"), ("temporary_closure", "Temporary closure"),
             ("reopen", "Reopening"), ("permanent_closure", "Permanent closure"), ("relocation", "Relocation"), ("consolidation", "Consolidation"),
             ("address_change", "Address change"), ("ownership_change", "Ownership / operating model change"), ("coverage_change", "Service coverage change"),
             ("status_change", "Location status change")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=20)
    kind = models.CharField(max_length=20, choices=KINDS)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True, related_name="requests")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, null=True, blank=True, related_name="requests")
    proposed = models.JSONField(default=dict, blank=True, help_text="New values / target site / target branch.")
    previous = models.JSONField(default=dict, blank=True)
    impact = models.JSONField(default=dict, blank=True, help_text="Dependent services, orders, stock, shipments, people, partners — read from their modules.")
    reason = models.TextField()
    effective_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=[("pending", "Awaiting approval"), ("approved", "Approved"), ("applied", "Applied"), ("rejected", "Rejected"),
                                                      ("cancelled", "Cancelled")], default="pending")
    approval = models.ForeignKey("workflows.ApprovalRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    requested_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="loc_request_number_unique")]


class LocationEvent(BaseModel):
    """Append-only timeline and version history: every important change keeps old and new values."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, null=True, blank=True, related_name="events")
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, null=True, blank=True, related_name="events")
    kind = models.CharField(max_length=30, help_text="LocationCreated, BranchOpened, ServiceEnabled, OperatingHoursChanged, ManagerChanged …")
    summary = models.CharField(max_length=300)
    old = models.JSONField(default=dict, blank=True)
    new = models.JSONField(default=dict, blank=True)
    actor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["location", "-created_at"], name="loc_event_idx")]


class ManagerAssignment(BaseModel):
    """Role assignments (not employee records). History is kept; acting assignments end automatically."""
    ROLES = [("branch_manager", "Branch manager"), ("assistant", "Assistant manager"), ("operations", "Operations manager"), ("facility", "Facility manager"),
             ("regional", "Regional manager"), ("location_manager", "Location manager")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, null=True, blank=True, related_name="managers")
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, null=True, blank=True, related_name="managers")
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    role = models.CharField(max_length=18, choices=ROLES)
    kind = models.CharField(max_length=8, choices=[("primary", "Primary"), ("acting", "Acting"), ("backup", "Backup")], default="primary")
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    assigned_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-starts_on"]
        constraints = [models.CheckConstraint(condition=Q(kind__in=["primary", "backup"]) | Q(ends_on__isnull=False), name="loc_acting_needs_end")]


class LocationService(BaseModel):
    """Which Click service runs at a place, when, with what capacity and coverage. Commercial availability and price stay
    with Sales & Commerce; operational readiness with Operations."""
    SERVICES = [("food_pickup", "Food pickup"), ("food_prep", "Food preparation"), ("grocery", "Grocery / dark store"), ("parcel_dropoff", "Parcel drop-off"),
                ("parcel_pickup", "Parcel pickup"), ("pharmacy_pickup", "Pharmacy pickup"), ("delivery", "Delivery dispatch"), ("returns", "Returns"),
                ("customer_support", "Customer support"), ("service_booking", "Service booking"), ("repairs", "Repairs"), ("installation", "Installation"),
                ("retail", "Retail sales"), ("storage", "Storage"), ("fulfillment", "Fulfillment"), ("training", "Training"), ("events", "Events"),
                ("partner_onboarding", "Partner onboarding"), ("administration", "Administration")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="services")
    branch = models.ForeignKey(Branch, on_delete=models.SET_NULL, null=True, blank=True, related_name="services")
    service = models.CharField(max_length=20, choices=SERVICES)
    is_active = models.BooleanField(default=False)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    capacity = models.JSONField(default=dict, blank=True)
    service_area = models.JSONField(default=dict, blank=True, help_text="{postcodes, cities, radius_km} — overrides the location's coverage.")
    restrictions = models.CharField(max_length=300, blank=True)
    required_resources = models.JSONField(default=list, blank=True)
    required_compliance = models.JSONField(default=list, blank=True, help_text="Compliance item kinds that must be valid.")
    partner = models.ForeignKey("partners.Partner", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["location", "service"], name="loc_service_unique")]


class Schedule(BaseModel):
    """Operating hours per location / branch / service and purpose. A place can have many: pickup, warehouse, support …"""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="schedules")
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, null=True, blank=True, related_name="schedules")
    purpose = models.CharField(max_length=20, default="general", help_text="general | customer_service | pickup | delivery | warehouse | administration | support | food_prep | returns")
    kind = models.CharField(max_length=10, choices=[("standard", "Standard"), ("seasonal", "Seasonal"), ("special", "Special event"), ("holiday", "Holiday hours")], default="standard")
    weekly = models.JSONField(default=dict, help_text='{"mon": [["09:00","18:00"]], "sun": []} — empty list = closed.')
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["purpose", "kind"]


class Holiday(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    date = models.DateField()
    name = models.CharField(max_length=120)
    scope = models.CharField(max_length=10, choices=[("country", "Country"), ("state", "State"), ("company", "Company"), ("location", "Location")])
    state = models.CharField(max_length=80, blank=True)
    location = models.ForeignKey(Location, on_delete=models.CASCADE, null=True, blank=True, related_name="holidays")
    closed = models.BooleanField(default=True)
    hours = models.JSONField(default=list, blank=True, help_text="Holiday hours when not fully closed.")

    class Meta:
        ordering = ["date"]


class Blackout(BaseModel):
    """Temporary service suspension, maintenance window, emergency closure, capacity blackout or restriction."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="blackouts")
    service = models.CharField(max_length=20, blank=True, help_text="Blank = the whole location.")
    kind = models.CharField(max_length=12, choices=[("suspension", "Service suspension"), ("maintenance", "Maintenance window"), ("holiday", "Holiday closure"),
                                                    ("emergency", "Emergency closure"), ("capacity", "Capacity blackout"), ("restricted", "Restricted service")])
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-starts_at"]


class Facility(BaseModel):
    """Building → floor → area → room, counters, loading bays, kitchens … Not a warehouse bin (Inventory owns those)."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="facilities")
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="children")
    kind = models.CharField(max_length=14, choices=[("building", "Building"), ("floor", "Floor"), ("area", "Area"), ("room", "Room"), ("counter", "Counter"),
                                                    ("loading_bay", "Loading bay"), ("parking", "Parking"), ("storage", "Storage area"), ("customer", "Customer area"),
                                                    ("staff", "Staff area"), ("kitchen", "Kitchen"), ("service_desk", "Service desk"), ("security", "Security area"),
                                                    ("ops_area", "Operational area")])
    name = models.CharField(max_length=120)
    capacity = models.CharField(max_length=60, blank=True)
    restricted = models.BooleanField(default=False, help_text="Internal / security details hidden without locations.security.view.")
    notes = models.CharField(max_length=300, blank=True)


class LocationLink(BaseModel):
    """Explicit relationships: owned by, operated by, leased by, used by, serves, supplies … with purpose and period.
    Shared locations have one link per business unit / partner."""
    KINDS = [("owned_by", "Owned by"), ("operated_by", "Operated by"), ("managed_by", "Managed by"), ("leased_by", "Leased by"), ("used_by", "Used by"),
             ("serves", "Serves"), ("supports", "Supports"), ("near", "Near"), ("supplies", "Supplies"), ("receives_from", "Receives from"),
             ("connected_to", "Connected to"), ("shared_with", "Shared with")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="links")
    kind = models.CharField(max_length=14, choices=KINDS)
    party_type = models.CharField(max_length=14, choices=[("click", "Click"), ("business_unit", "Business unit"), ("partner", "Partner"), ("supplier", "Supplier"),
                                                          ("third_party", "Third party"), ("location", "Another location")])
    business_unit = models.ForeignKey(OrgUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    external = models.ForeignKey("relationships.ExternalOrganization", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    other_location = models.ForeignKey(Location, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    party_name = models.CharField(max_length=150, blank=True)
    purpose = models.CharField(max_length=200, blank=True)
    responsibility = models.CharField(max_length=200, blank=True)
    services = models.JSONField(default=list, blank=True)
    access = models.CharField(max_length=200, blank=True)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)


class AssetLink(BaseModel):
    """Asset → located at → location. Asset lifecycle stays with Finance fixed assets / IT asset management."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="assets")
    facility = models.ForeignKey(Facility, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    fixed_asset = models.ForeignKey("finance.FixedAsset", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    label = models.CharField(max_length=150, help_text="POS device, generator, CCTV … when not (yet) a fixed asset.")
    since = models.DateField(null=True, blank=True)
    until = models.DateField(null=True, blank=True)


class ComplianceItem(BaseModel):
    """Licences, permits, certifications, inspections, insurance and leases with expiry. Documents live in the central
    store. Recorded by one person and reviewed by someone else. Not legal advice."""
    KINDS = [("lease", "Lease"), ("property", "Property document"), ("licence", "Licence"), ("permit", "Permit"), ("certification", "Certification"),
             ("inspection", "Inspection"), ("insurance", "Insurance"), ("fire_noc", "Fire safety"), ("trade_licence", "Trade licence"), ("fssai", "Food licence (FSSAI)"),
             ("other", "Other")]
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="compliance")
    kind = models.CharField(max_length=14, choices=KINDS)
    reference = models.CharField(max_length=80, blank=True)
    issued_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    next_due_on = models.DateField(null=True, blank=True, help_text="Next inspection / renewal date.")
    document_id = models.UUIDField(null=True, blank=True)
    responsible = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=12, choices=[("recorded", "Recorded"), ("verified", "Verified"), ("rejected", "Rejected"), ("expired", "Expired"),
                                                      ("renewing", "Renewal in progress")], default="recorded")
    restricted = models.BooleanField(default=False, help_text="Lease / property documents: visible with locations.security.view only.")
    recorded_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewed_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["expires_on"]


class Checklist(BaseModel):
    """Readiness / opening / closing / relocation checklists. Each item names the module that owns the action."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, null=True, blank=True, related_name="checklists")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, null=True, blank=True, related_name="checklists")
    kind = models.CharField(max_length=10, choices=[("readiness", "Readiness / opening"), ("closing", "Closing"), ("relocation", "Relocation")])
    items = models.JSONField(default=list, help_text="[{key, category, label, owner_module, required, status: pending|done|na|failed, evidence, by, at}]")
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("complete", "Complete")], default="open")

    class Meta:
        ordering = ["-created_at"]


class SiteCandidate(BaseModel):
    """A candidate site for a proposed branch, scored on configurable criteria. AI may help analyse; never approves."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="candidates")
    name = models.CharField(max_length=150)
    address = models.CharField(max_length=300, blank=True)
    city = models.CharField(max_length=80, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    scores = models.JSONField(default=dict, blank=True, help_text="{criterion: 0–5}")
    cost_reference = models.CharField(max_length=120, blank=True, help_text="Reference to Finance / Procurement estimate (no accounting here).")
    expected_utilization_pct = models.PositiveSmallIntegerField(null=True, blank=True)
    risks = models.CharField(max_length=300, blank=True)
    notes = models.TextField(blank=True)
    selected = models.BooleanField(default=False)
    location = models.ForeignKey(Location, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class LocationRisk(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="risks")
    kind = models.CharField(max_length=20, choices=[("lease_expiry", "Lease expiry"), ("regulatory", "Regulatory"), ("capacity", "Capacity constraint"), ("safety", "Safety"),
                                                    ("infrastructure", "Infrastructure"), ("security", "Security"), ("partner_dependency", "Partner dependency"),
                                                    ("low_utilization", "Low utilization"), ("cost", "High operating cost (Finance reference)"),
                                                    ("concentration", "Geographic concentration")])
    level = models.CharField(max_length=8, choices=[("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")])
    reason = models.CharField(max_length=300)
    source = models.CharField(max_length=60, blank=True)
    status = models.CharField(max_length=10, choices=[("open", "Open"), ("mitigated", "Mitigated"), ("accepted", "Accepted"), ("closed", "Closed")], default="open")
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")


class DuplicateLocation(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    keep = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="+")
    duplicate = models.ForeignKey(Location, on_delete=models.CASCADE, related_name="+")
    reasons = models.JSONField(default=list)
    status = models.CharField(max_length=14, choices=[("open", "Open"), ("merged", "Merged"), ("not_duplicate", "Not a duplicate")], default="open")
    reviewed_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["keep", "duplicate"], name="loc_dup_pair_unique")]


class LocationPolicy(BaseModel):
    """Configurable rules: evaluation criteria and weights, readiness template, expiry alert days, duplicate radius."""
    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name="location_policy")
    evaluation_weights = models.JSONField(default=dict, blank=True)
    readiness_template = models.JSONField(default=list, blank=True)
    closing_template = models.JSONField(default=list, blank=True)
    expiry_alert_days = models.JSONField(default=list, blank=True)
    duplicate_radius_m = models.PositiveIntegerField(default=75)
