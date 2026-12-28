import asyncio

import pytest

from app.core.config import get_settings
from app.core.proxy import TrustedProxyMiddleware, client_ip_from, parse_networks

ALB = parse_networks("10.0.0.0/16")


def test_direct_client_cannot_forge_its_ip():
    # Not from our load balancer: the header is attacker-controlled and ignored.
    assert client_ip_from("203.0.113.9", "1.2.3.4", ALB) == "203.0.113.9"


def test_client_ip_taken_from_load_balancer_header():
    assert client_ip_from("10.0.1.20", "198.51.100.7", ALB) == "198.51.100.7"


def test_forged_leftmost_entry_is_ignored():
    # The client sent "X-Forwarded-For: 1.2.3.4"; the balancer appended the real address.
    assert client_ip_from("10.0.1.20", "1.2.3.4, 198.51.100.7", ALB) == "198.51.100.7"


def test_multiple_trusted_hops_are_skipped():
    assert client_ip_from("10.0.1.20", "198.51.100.7, 10.0.2.2", ALB) == "198.51.100.7"


def test_behind_cloudfront_and_the_load_balancer_the_visitor_is_found():
    # Production (infra/prod/ecs.tf): CloudFront appends the visitor's address, then the
    # balancer appends CloudFront's. Both are trusted, so the visitor's is the answer, and a
    # forged entry the visitor sent sits further left, unread.
    proxies = parse_networks("10.0.0.0/20,10.0.16.0/20,130.176.0.0/18")
    header = "1.2.3.4, 198.51.100.7, 130.176.12.34"
    assert client_ip_from("10.0.3.9", header, proxies) == "198.51.100.7"
    # Without CloudFront's ranges, every visitor would look like an edge server.
    assert client_ip_from("10.0.3.9", header, ALB) == "130.176.12.34"


def test_no_trusted_proxies_means_header_never_used():
    assert client_ip_from("10.0.1.20", "198.51.100.7", []) == "10.0.1.20"


def test_garbage_header_falls_back_to_peer():
    assert client_ip_from("10.0.1.20", "not-an-ip", ALB) == "not-an-ip"
    assert client_ip_from("10.0.1.20", "", ALB) == "10.0.1.20"


@pytest.fixture
def trusted_alb(monkeypatch):
    monkeypatch.setenv("TESSERA_TRUSTED_PROXIES", "10.0.0.0/16")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("TESSERA_TRUSTED_PROXIES")
    get_settings.cache_clear()


def _client_seen_by_app(peer: str, forwarded_for: str | None) -> str:
    seen: dict = {}

    async def app(scope, receive, send):
        seen["client"] = scope["client"][0]

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        pass

    headers = [(b"x-forwarded-for", forwarded_for.encode())] if forwarded_for else []
    scope = {"type": "http", "client": (peer, 1234), "headers": headers}
    asyncio.run(TrustedProxyMiddleware(app)(scope, receive, send))
    return seen["client"]


def test_middleware_rewrites_client_behind_trusted_proxy(trusted_alb):
    assert _client_seen_by_app("10.0.1.20", "198.51.100.7") == "198.51.100.7"
    assert _client_seen_by_app("203.0.113.9", "198.51.100.7") == "203.0.113.9"


def test_middleware_is_inert_when_unconfigured():
    assert _client_seen_by_app("10.0.1.20", "198.51.100.7") == "10.0.1.20"
