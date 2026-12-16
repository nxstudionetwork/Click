"""
End-to-end health check of the customer app against a real database, without changing it.

    python manage.py smoke_check                 # uses the development test customer
    python manage.py smoke_check --email you@x   # any customer account

Everything runs inside one transaction that is rolled back at the end, so no order, booking or customer is left
behind. It checks:

  1. Read endpoints  every GET the customer app calls (taken from packages/api) answers without an error
  2. Order flow      customer adds to cart and places a cash order -> the restaurant partner sees it in Work ->
                     accepts it -> the customer sees "confirmed"           (customer app <-> partner app)
  3. Isolation       another customer can't read, cancel or pay this customer's records, and a signed-out
                     visitor can't read them

Exit code 1 if anything fails, so it can run in CI or before a release.
"""

import pathlib
import re
import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test.utils import override_settings
from rest_framework.test import APIClient

API = "/api/v1"
NEEDS_INPUT = {"/hotels/search", "/travel/dates"}  # searches that rightly refuse a request without a place / date


class _Rollback(Exception):
    pass


class _SafeClient(APIClient):
    """Each request runs in its own savepoint: an endpoint that hits a database error (e.g. a missing table) is
    reported as a 500 for that endpoint instead of aborting the whole check."""

    def generic(self, *args, **kwargs):
        sid = transaction.savepoint()
        try:
            response = super().generic(*args, **kwargs)
        except Exception:  # noqa: BLE001 — reported as a failure of that endpoint
            transaction.savepoint_rollback(sid)
            from django.http import HttpResponseServerError

            return HttpResponseServerError()
        if response.status_code >= 500:
            transaction.savepoint_rollback(sid)
        else:
            transaction.savepoint_commit(sid)
        return response


