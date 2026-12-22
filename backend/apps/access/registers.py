"""
Typed registers for Business OS modules. One declarative `Kind` gives a record type:

  * a scoped, searchable, filterable, paginated list with CSV export (`GET r/<kind>`),
  * validated create / edit (`POST r/<kind>`, `PATCH r/<kind>/<id>`) — every foreign key is checked to belong to the
    caller's organization, choices are enforced, and only declared fields are written,
  * guarded status transitions (`POST r/<kind>/<id>/to/<status>`) with an allowed-transition map, optional reasons,
    per-status permissions, module guards (segregation of duties, evidence, approvals) and a history row each time,
  * the field / column spec the shared frontend Register screen renders (`GET r/<kind>/meta`).

Permissions are checked on every call; the list is filtered with the caller's scope before anything is returned, and
detail / edit / transition look the record up inside that same filtered set, so an ID typed into a URL never reveals a
record the person can't see. Modules keep their special flows (approvals, signatures, validation) in their own code and
use these hooks to enforce them — registers never bypass a module rule.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status as http
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api.exceptions import DomainError

TEXT_TYPES = ("text", "textarea")


@dataclass
class F:
    name: str
    label: str
    type: str = "text"  # text textarea number money int date datetime select multiselect checkbox user fk list json
    required: bool = False
    options: Any = None  # list[(value, label)] or callable(ctx) -> list[(value, label)]; for fk: callable(ctx) -> queryset
    half: bool = True
    create: bool = True
    edit: bool = True
    hint: str = ""
    max: int = 0
    label_of: Callable | None = None  # fk: obj -> label
    sensitive: str = ""  # permission needed to see / write this field (field-level security)


@dataclass
class Kind:
    key: str
    label: str
    model: type
    view: str
    manage: str
    fields: list
    columns: list  # [(key, label, fn(obj) -> json-able)]
    module: str = ""
    series: str = ""
    number_field: str = "number"
    title_field: str = "title"
    statuses: dict | None = None  # {from: [to, ...]}
    status_field: str = "status"
    status_perm: dict = field(default_factory=dict)  # {to: permission}
    reason_on: tuple = ()
    guard: Callable | None = None  # (ctx, request, obj, to, data) -> None, raises DomainError
    after: Callable | None = None  # (ctx, request, obj, from_, to, data)
    on_create: Callable | None = None  # (ctx, request, obj, data)
    on_edit: Callable | None = None  # (ctx, request, obj, data, changed)
    scope: dict | None = None  # ScopeSet.q kwargs; None = whole organization once `view` is held
    visible: Callable | None = None  # (ctx, qs) -> qs  (confidential records, membership …)
    can_edit: Callable | None = None  # (ctx, obj) -> bool
    defaults: Callable | None = None  # (ctx, request, data) -> dict of extra create kwargs
    search: tuple = ("title",)
    filters: tuple = ("status",)
    ordering: tuple = ("-created_at",)
    related: tuple = ()  # select_related
    detail: Callable | None = None  # (ctx, obj) -> extra dict for the drawer
    event: Callable | None = None  # (obj, kind, from_, to, actor, reason) history writer
    create_perm: str = ""
    org_field: str = "organization"
    desc: str = ""


# ---------------------------------------------------------------------------------------------------------------------
def _opts(ctx, f: F):
    o = f.options(ctx) if callable(f.options) else (f.options or [])
    if f.type in ("fk",):
        return [(str(x.pk), f.label_of(x) if f.label_of else str(x)) for x in o[:500]]
    if f.type == "user":
        from apps.access.models import OSAccount

        return [(str(a.user_id), a.user.full_name or a.user.email) for a in OSAccount.objects.filter(
            organization=ctx.organization, kind="employee", user__is_active=True).select_related("user").order_by("user__full_name")[:800]]
    return [(str(v), lbl) for v, lbl in o]


def _bad(name, msg):
    raise DomainError(msg, code="validation_error", details={name: [msg]})


def clean(ctx, f: F, raw):
    """Validate one incoming value for a field; returns what to store (FK fields return the model instance)."""
    if raw in (None, "") or (f.type in ("multiselect", "list") and raw in ([], "")):
        if f.required:
            _bad(f.name, "Required.")
        return [] if f.type in ("multiselect", "list") else (False if f.type == "checkbox" else None)
    t = f.type
    if t in TEXT_TYPES:
        s = str(raw).strip()
        lim = f.max or (5000 if t == "textarea" else 200)
        if len(s) > lim:
            _bad(f.name, f"At most {lim} characters.")
        return s
    if t in ("number", "money"):
        try:
            v = Decimal(str(raw))
        except InvalidOperation:
            _bad(f.name, "Enter a number.")
        if t == "money" and v < 0:
            _bad(f.name, "Can't be negative.")
        return v
    if t == "int":
        try:
            return int(raw)
        except (TypeError, ValueError):
            _bad(f.name, "Enter a whole number.")
    if t == "date":
        d = raw if isinstance(raw, date) else parse_date(str(raw)[:10])
        if d is None:
            _bad(f.name, "Enter a valid date.")
        return d
    if t == "datetime":
        d = raw if isinstance(raw, datetime) else parse_datetime(str(raw))
        if d is None:
            _bad(f.name, "Enter a valid date and time.")
        return timezone.make_aware(d) if timezone.is_naive(d) else d
    if t == "checkbox":
        return raw in (True, "true", "1", 1, "on")
    if t == "select":
        if str(raw) not in {v for v, _ in _opts(ctx, f)}:
            _bad(f.name, "Choose one of the options.")
        return str(raw)
    if t == "multiselect":
        vals = raw if isinstance(raw, list) else [raw]
        allowed = {v for v, _ in _opts(ctx, f)}
        if any(str(v) not in allowed for v in vals):
            _bad(f.name, "Choose from the options.")
        return [str(v) for v in vals]
    if t == "list":
        items = raw if isinstance(raw, list) else str(raw).splitlines()
        return [str(x).strip()[:300] for x in items if str(x).strip()][:100]
    if t == "json":
        if isinstance(raw, (dict, list)):
            return raw
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            _bad(f.name, "Invalid structured value.")
    if t == "user":
        from apps.access.models import OSAccount

        acct = OSAccount.objects.filter(organization=ctx.organization, user_id=raw).select_related("user").first() if _uuidish(raw) else None
        if acct is None:
            _bad(f.name, "Choose a person in this organization.")
        return acct.user
    if t == "fk":
        qs = f.options(ctx)
        obj = qs.filter(pk=raw).first() if _uuidish(raw) else None
        if obj is None:
            _bad(f.name, "Choose one of the options.")
        return obj
    return raw


def _uuidish(v) -> bool:
    import uuid

    try:
        uuid.UUID(str(v))
        return True
    except ValueError:
        return False


def attr(f: F) -> str:
    return f"{f.name[:-3]}" if f.type in ("fk", "user") and f.name.endswith("_id") else f.name


def _m2m(v):
    return hasattr(v, "all") and hasattr(v, "through")  # a many-to-many manager


def display(obj, f: F):
    v = getattr(obj, attr(f), None)
    if _m2m(v):
        return ", ".join(f.label_of(x) if f.label_of else str(x) for x in v.all())
    if f.type in ("fk", "user"):
        if v is None:
            return None
        return (f.label_of(v) if f.label_of else (getattr(v, "full_name", "") or getattr(v, "email", "") or str(v)))
    if f.type == "select" and hasattr(obj, f"get_{f.name}_display"):
        return getattr(obj, f"get_{f.name}_display")()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def raw_value(obj, f: F):
    v = getattr(obj, attr(f), None)
    if _m2m(v):
        return [str(pk) for pk in v.values_list("pk", flat=True)]
    if f.type in ("fk", "user"):
        return str(v.pk) if v is not None else None
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


# ---------------------------------------------------------------------------------------------------------------------
class Registry:
    def __init__(self, module: str, kinds: list[Kind], event_model=None):
        self.module = module
        self.kinds = {k.key: k for k in kinds}
        self.event_model = event_model
        for k in kinds:
            k.module = k.module or module

    def kind(self, key) -> Kind:
        k = self.kinds.get(key)
        if k is None:
            raise DomainError("Unknown register.", code="not_found", status_code=404)
        return k

    # --- queries ---
    def qs(self, ctx, k: Kind):
        ctx.require(k.view)
        qs = k.model.objects.filter(**{k.org_field: ctx.organization})
        if k.scope is not None:
            qs = qs.filter(ctx.scope(k.view).q(organization=None, **k.scope))
        if k.visible:
            qs = k.visible(ctx, qs)
        if k.related:
            qs = qs.select_related(*k.related)
        return qs.order_by(*k.ordering)

    def get(self, ctx, k: Kind, pk):
        obj = self.qs(ctx, k).filter(pk=pk).first() if _uuidish(pk) else None
        if obj is None:
            raise DomainError("Not found.", code="not_found", status_code=404)
        return obj

    def fields_for(self, ctx, k: Kind):
        return [f for f in k.fields if not f.sensitive or ctx.has(f.sensitive)]

    def next_for(self, ctx, k: Kind, obj) -> list[dict]:
        if not k.statuses:
            return []
        cur = getattr(obj, k.status_field)
        out = []
        for to in k.statuses.get(cur, []):
            perm = k.status_perm.get(to, k.manage)
            if ctx.has(perm):
                out.append({"to": to, "label": _status_label(k, to), "reason": to in k.reason_on})
        return out

    def row(self, ctx, k: Kind, obj) -> dict:
        st = getattr(obj, k.status_field, None) if k.statuses is not None or hasattr(obj, k.status_field) else None
        return {"id": str(obj.pk), "number": getattr(obj, k.number_field, None), "title": str(getattr(obj, k.title_field, "") or obj),
                "status": st, "status_label": _status_label(k, st) if st else None, "cells": [fn(obj) for _, _, fn in k.columns],
                "next": self.next_for(ctx, k, obj)}

    def meta(self, ctx, k: Kind) -> dict:
        ctx.require(k.view)
        fs = self.fields_for(ctx, k)
        filt = []
        for name in k.filters:
            f = next((x for x in k.fields if x.name == name), None)
            if name == k.status_field and k.statuses is not None:
                filt.append({"name": name, "label": "Status", "options": [{"value": s, "label": _status_label(k, s)} for s in _all_statuses(k)]})
            elif f is not None and f.type in ("select", "fk", "user"):
                filt.append({"name": name, "label": f.label, "options": [{"value": v, "label": lbl} for v, lbl in _opts(ctx, f)]})
        return {"key": k.key, "label": k.label, "description": k.desc, "can_create": ctx.has(k.create_perm or k.manage),
                "columns": [{"key": key, "label": lbl} for key, lbl, _ in k.columns], "filters": filt,
                "fields": [{"name": f.name, "label": f.label, "type": f.type, "required": f.required, "half": f.half, "hint": f.hint, "create": f.create,
                            "edit": f.edit, "options": [{"value": v, "label": lbl} for v, lbl in _opts(ctx, f)] if f.type in ("select", "multiselect", "fk", "user") else None}
                           for f in fs]}

    # --- writes ---
    def create(self, ctx, request, k: Kind, data: dict):
        ctx.require(k.create_perm or k.manage)
        kwargs = {} if "__" in k.org_field else {k.org_field: ctx.organization}  # child records take the org from their parent
        m2m = {}
        for f in self.fields_for(ctx, k):
            if not f.create:
                continue
            v = clean(ctx, f, data.get(f.name))
            if isinstance(k.model._meta.get_field(attr(f)), models.ManyToManyField):
                m2m[attr(f)] = v
            elif v is not None or f.type in ("checkbox", "multiselect", "list"):
                kwargs[attr(f)] = v
        if k.defaults:
            kwargs.update(k.defaults(ctx, request, data) or {})
        with transaction.atomic():
            if k.series and not kwargs.get(k.number_field):
                from apps.finance import ledger

                kwargs[k.number_field] = ledger.next_number(ctx.organization, k.series)
            obj = k.model.objects.create(**kwargs)
            for name, vals in m2m.items():
                getattr(obj, name).set(vals or [])
            if k.on_create:
                k.on_create(ctx, request, obj, data)
            self.log(obj, k, "created", None, getattr(obj, k.status_field, None), request.user, "")
        record(request, f"{k.module}.{k.key}.created", category="data", module=k.module, resource=obj, new={"number": getattr(obj, k.number_field, "")})
        return obj

    def edit(self, ctx, request, k: Kind, obj, data: dict):
        ctx.require(k.manage)
        if k.can_edit and not k.can_edit(ctx, obj):
            raise DomainError("This record can't be edited in its current state.", code="locked", status_code=409)
        changed = {}
        with transaction.atomic():
            for f in self.fields_for(ctx, k):
                if not f.edit or f.name not in data:
                    continue
                v = clean(ctx, f, data.get(f.name))
                fld = k.model._meta.get_field(attr(f))
                if isinstance(fld, models.ManyToManyField):
                    getattr(obj, attr(f)).set(v or [])
                    changed[f.name] = "updated"
                    continue
                if v is None and not getattr(fld, "null", False):
                    v = fld.get_default() if fld.has_default() or f.type in TEXT_TYPES else v
                old = raw_value(obj, f)
                setattr(obj, attr(f), v)
                new = raw_value(obj, f)
                if old != new:
                    changed[f.name] = {"from": old, "to": new}
            obj.save()
            if k.on_edit:
                k.on_edit(ctx, request, obj, data, changed)
            if changed:
                self.log(obj, k, "edited", None, None, request.user, ", ".join(changed)[:300])
        if changed:
            record(request, f"{k.module}.{k.key}.edited", category="data", module=k.module, resource=obj, new={n: str(c)[:120] for n, c in changed.items()})
        return obj

    def transition(self, ctx, request, k: Kind, obj, to: str, data: dict):
        if not k.statuses:
            raise DomainError("This record has no status flow.", code="no_flow", status_code=409)
        cur = getattr(obj, k.status_field)
        if to not in k.statuses.get(cur, []):
            raise DomainError(f"Can't move from {_status_label(k, cur)} to {_status_label(k, to)}.", code="invalid_transition", status_code=409)
        ctx.require(k.status_perm.get(to, k.manage))
        reason = str(data.get("reason") or "").strip()[:500]
        if to in k.reason_on and not reason:
            _bad("reason", "Give a reason.")
        with transaction.atomic():
            if k.guard:
                k.guard(ctx, request, obj, to, data)
            setattr(obj, k.status_field, to)
            obj.save()
            if k.after:
                k.after(ctx, request, obj, cur, to, data)
            self.log(obj, k, "status", cur, getattr(obj, k.status_field), request.user, reason)
        record(request, f"{k.module}.{k.key}.status", category="data", module=k.module, resource=obj, old={"status": cur},
               new={"status": getattr(obj, k.status_field), "reason": reason})
        return obj

    def log(self, obj, k: Kind, kind, from_, to, actor, reason):
        if k.event:
            k.event(obj, kind, from_, to, actor, reason)
        elif self.event_model is not None:
            self.event_model.objects.create(organization_id=getattr(obj, f"{k.org_field}_id"), record_type=k.key, record_id=str(obj.pk), kind=kind,
                                            from_status=from_ or "", to_status=to or "", reason=reason or "", actor=actor if getattr(actor, "pk", None) else None)

    def history(self, k: Kind, obj):
        if self.event_model is None:
            return []
        return [{"kind": e.kind, "from": e.from_status, "to": e.to_status, "reason": e.reason, "by": (e.actor.full_name or e.actor.email) if e.actor_id else "System",
                 "at": e.created_at} for e in self.event_model.objects.filter(
            record_type__in=[k.key, k.model.__name__.lower()], record_id=str(obj.pk)).select_related("actor").order_by("-created_at")[:100]]


def _all_statuses(k: Kind):
    seen = []
    for a, bs in (k.statuses or {}).items():
        for s in [a, *bs]:
            if s not in seen:
                seen.append(s)
    return seen


def _status_label(k: Kind, s):
    if s is None:
        return None
    try:
        ch = dict(k.model._meta.get_field(k.status_field).choices or [])
        return str(ch.get(s, s.replace("_", " ").capitalize()))
    except Exception:
        return s.replace("_", " ").capitalize()


# ---------------------------------------------------------------------------------------------------------------------
def make_views(registry: Registry, base_view):
    """Returns (ListView, MetaView, DetailView, TransitionView) bound to a registry."""
    from apps.finance.views import _csv, _page

    def apply_filters(request, k, qs):
        q = (request.query_params.get("q") or "").strip()
        if q:
            cond = Q()
            for s in k.search:
                cond |= Q(**{f"{s}__icontains": q})
            if hasattr(k.model, k.number_field):
                cond |= Q(**{f"{k.number_field}__iexact": q})
            qs = qs.filter(cond)
        for name in k.filters:
            v = request.query_params.get(name)
            if v:
                f = next((x for x in k.fields if x.name == name), None)
                key = attr(f) + "_id" if f is not None and f.type in ("fk", "user") and not name.endswith("_id") else name
                qs = qs.filter(**{key: v})
        return qs

    class ListView(base_view):
        def get(self, request, kind):
            ctx = self.authz
            k = registry.kind(kind)
            qs = apply_filters(request, k, registry.qs(ctx, k))
            if request.query_params.get("export") == "csv":
                ctx.require(k.view)
                rows = [{"number": getattr(o, k.number_field, ""), **{lbl: fn(o) for _, lbl, fn in k.columns}} for o in qs[:5000]]
                record(request, f"{k.module}.{k.key}.exported", category="export", module=k.module, new={"rows": len(rows)})
                return _csv(rows, k.key)
            return _page(self, qs, lambda o: registry.row(ctx, k, o))

        def post(self, request, kind):
            ctx = self.authz
            k = registry.kind(kind)
            obj = registry.create(ctx, request, k, request.data)
            return Response(registry.row(ctx, k, obj), status=http.HTTP_201_CREATED)

    class MetaView(base_view):
        def get(self, request, kind):
            return Response(registry.meta(self.authz, registry.kind(kind)))

    class DetailView(base_view):
        def get(self, request, kind, pk):
            ctx = self.authz
            k = registry.kind(kind)
            obj = registry.get(ctx, k, pk)
            fs = registry.fields_for(ctx, k)
            out = registry.row(ctx, k, obj)
            out.update({"values": {f.name: raw_value(obj, f) for f in fs}, "display": [{"label": f.label, "value": display(obj, f), "type": f.type} for f in fs],
                        "can_edit": ctx.has(k.manage) and (k.can_edit is None or k.can_edit(ctx, obj)), "history": registry.history(k, obj)})
            if k.detail:
                out["extra"] = k.detail(ctx, obj)
            return Response(out)

        def patch(self, request, kind, pk):
            ctx = self.authz
            k = registry.kind(kind)
            obj = registry.edit(ctx, request, k, registry.get(ctx, k, pk), request.data)
            return Response(registry.row(ctx, k, obj))

    class TransitionView(base_view):
        def post(self, request, kind, pk, to):
            ctx = self.authz
            k = registry.kind(kind)
            obj = registry.transition(ctx, request, k, registry.get(ctx, k, pk), to, request.data)
            return Response(registry.row(ctx, k, obj))

    return ListView, MetaView, DetailView, TransitionView


def urls(registry: Registry, base_view):
    from django.urls import path

    L, M, D, T = make_views(registry, base_view)
    return [path("r/<slug:kind>", L.as_view()), path("r/<slug:kind>/meta", M.as_view()), path("r/<slug:kind>/<str:pk>", D.as_view()),
            path("r/<slug:kind>/<str:pk>/to/<slug:to>", T.as_view())]
