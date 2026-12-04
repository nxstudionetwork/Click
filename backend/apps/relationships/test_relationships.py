"""Module 8 — Partners & Suppliers: one organization with independent partner and supplier relationships, duplicate
detection, onboarding → verification → documents → activation by someone else, lifecycle changes applied to the real
partner / supplier records, corrective actions before reinstatement, supplier terms through approval, the supplier
portal's data isolation and explainable risk."""

from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.relationships.models import ExternalOrganization, Relationship

R = "/api/v1/os/partners"
pytestmark = pytest.mark.django_db


def approve(email, approval_id, ok=200):
    r = signed_in(email).post(f"/api/v1/os/approvals/{approval_id}/approve", {"comment": "ok"}, format="json")
    assert r.status_code == ok, r.content
    return r


def make_partner(name="Spice Route Kitchen", status="active"):
    from apps.partners.models import Partner, PartnerCategory, PartnerType

    pt, _ = PartnerType.objects.get_or_create(slug="test-food", defaults={"name": "Food"})
    pc, _ = PartnerCategory.objects.get_or_create(slug="test-restaurant", partner_type=pt, defaults={"name": "Restaurant"})
    return Partner.objects.create(partner_type=pt, category=pc, status=status, business_name=name, partner_code=f"PT-{name[:4].upper()}{Partner.objects.count()}")


def test_one_organization_two_independent_relationships_and_duplicates(os_seed):
    from apps.procurement.models import Supplier

    meera = signed_in("meera.nair@click.dev")
    body = {"legalName": "Swift Logistics Pvt Ltd", "taxId": "36ABCDE1234F1Z5", "city": "Hyderabad"}
    r = meera.post(f"{R}/organizations", body, format="json")
    assert r.status_code == 201, r.content
    org = ExternalOrganization.objects.get(pk=r.json()["id"])
    dup = meera.post(f"{R}/organizations", {"legalName": "SWIFT LOGISTICS PRIVATE LIMITED"}, format="json")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "possible_duplicate"  # never created or merged silently
    assert meera.post(f"{R}/organizations", {"legalName": "Bad GST Co", "taxId": "12345"}, format="json").status_code == 400
    sup = Supplier.objects.filter(organization=os_seed).exclude(pk__in=Relationship.objects.filter(supplier__isnull=False).values("supplier_id")).first() \
        or Supplier.objects.create(organization=os_seed, code="SUP-T9", legal_name="Swift Logistics Pvt Ltd", status="active")
    partner = make_partner("Swift Riders")
    assert meera.post(f"{R}/organizations/{org.pk}/relationships", {"kind": "logistics_partner", "supplierId": str(sup.pk)}, format="json").json()["error"]["code"] \
        == "relationship_mismatch"  # a partner relationship never points at a supplier record
    a = meera.post(f"{R}/organizations/{org.pk}/relationships", {"kind": "logistics_partner", "partnerId": str(partner.pk)}, format="json")
    b = meera.post(f"{R}/organizations/{org.pk}/relationships", {"kind": "supplier", "supplierId": str(sup.pk)}, format="json")
    assert a.status_code == 201 and b.status_code == 201, (a.content, b.content)
    assert org.relationships.count() == 2
    ra, rb = Relationship.objects.get(pk=a.json()["id"]), Relationship.objects.get(pk=b.json()["id"])
    assert ra.side == "partner" and rb.side == "supplier" and ra.partner_id and not ra.supplier_id and rb.supplier_id and not rb.partner_id
    assert meera.post(f"{R}/organizations/{org.pk}/relationships", {"kind": "supplier", "supplierId": str(sup.pk)}, format="json").status_code == 409


