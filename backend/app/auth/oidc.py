"""Minimal OpenID Connect (authorization code flow) client for each company's identity
provider (Microsoft Entra ID, Okta, Google Workspace, ...).

The three network calls (discovery, token exchange, JWKS) are separate functions so tests
can replace them without a real identity provider.
"""

from typing import Any
from urllib.parse import urlencode

import httpx
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

_TIMEOUT = 10.0
_ALGORITHMS = ["RS256", "ES256", "PS256"]


class OidcError(Exception):
    pass


def fetch_discovery(issuer: str) -> dict[str, Any]:
    url = issuer.rstrip("/") + "/.well-known/openid-configuration"
    resp = httpx.get(url, timeout=_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def fetch_jwks(jwks_uri: str) -> dict[str, Any]:
    resp = httpx.get(jwks_uri, timeout=_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def exchange_code(
    token_endpoint: str, *, code: str, redirect_uri: str, client_id: str, client_secret: str
) -> dict[str, Any]:
    resp = httpx.post(
        token_endpoint,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "client_secret": client_secret,
        },
        timeout=_TIMEOUT,
    )
    if resp.status_code != 200:
        raise OidcError(f"Token exchange failed ({resp.status_code})")
    return resp.json()


def authorization_url(
    discovery: dict[str, Any], *, client_id: str, redirect_uri: str, state: str, nonce: str
) -> str:
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
    }
    return f"{discovery['authorization_endpoint']}?{urlencode(params)}"


def validate_id_token(
    id_token: str, *, jwks: dict[str, Any], issuer: str, client_id: str, nonce: str
) -> dict[str, Any]:
    """Verify signature, issuer, audience, expiry and nonce. Returns the claims."""
    try:
        token = jwt.decode(id_token, KeySet.import_key_set(jwks), algorithms=_ALGORITHMS)
        jwt.JWTClaimsRegistry(
            leeway=60,
            iss={"essential": True, "value": issuer},
            aud={"essential": True, "value": client_id},
            exp={"essential": True},
            nonce={"essential": True, "value": nonce},
        ).validate(token.claims)
    except (JoseError, ValueError) as exc:
        raise OidcError(f"Invalid ID token: {exc}") from exc
    return dict(token.claims)
