"""Use the real client IP behind a load balancer, without letting clients forge it.

Behind AWS's load balancer every request arrives from the balancer's own address, so the
per-IP rate limits on login and sign-up codes would treat all visitors as one. The balancer
adds the real address to X-Forwarded-For. That header is also trivially forged by clients,
so it is only believed when the request comes from a configured proxy, and only the entry
the proxy itself added (the rightmost untrusted address) is used.
"""

import ipaddress
from collections.abc import Iterable

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import get_settings

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def parse_networks(spec: str) -> list[Network]:
    """'10.0.0.0/16, 127.0.0.1' -> networks. Empty = trust no proxy."""
    return [
        ipaddress.ip_network(part.strip(), strict=False) for part in spec.split(",") if part.strip()
    ]


def _is_trusted(address: str, networks: Iterable[Network]) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in network for network in networks)


def client_ip_from(peer: str, forwarded_for: str | None, networks: list[Network]) -> str:
    """The client's address, given the connecting peer and its X-Forwarded-For header."""
    if not forwarded_for or not _is_trusted(peer, networks):
        return peer  # a direct client: its header proves nothing
    # Walk from the right: each trusted hop appended the address it received from.
    for address in reversed([a.strip() for a in forwarded_for.split(",") if a.strip()]):
        if not _is_trusted(address, networks):
            return address
    return peer  # every hop is one of our proxies


class TrustedProxyMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("client"):
            networks = parse_networks(get_settings().trusted_proxies)
            if networks:
                headers = dict(scope["headers"])
                forwarded = headers.get(b"x-forwarded-for")
                peer, port = scope["client"]
                real = client_ip_from(
                    peer, forwarded.decode("latin-1") if forwarded else None, networks
                )
                if real != peer:
                    scope = {**scope, "client": (real, port)}
        await self.app(scope, receive, send)