def test_onboarding_verification_and_activation_by_someone_else(os_seed):
    from apps.procurement.models import Supplier

    omar, meera = signed_in("omar.siddiqui@click.dev"), signed_in("meera.nair@click.dev")
    org = omar.post(f"{R}/organizations", {"legalName": "Packwell Industries", "city": "Pune"}, format="json").json()
    sup = Supplier.objects.create(organization=os_seed, code="SUP-T10", legal_name="Packwell Industries", status="registered")
    rel = omar.post(f"{R}/organizations/{org['id']}/relationships", {"kind": "supplier", "supplierId": str(sup.pk)}, format="json").json()
    assert rel["status"] == "application"
    assert omar.post(f"{R}/relationships/{rel['id']}/onboarding", {}, format="json").status_code == 201
    r = omar.post(f"{R}/relationships/{rel['id']}/activate", {}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "onboarding_incomplete"  # can't bypass onboarding
    detail = omar.get(f"{R}/relationships/{rel['id']}").json()
    case = detail["onboarding"]
    for it in case["items"]:
        status = "done" if it["required"] else "na"
        assert omar.post(f"{R}/relationships/{rel['id']}/item", {"caseId": case["id"], "key": it["key"], "status": status}, format="json").status_code == 201
    assert omar.post(f"{R}/relationships/{rel['id']}/check", {"check": "tax_registration", "status": "passed"}, format="json").status_code == 400  # evidence needed
    for chk in detail["requiredChecks"]:
        assert omar.post(f"{R}/relationships/{rel['id']}/check", {"check": chk, "status": "passed", "evidence": "Certificate reviewed against portal"},
                         format="json").status_code == 201
    r = omar.post(f"{R}/relationships/{rel['id']}/activate", {}, format="json")
    assert r.status_code == 201, r.content
    approve("omar.siddiqui@click.dev", r.json()["approvalId"], ok=403)  # the onboarding officer can't approve their own case
    approve("meera.nair@click.dev", r.json()["approvalId"])
    rr = Relationship.objects.get(pk=rel["id"])
    sup.refresh_from_db()
    assert rr.status == "active" and rr.activated_at and sup.status == "active"
    assert meera.get(f"{R}/relationships/{rel['id']}").json()["actions"][0]["action"] == "Activate"


def test_suspension_applies_to_partner_and_reinstatement_needs_closed_capa(os_seed):
    meera, omar = signed_in("meera.nair@click.dev"), signed_in("omar.siddiqui@click.dev")
    partner = make_partner("Curry Leaf")
    org = meera.post(f"{R}/organizations", {"legalName": "Curry Leaf Foods"}, format="json").json()
    rel = meera.post(f"{R}/organizations/{org['id']}/relationships", {"kind": "restaurant_partner", "partnerId": str(partner.pk)}, format="json").json()
    assert rel["status"] == "active"
    assert omar.post(f"{R}/relationships/{rel['id']}/lifecycle", {"action": "suspend", "reason": "short"}, format="json").json()["error"]["code"] == "reason_required"
    r = omar.post(f"{R}/relationships/{rel['id']}/lifecycle", {"action": "suspend", "reason": "Repeated food-safety complaints under investigation."}, format="json")
    assert r.status_code == 201
    partner.refresh_from_db()
    assert partner.status == "active"  # nothing happens before approval
    approve("meera.nair@click.dev", r.json()["approvalId"])
    partner.refresh_from_db()
    assert partner.status == "suspended" and not partner.is_available
    assert Relationship.objects.get(pk=rel["id"]).status == "temporarily_suspended"
    capa = meera.post(f"{R}/relationships/{rel['id']}/capa", {"issue": "Food-safety complaints", "source": "complaint"}, format="json").json()
    assert omar.post(f"{R}/relationships/{rel['id']}/lifecycle", {"action": "reinstate", "reason": "Kitchen audit passed after training."}, format="json") \
        .json()["error"]["code"] == "corrective_actions_open"
    steps = [("investigating", {"investigation": "Visited kitchen"}), ("action", {"rootCause": "Cold-chain lapse"}), ("verifying", {"action": "New chiller + training"})]
    for st, extra in steps:
        assert meera.post(f"{R}/records/capa/{capa['id']}", {"status": st, **extra}, format="json").status_code == 200
    assert meera.post(f"{R}/records/capa/{capa['id']}", {"status": "closed", "verification": "Audit passed"}, format="json").status_code == 403  # owner can't close
    assert omar.post(f"{R}/records/capa/{capa['id']}", {"status": "closed", "verification": "Audit passed"}, format="json").status_code == 403  # no case.manage
    from apps.relationships.models import CorrectiveAction
    from apps.users.models import User

    CorrectiveAction.objects.filter(pk=capa["id"]).update(owner=User.objects.get(email="omar.siddiqui@click.dev"))
    assert meera.post(f"{R}/records/capa/{capa['id']}", {"status": "closed", "verification": "Audit passed"}, format="json").status_code == 200
    r = omar.post(f"{R}/relationships/{rel['id']}/lifecycle", {"action": "reinstate", "reason": "Kitchen audit passed after training."}, format="json")
    approve("meera.nair@click.dev", r.json()["approvalId"])
    partner.refresh_from_db()
    assert partner.status == "active"
    assert Relationship.objects.get(pk=rel["id"]).actions.count() == 2  # history kept


def test_supplier_terms_through_approval_update_procurement(os_seed):
    from apps.procurement.models import Supplier

    rel = Relationship.objects.filter(organization=os_seed, supplier__isnull=False, status="active").select_related("supplier").first()
    tanvi = signed_in("tanvi.joshi@click.dev")
    r = tanvi.post(f"{R}/relationships/{rel.pk}/terms", {"paymentTermsDays": 45, "leadTimeDays": 6, "moq": "10 cartons"}, format="json")
    assert r.status_code == 201, r.content
    assert Supplier.objects.get(pk=rel.supplier_id).payment_terms_days != 45  # not applied before approval
    approve("meera.nair@click.dev", r.json()["approvalId"])
    approve("priya.menon@click.dev", r.json()["approvalId"])  # Finance review
    assert Supplier.objects.get(pk=rel.supplier_id).payment_terms_days == 45


def test_supplier_portal_isolation(os_seed):
    from apps.finance import ledger
    from apps.procurement.models import ProcurementCategory, PurchaseOrder, Supplier
    from apps.users.models import User

    kal_rel = Relationship.objects.get(organization=os_seed, supplier__legal_name__startswith="Kalpana")
    other = Supplier.objects.filter(organization=os_seed).exclude(pk=kal_rel.supplier_id).first()
    kabir = User.objects.get(email="kabir.malhotra@click.dev")
    common = dict(organization=os_seed, entity=ledger.default_entity(os_seed), category=ProcurementCategory.objects.get(organization=os_seed, code="OFF-STAT"),
                  status="sent", created_by=kabir, total=D("1000"))
    mine = PurchaseOrder.objects.create(number="PO-P1", supplier=kal_rel.supplier, **common)
    theirs = PurchaseOrder.objects.create(number="PO-P2", supplier=other, **common)
    portal = signed_in("orders@kalpana.example", "other")
    data = portal.get(f"{R}/portal").json()
    numbers = [o["number"] for o in data["orders"]]
    assert "PO-P1" in numbers and "PO-P2" not in numbers  # Supplier A never sees Supplier B's orders
    assert portal.post(f"{R}/portal/orders/{theirs.pk}/confirm", {"result": "accepted"}, format="json").status_code == 404
    r = portal.post(f"{R}/portal/orders/{mine.pk}/confirm", {"result": "accepted", "note": "Dispatch Friday"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    for path in ("organizations", "relationships", "home", "lists/flags"):
        assert portal.get(f"{R}/{path}").status_code == 403  # no admin pages
    assert portal.get("/api/v1/os/procurement/orders").status_code == 403
    assert portal.get("/api/v1/os/finance/payments").status_code == 403


def test_risk_is_explainable_and_flags_are_not_findings(os_seed):
    from apps.procurement.models import Supplier
    from apps.relationships import quality
    from apps.relationships.models import RelationshipFlag

    meera = signed_in("meera.nair@click.dev")
    rel = Relationship.objects.filter(organization=os_seed, supplier__isnull=False).first()
    meera.post(f"{R}/relationships/{rel.pk}/document", {"docType": "insurance_certificate", "expiresOn": str(timezone.localdate() - timezone.timedelta(days=3))},
               format="json")
    r = meera.post(f"{R}/relationships/{rel.pk}/risk", {"mitigation": "Renewal requested"}, format="json")
    assert r.status_code == 201
    risk = meera.get(f"{R}/relationships/{rel.pk}").json()["risk"]
    assert any("expired" in f["reason"] and f["source"] == "documents" for f in risk["factors"])
    sups = list(Supplier.objects.filter(organization=os_seed)[:2])
    Supplier.objects.filter(pk__in=[s.pk for s in sups]).update(bank_last4="9999", bank_ifsc="HDFC0001111")
    quality.detect(os_seed)
    f = RelationshipFlag.objects.get(kind="duplicate_bank_account")
    assert f.status == "open" and "Verify independently" in f.description
    r = meera.post(f"{R}/records/flags/{f.pk}", {"status": "resolved"}, format="json")
    assert r.status_code == 400  # resolution must say what was found
    assert meera.post(f"{R}/records/flags/{f.pk}", {"status": "dismissed", "resolution": "Group companies sharing a treasury account — confirmed."},
                      format="json").status_code == 200


def test_graph_import_dry_run_and_missing_document_alert(os_seed):
    from django.core.files.uploadedfile import SimpleUploadedFile

    meera = signed_in("meera.nair@click.dev")
    org = ExternalOrganization.objects.filter(organization__isnull=False).first()
    g = meera.get(f"{R}/organizations/{org.pk}/graph")
    assert g.status_code == 200, g.content
    assert g.json()["organization"]["code"] == org.code
    assert meera.get(f"{R}/organizations/{org.pk}/nope").status_code == 404
    csv_text = "legal_name,tax_id,city,unknown_col\nNorthwind Traders Pvt Ltd,,Pune,x\n,,Delhi,\nBad Gst Co,12345,Pune,\nNorthwind Traders Pvt Ltd,,Pune,\n"
    before = ExternalOrganization.objects.count()
    dry = meera.post(f"{R}/organizations", {"file": SimpleUploadedFile("o.csv", csv_text.encode()), "dry_run": "true"}, format="multipart")
    assert dry.status_code == 200, dry.content
    j = dry.json()
    assert j["dryRun"] and j["valid"] == 1 and j["ignoredColumns"] == ["unknown_col"]
    assert {e["row"] for e in j["errors"]} == {3, 4, 5}
    assert ExternalOrganization.objects.count() == before  # nothing written on a dry run
    real = meera.post(f"{R}/organizations", {"file": SimpleUploadedFile("o.csv", csv_text.encode()), "dry_run": "false"}, format="multipart")
    assert real.json()["created"] == 1 and ExternalOrganization.objects.count() == before + 1
    again = meera.post(f"{R}/organizations", {"file": SimpleUploadedFile("o.csv", b"legal_name\nNorthwind Traders Pvt Ltd\n"), "dry_run": "false"}, format="multipart")
    assert again.json()["created"] == 0 and again.json()["duplicates"]  # possible duplicate skipped, never merged
    # importing needs create permission
    assert signed_in("orders@kalpana.example", access_type="other").post(f"{R}/organizations", {"file": SimpleUploadedFile("o.csv", b"legal_name\nX\n")},
                                                                         format="multipart").status_code == 403
    comp = meera.get(f"{R}/lists/compliance")
    assert comp.status_code == 200 and "missing" in comp.json()
