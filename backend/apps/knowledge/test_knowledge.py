"""Documents & Knowledge: controlled documents get a stable number and go draft → approval (not by the author) → published;
readers only ever get the published version, even while a revision is in progress; classification, department and shares
decide visibility in lists, search, global search and Ask Knowledge alike; external links stay off until switched on and
can be revoked; a legal hold blocks disposition, and disposal happens only after approval, with a certificate; Ask Knowledge
answers only from approved, published knowledge and logs what it couldn't answer."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.access.tests import os_seed, signed_in  # noqa: F401
from apps.knowledge import core
from apps.knowledge.models import Disposition, DocumentType, GlossaryTerm, LibraryDocument, RetentionPolicy, SearchLog

K = "/api/v1/os/knowledge"
pytestmark = pytest.mark.django_db
KM, RM, TARA, POOJA = "devika.menon@click.dev", "tarun.bhat@click.dev", "tara.singh@click.dev", "pooja.shah@click.dev"


def ok(r, code=200):
    assert r.status_code == code, r.content
    return r.json()


def err(r, code, status=None):
    assert r.status_code == (status or r.status_code) and r.json()["error"]["code"] == code, r.content
    return r.json()


def user(email):
    from apps.users.models import User

    return User.objects.get(email=email)


def contributor(org, email):
    from apps.access.models import Role, RoleAssignment

    RoleAssignment.objects.get_or_create(user=user(email), role=Role.objects.get(organization=org, key="document-contributor"), is_active=True)


def txt(name, body):
    return SimpleUploadedFile(name, body.encode(), content_type="text/plain")


def upload(c, org, key, title, body, **extra):
    t = DocumentType.objects.get(organization=org, key=key)
    out = ok(c.post(f"{K}/upload", {"file": txt(f"{title}.txt", body), "title": title, "doc_type_id": str(t.pk), **extra}, format="multipart"), 201)
    return out["results"][0]


def test_document_lifecycle_and_published_version_stays_authoritative(os_seed):
    contributor(os_seed, TARA)
    tara, km, pooja = signed_in(TARA), signed_in(KM), signed_in(POOJA)
    d = upload(tara, os_seed, "sop", "[TEST] Warehouse opening SOP", "Unlock, disarm alarm, check cold room temperature.")
    assert d["number"].startswith("SOP-") and d["status"] == "draft"
    err(pooja.get(f"{K}/r/documents/{d['id']}"), "not_found", 404)  # drafts are not visible to readers
    ok(tara.post(f"{K}/r/documents/{d['id']}/to/review", {}, format="json"))
    doc = LibraryDocument.objects.get(pk=d["id"])
    assert doc.approval_id and doc.status == "review"
    err(tara.post(f"{K}/r/documents/{d['id']}/to/approved", {}, format="json"), "permission_denied", 403)
    err(km.post(f"{K}/r/documents/{d['id']}/to/approved", {}, format="json"), "invalid_transition", 409)  # only via the engine
    tara.post(f"/api/v1/os/approvals/{doc.approval_id}/approve", {"comment": "mine"}, format="json")
    doc.refresh_from_db()
    assert doc.status == "review"  # the author can't approve their own document
    ok(km.post(f"/api/v1/os/approvals/{doc.approval_id}/approve", {"comment": "ok"}, format="json"))
    doc.refresh_from_db()
    assert doc.status == "approved"
    err(tara.post(f"{K}/r/documents/{d['id']}/to/published", {}, format="json"), "permission_denied", 403)
    ok(km.post(f"{K}/r/documents/{d['id']}/to/published", {}, format="json"))
    doc.refresh_from_db()
    assert doc.status == "published" and doc.published_version.label == "1.0" and doc.review_on  # SOPs get a review date
    p = ok(pooja.get(f"{K}/documents/{d['id']}/preview"))
    assert p["version"] == "1.0" and p["authoritative"] and "cold room" in p["text"]
    # a revision never replaces the published version for readers
    v = ok(tara.post(f"{K}/documents/{d['id']}/upload", {"file": txt("v2.txt", "Unlock, disarm alarm, check freezer logs.")}, format="multipart"), 201)
    assert v["version"] == "1.1"
    doc.refresh_from_db()
    assert doc.status == "draft" and doc.published_version.label == "1.0"
    p = ok(pooja.get(f"{K}/documents/{d['id']}/preview"))
    assert p["version"] == "1.0" and "freezer" not in p["text"]
    err(pooja.get(f"{K}/documents/{d['id']}/preview?version=1.1"), "permission_denied", 403)
    err(pooja.get(f"{K}/documents/{d['id']}/compare?a=1.0&b=1.1"), "permission_denied", 403)
    cmp = ok(tara.get(f"{K}/documents/{d['id']}/compare?a=1.0&b=1.1"))
    assert cmp["added"] >= 1 and cmp["removed"] >= 1
    # the shared file store also refuses draft versions to readers
    assert pooja.get(f"/api/v1/os/documents/{doc.store_id}/download?version=2").status_code == 404
    # identical file → flagged as a possible duplicate, never deleted
    again = upload(tara, os_seed, "sop", "[TEST] Copy of warehouse SOP", "Unlock, disarm alarm, check cold room temperature.")
    assert any(x["id"] == d["id"] for x in again["possibleDuplicates"])


def test_classification_search_and_sharing(os_seed):
    contributor(os_seed, TARA)
    tara, km = signed_in(TARA), signed_in(KM)
    secret = upload(km, os_seed, "board-document", "[TEST] Zephyr acquisition memo", "Highly confidential deal terms.",
                    classification="highly_restricted")
    for path in (f"{K}/r/documents/{secret['id']}", f"{K}/documents/{secret['id']}/preview"):
        err(tara.get(path), "not_found", 404)
    assert ok(tara.get(f"{K}/search?q=Zephyr"))["documents"] == []
    found = ok(tara.get("/api/v1/os/search?q=Zephyr"))
    assert not any("Zephyr" in str(item) for g in found["groups"] for item in g.get("items", g.get("results", [])))
    assert ok(km.get(f"{K}/search?q=Zephyr"))["documents"]
    # highly restricted: only named people, never an organization-wide share
    err(km.post(f"{K}/documents/{secret['id']}/share", {"kind": "organization"}, format="json"), "validation_error")
    ok(km.post(f"{K}/documents/{secret['id']}/share", {"kind": "user", "user_id": str(user(TARA).pk)}, format="json"), 201)
    assert ok(tara.get(f"{K}/search?q=Zephyr"))["documents"]
    # external links: off by default, only for published public / internal documents, revocable, counted
    pub = upload(km, os_seed, "company-profile", "[TEST] Company profile", "Click is a city super-app.")
    doc = LibraryDocument.objects.get(pk=pub["id"])
    core.publish(doc, doc.lversions.first(), user(KM))
    err(km.post(f"{K}/documents/{pub['id']}/share", {"kind": "external", "recipient_label": "Investor"}, format="json"), "external_sharing_off", 409)
    ok(km.patch(f"{K}/settings", {"allow_external_sharing": True}, format="json"))
    err(km.post(f"{K}/documents/{secret['id']}/share", {"kind": "external", "recipient_label": "x"}, format="json"), "validation_error")
    link = ok(km.post(f"{K}/documents/{pub['id']}/share", {"kind": "external", "recipient_label": "Investor"}, format="json"), 201)
    from rest_framework.test import APIClient

    anon = APIClient()
    out = anon.get(link["link"]).json()
    assert out["title"].endswith("Company profile") and "city super-app" in out["text"] and not out["canDownload"]
    assert anon.get(link["link"] + "?download=1").status_code == 403
    ok(km.post(f"{K}/shares/{link['id']}/revoke", {}, format="json"))
    assert anon.get(link["link"]).status_code == 404


def test_records_legal_hold_and_disposition(os_seed):
    rm, km = signed_in(RM), signed_in(KM)
    pol = RetentionPolicy.objects.get(organization=os_seed, name="Operational records")
    pol.status, pol.end_action = "active", "dispose"
    pol.save()
    d = upload(km, os_seed, "inspection-report", "[TEST] Old inspection", "Racking inspection, all closed.")
    doc = LibraryDocument.objects.get(pk=d["id"])
    doc.retention_start = timezone.localdate().replace(year=timezone.localdate().year - 5)
    core.apply_retention(doc)
    doc.save()
    assert doc.is_record and doc.retention_end < timezone.localdate()
    core.sweep(os_seed)
    x = Disposition.objects.get(document=doc)
    assert x.status == "proposed" and x.action == "dispose"  # proposed, never disposed automatically
    hold = ok(rm.post(f"{K}/r/holds", {"name": "[TEST] Dispute", "reason": "Preserve", "documents": [str(doc.pk)]}, format="json"), 201)
    x.refresh_from_db()
    assert x.status == "blocked"
    ok(rm.post(f"{K}/r/dispositions/{x.pk}/to/proposed", {}, format="json"))
    err(rm.post(f"{K}/r/dispositions/{x.pk}/to/in_approval", {}, format="json"), "legal_hold", 409)
    err(rm.post(f"{K}/holds/{hold['id']}/release", {"reason": ""}, format="json"), "validation_error")
    ok(rm.post(f"{K}/holds/{hold['id']}/release", {"reason": "Dispute settled"}, format="json"))
    ok(rm.post(f"{K}/r/dispositions/{x.pk}/to/in_approval", {}, format="json"))
    x.refresh_from_db()
    err(rm.post(f"{K}/dispositions/{x.pk}/execute", {}, format="json"), "invalid_transition", 409)
    rm.post(f"/api/v1/os/approvals/{x.approval_id}/approve", {"comment": "mine"}, format="json")
    x.refresh_from_db()
    assert x.status == "in_approval"  # the proposer can't approve their own disposition
    ok(km.post(f"/api/v1/os/approvals/{x.approval_id}/approve", {"comment": "ok"}, format="json"))
    out = ok(rm.post(f"{K}/dispositions/{x.pk}/execute", {}, format="json"))
    doc.refresh_from_db()
    assert out["status"] == "completed" and doc.status == "disposed" and out["certificate"]["sha256"] and out["certificate"]["files"]
    assert not doc.store.versions.first().file  # the file is gone, the record of it is not


def test_knowledge_ask_glossary_and_templates(os_seed):
    contributor(os_seed, TARA)
    tara, km, pooja = signed_in(TARA), signed_in(KM), signed_in(POOJA)
    a = ok(tara.post(f"{K}/r/articles", {"title": "[TEST] Booking a meeting room", "kind": "howto", "summary": "Use Workspace > Rooms to book.",
                                         "body": "Open Workspace, choose Rooms, pick a slot and confirm the meeting room booking."}, format="json"), 201)
    q = "How do I book a meeting room?"
    assert not ok(pooja.post(f"{K}/ask", {"question": q}, format="json"))["answered"]  # draft knowledge is not authoritative
    ok(tara.post(f"{K}/r/articles/{a['id']}/to/review", {}, format="json"))
    from apps.knowledge.models import KnowledgeArticle

    art = KnowledgeArticle.objects.get(pk=a["id"])
    ok(km.post(f"/api/v1/os/approvals/{art.approval_id}/approve", {"comment": "ok"}, format="json"))
    ok(km.post(f"{K}/r/articles/{a['id']}/to/published", {}, format="json"))
    out = ok(pooja.post(f"{K}/ask", {"question": q}, format="json"))
    assert out["answered"] and out["sources"][0]["version"] == "1.0" and "According to" in out["answer"]
    nope = ok(pooja.post(f"{K}/ask", {"question": "What is the submarine refuelling procedure?"}, format="json"))
    assert not nope["answered"] and SearchLog.objects.filter(query__icontains="submarine", answered=False).exists()
    # editing a published article keeps v1.0 live for readers
    ok(tara.patch(f"{K}/r/articles/{a['id']}", {"body": "Rooms are now booked in the Facilities app."}, format="json"))
    assert "Workspace" in ok(pooja.get(f"{K}/articles/{a['id']}/read"))["body"]
    # glossary: changing an approved definition keeps the old one and needs approval again
    t = GlossaryTerm.objects.filter(organization=os_seed, term="GTV").first()
    ok(km.patch(f"{K}/r/glossary/{t.pk}", {"definition": "Gross transaction value of completed orders including taxes."}, format="json"))
    t.refresh_from_db()
    assert t.version == 2 and t.status == "draft" and t.history[-1]["version"] == 1
    # templates: placeholders must be declared; only approved templates generate, and the result is a draft
    err(km.post(f"{K}/r/templates", {"name": "[TEST] Bad", "body": "Hi {{name}}", "fields": []}, format="json"), "validation_error")
    mm = ok(km.get(f"{K}/r/templates?q=Meeting%20minutes&status=approved"))["results"][0]
    out = ok(tara.post(f"{K}/templates/{mm['id']}/generate", {"values": {"meeting_title": "Ops sync", "meeting_date": "15 Dec", "attendees": "Ops"}},
                       format="json"), 201)
    assert out["status"] == "draft" and out["number"].startswith("MIN-")
