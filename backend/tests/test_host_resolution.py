import pytest

from app.tenant.context import resolve_slug_from_host

BASE = "tessera.localhost"


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("acme.tessera.localhost", "acme"),
        ("acme.tessera.localhost:8000", "acme"),
        ("ACME.Tessera.Localhost", "acme"),  # hosts are case-insensitive
        ("tessera.localhost", None),  # the public site, not a company
        ("tessera.localhost:8000", None),
        ("", None),
        ("evil.example.com", None),  # not our domain at all
        ("acme.tessera.localhost.evil.com", None),  # suffix trick
        ("eviltessera.localhost", None),  # must be a real subdomain, not a lookalike
        ("a.b.tessera.localhost", None),  # only one level of subdomain
    ],
)
def test_resolve_slug_from_host(host: str, expected: str | None) -> None:
    assert resolve_slug_from_host(host, BASE) == expected
