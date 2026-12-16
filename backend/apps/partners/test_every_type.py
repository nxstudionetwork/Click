"""Every partner type and category a partner can pick opens a working Home and Work queue in a mode the Partner app
knows, and the catalogue has no duplicate entries."""

from collections import Counter

import pytest

from apps.partners.catalog import TYPES
from apps.partners.models import PartnerCategory, PartnerType
from apps.partners.test_home import make_partner

pytestmark = pytest.mark.django_db

# Must match `PartnerMode` in packages/api/src/types.ts.
APP_MODES = {"driver", "restaurant", "store", "pharmacy", "parcel", "services", "events", "cinema", "hotel", "experiences",
             "travel", "upcoming"}
ACTIVE = [c["slug"] for t in TYPES if not t.get("retired") for c in t["categories"] if not c.get("retired")]


@pytest.fixture(autouse=True)
def partner_catalog(db):
    from apps.partners.catalog import apply_catalog

    apply_catalog(PartnerType, PartnerCategory)


def test_catalogue_has_no_duplicates():
    slugs = [c["slug"] for t in TYPES for c in t["categories"]]
    assert [s for s, n in Counter(slugs).items() if n > 1] == []
    for t in TYPES:
        names = [c["name"].lower() for c in t["categories"] if not c.get("retired")]
        assert [n for n, k in Counter(names).items() if k > 1] == [], t["slug"]
    assert len({t["slug"] for t in TYPES}) == len(TYPES)
    assert len(ACTIVE) >= 50


@pytest.mark.parametrize("slug", ACTIVE)
def test_every_category_opens_home_and_work(slug):
    _, client = make_partner(slug, f"{slug}@every.test")
    home = client.get("/api/v1/partner/home")
    assert home.status_code == 200, home.content
    body = home.json()
    assert body["availability"]["onLabel"] and body["availability"]["offLabel"]
    assert all(q["to"].startswith("/") for q in body["quickActions"])
    work = client.get("/api/v1/partner/work")
    assert work.status_code == 200, work.content
    me = client.get("/api/v1/partner/me")
    assert me.status_code == 200, me.content
    mode = me.json()["partner"]["mode"]
    assert mode in APP_MODES, mode
    assert body["workspace"]["kind"]
