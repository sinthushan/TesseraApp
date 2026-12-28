"""Refuse oversized request bodies before reading them.

Without this, an upload far over the 25 MB file limit would be received in full (and
spooled to disk) before the app noticed. A request whose Content-Length is too large gets
413 at once; one that streams more than it declared (or declares nothing) is cut off as
soon as it crosses the limit. CloudFront's WAF applies the same Content-Length rule at the
edge (infra/prod/cdn.tf); this is the backstop that also covers local and direct traffic.
"""

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

MB = 1024 * 1024
UPLOAD_PATHS = ("/api/attachments",)
UPLOAD_LIMIT = 26 * MB  # the 25 MB file limit, plus room for the multipart wrapping
DEFAULT_LIMIT = 2 * MB  # JSON bodies: a 100-ticket API batch is well under this


class _TooLarge(Exception):
    pass


def limit_for(path: str) -> int:
    return UPLOAD_LIMIT if path in UPLOAD_PATHS else DEFAULT_LIMIT


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = limit_for(scope["path"])
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await _refuse(send, limit)
            return

        received = 0
        too_large = False
        started = False

        async def counted_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    too_large = True
                    raise _TooLarge
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal started
            # If the app turned our exception into its own error response, send ours.
            if too_large:
                return
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except _TooLarge:
            pass
        if too_large and not started:
            await _refuse(send, limit)


async def _refuse(send: Send, limit: int) -> None:
    body = json.dumps({"detail": f"This request is larger than {limit // MB} MB."}).encode()
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode()),
                            (b"connection", b"close")]})
    await send({"type": "http.response.body", "body": body})
