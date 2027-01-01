"""Free pilot requests from the public site: saved in Canada, emailed to sales, and hard to
abuse (work emails only, rate limited, a hidden field for bots, nothing sent to the form's
address)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.db import PublicSession
from app.main import app
from app.public.models import PilotRequest

PUBLIC = {"host": "tessera.localhost"}
SALES = "sales@tesserari.example"


def _form(**overrides):
    body = {"name": "Ada Lovelace", "email": "ada@analytical.example", "company": "Analytical Ltd",
            "company_size": "50-199", "message": "Our ops team drowns in email."}
    return {**body, **overrides}


@pytest.fixture
def client(monkeypatch):
    # The test client always has the same address, so start each test with no requests.
    with PublicSession.begin() as s:
        s.execute(delete(PilotRequest))
    monkeypatch.setattr(get_settings(), "sales_email", SALES)
    return TestClient(app)


def _saved() -> list[PilotRequest]:
    with PublicSession() as s:
        return list(s.scalars(select(PilotRequest)))


def test_request_is_saved_and_emailed_to_sales_only(client, outbox):
    resp = client.post("/api/pilot-requests", json=_form(email="Ada@Analytical.example"),
                       headers=PUBLIC)

    assert resp.status_code == 202 and resp.json() == {"status": "received"}
    [saved] = _saved()
    assert (saved.email, saved.company, saved.company_size) == (
        "ada@analytical.example", "Analytical Ltd", "50-199")
    assert [m.to for m in outbox] == [SALES]  # never the address typed in the form
    assert "Analytical Ltd" in outbox[0].subject
    assert "ada@analytical.example" in outbox[0].body and "drowns in email" in outbox[0].body


def test_without_a_sales_address_the_request_is_still_saved(client, outbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "sales_email", "")

    assert client.post("/api/pilot-requests", json=_form(), headers=PUBLIC).status_code == 202
    assert len(_saved()) == 1 and outbox == []


def test_free_email_addresses_are_refused(client, outbox):
    resp = client.post("/api/pilot-requests", json=_form(email="ada@gmail.com"), headers=PUBLIC)

    assert resp.status_code == 400 and "work email" in resp.json()["detail"]
    assert _saved() == [] and outbox == []


def test_bots_that_fill_the_hidden_field_are_quietly_ignored(client, outbox):
    resp = client.post("/api/pilot-requests", json=_form(website="http://spam.example"),
                       headers=PUBLIC)

    assert resp.status_code == 202  # looks successful to the bot
    assert _saved() == [] and outbox == []


def test_repeat_requests_from_one_email_are_limited(client, outbox):
    for _ in range(3):
        assert client.post("/api/pilot-requests", json=_form(), headers=PUBLIC).status_code == 202

    resp = client.post("/api/pilot-requests", json=_form(), headers=PUBLIC)

    assert resp.status_code == 429 and len(_saved()) == 3 and len(outbox) == 3


def test_requests_from_one_address_are_limited(client):
    for i in range(5):
        form = _form(email=f"person{i}@analytical.example")
        assert client.post("/api/pilot-requests", json=form, headers=PUBLIC).status_code == 202

    form = _form(email="person5@analytical.example")
    assert client.post("/api/pilot-requests", json=form, headers=PUBLIC).status_code == 429


@pytest.mark.parametrize("field,value", [("company_size", "lots"), ("name", ""),
                                         ("message", "x" * 1001), ("email", "not-an-email")])
def test_invalid_forms_are_refused(client, field, value):
    resp = client.post("/api/pilot-requests", json=_form(**{field: value}), headers=PUBLIC)

    assert resp.status_code == 422 and _saved() == []


def test_company_sites_do_not_take_pilot_requests(client):
    company_site = {"host": "acme.tessera.localhost"}
    resp = client.post("/api/pilot-requests", json=_form(), headers=company_site)

    assert resp.status_code == 404 and _saved() == []