class Command(BaseCommand):
    help = "Check the customer app end to end (read endpoints, customer -> partner order flow, customer isolation) without changing data."

    def add_arguments(self, parser):
        parser.add_argument("--email", default=getattr(settings, "CLICK_DEV_TEST_CUSTOMER_EMAIL", "test.customer@click.local"))

    def handle(self, *args, **opts):
        from apps.users.models import User

        user = User.objects.filter(email=opts["email"], is_active=True).select_related("customer_profile").first()
        if user is None or not hasattr(user, "customer_profile"):
            raise CommandError(f"No active customer with email {opts['email']} (run seed_dev_data for the test customer).")
        self.failures: list[str] = []
        with override_settings(ALLOWED_HOSTS=["*"], REST_FRAMEWORK={**settings.REST_FRAMEWORK, "DEFAULT_THROTTLE_CLASSES": []}):
            try:
                with transaction.atomic():
                    self.read_endpoints(user)
                    self.order_flow(user)
                    self.isolation(user)
                    raise _Rollback()
            except _Rollback:
                pass
        if self.failures:
            self.stdout.write(self.style.ERROR(f"\n{len(self.failures)} problem(s):"))
            for f in self.failures:
                self.stdout.write(f"  - {f}")
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS("\nAll checks passed. Nothing was changed (everything was rolled back)."))

    # --- helpers ---------------------------------------------------------------------------------------------------

    def client(self, user=None):
        c = _SafeClient(SERVER_NAME="localhost", raise_request_exception=False)
        if user is not None:
            c.force_authenticate(user)
        return c

    def expect(self, ok: bool, label: str):
        self.stdout.write(f"  {'ok  ' if ok else 'FAIL'}  {label}")
        if not ok:
            self.failures.append(label)

    # --- 1. read endpoints -----------------------------------------------------------------------------------------

    def read_endpoints(self, user):
        self.stdout.write("\n1. Read endpoints")
        src = pathlib.Path(settings.BASE_DIR).parent / "packages" / "api" / "src"
        skip = {"os.ts", "os-home.ts", "os-modules.ts", "people.ts"}
        paths = set()
        for f in src.glob("*.ts"):
            if f.name in skip or f.name.startswith("partner") or f.name.endswith(".test.ts"):
                continue
            for m in re.finditer(r"request<[^>]*?>\(\s*[`'\"]([^`'\"$]+)[`'\"]\s*(,\s*\{([^}]*)\})?\s*\)", f.read_text(encoding="utf-8"), re.S):
                if "method" in (m.group(3) or "") and "GET" not in (m.group(3) or ""):
                    continue
                if not m.group(1).startswith("/partner"):  # partner endpoints are checked by the partner app
                    paths.add(m.group(1).split("?")[0])
        c = self.client(user)
        bad = []
        for p in sorted(paths - NEEDS_INPUT):
            r = c.get(API + p, HTTP_X_CLICK_CLIENT="customer")
            if r.status_code >= 400:
                bad.append(f"{r.status_code} {p}")
        self.expect(not bad, f"{len(paths - NEEDS_INPUT)} customer GET endpoints answer" + (f" ({', '.join(bad[:5])})" if bad else ""))

    # --- 2. customer -> partner order flow -------------------------------------------------------------------------

    def order_flow(self, user):
        from apps.catalog.models import Product
        from apps.partners.models import PartnerStore

        self.stdout.write("\n2. Order flow: customer app -> partner app -> customer app")
        link = (PartnerStore.objects.filter(store__store_type="restaurant", store__status="active", partner__status__in=["active", "verified"])
                .select_related("store", "partner").first())
        if link is None:
            self.expect(False, "a restaurant operated by a partner exists (run seed_dev_data)")
            return
        product = Product.objects.filter(store=link.store, is_active=True, is_available=True).order_by("price").first()
        owner = link.partner.memberships.filter(role="owner").select_related("user").first()
        address = user.customer_profile.addresses.order_by("-is_default").first()
        if not (product and owner and address):
            self.expect(False, f"{link.store.name} has a product and an owner, and the customer has an address")
            return
        c = self.client(user)
        c.delete(API + "/customer/cart")
        import math

        qty = max(1, math.ceil((link.store.min_order_amount or 0) / product.price) + 1) if product.price else 1
        r = c.post(API + "/customer/cart/items", {"productId": str(product.id), "quantity": min(qty, 20)}, format="json")
        self.expect(r.status_code in (200, 201), f"customer adds {product.name} to the cart")
        r = c.post(API + "/customer/orders", {"addressId": str(address.id), "paymentMethod": "cash_on_delivery",
                                              "idempotencyKey": str(uuid.uuid4())}, format="json")
        if r.status_code != 201:
            self.expect(False, f"customer places the order ({r.status_code} {str(r.content[:120])})")
            return
        order = r.json()
        self.expect(order["status"] == "placed", f"order {order['number']} is placed")
        p = self.client(owner.user)
        work = p.get(API + "/partner/work").json()
        found = None
        stack = [work]
        while stack and found is None:  # the work list is nested; find this order anywhere in it
            node = stack.pop()
            if isinstance(node, dict):
                if str(node.get("id")) == order["id"]:
                    found = node
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
        self.expect(found is not None, f"{link.store.name} sees the order in the partner app")
        if found:
            r = p.post(f"{API}/partner/work/{found.get('kind', 'order')}/{order['id']}/accept", {}, format="json")
            self.expect(r.status_code == 200, "the partner accepts it")
        status = c.get(f"{API}/customer/orders/{order['id']}").json().get("status")
        self.expect(status == "confirmed", f"the customer sees it as confirmed (got {status})")

    # --- 3. isolation ----------------------------------------------------------------------------------------------

    def isolation(self, user):
        from apps.customers.models import CustomerProfile
        from apps.users.models import User

        self.stdout.write("\n3. Customer isolation")
        owner = user.customer_profile
        targets = []
        for model, prefix, field in [
            ("apps.orders.models.Order", "/customer/orders/", "customer"), ("apps.rides.models.Ride", "/customer/rides/", "customer"),
            ("apps.parcels.models.ParcelOrder", "/customer/parcels/", "customer"), ("apps.bookings.models.Booking", "/customer/bookings/", "customer"),
            ("apps.hotels.models.HotelBooking", "/customer/hotels/bookings/", "customer"),
            ("apps.travel.models.TravelBooking", "/customer/travel/bookings/", "customer"),
            ("apps.experiences.models.ExperienceBooking", "/customer/experiences/bookings/", "customer"),
            ("apps.eventhub.models.EventBooking", "/customer/eventhub/bookings/", "customer"),
            ("apps.professionals.models.ServiceBooking", "/customer/services/bookings/", "customer"),
            ("apps.support.models.SupportTicket", "/customer/support/tickets/", "customer"),
            ("apps.customers.models.Address", "/customer/addresses/", "customer"),
        ]:
            mod, name = model.rsplit(".", 1)
            M = getattr(__import__(mod, fromlist=[name]), name)
            obj = M.objects.filter(**{field: owner}).order_by("-created_at").first()
            if obj:
                targets.append((prefix + str(obj.id), name))
        intruder = User.objects.create_user(f"smoke-{uuid.uuid4().hex[:8]}@click.test", uuid.uuid4().hex, full_name="Smoke Check")
        CustomerProfile.objects.create(user=intruder)
        other, anon = self.client(intruder), self.client()
        leaks = []
        for path, kind in targets:
            if other.get(API + path, HTTP_X_CLICK_CLIENT="customer").status_code < 400:
                leaks.append(f"read {kind}")
            for action in ("cancel", "pay"):
                if other.post(API + path + "/" + action, {"reason": "smoke check", "method": "upi"}, format="json").status_code < 400:
                    leaks.append(f"{action} {kind}")
            if anon.get(API + path).status_code not in (401, 403):
                leaks.append(f"anonymous read {kind}")
        self.expect(not leaks, f"{len(targets)} kinds of records stay private" + (f" (LEAKS: {', '.join(leaks)})" if leaks else ""))
