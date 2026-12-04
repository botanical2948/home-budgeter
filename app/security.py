"""Stop other websites from changing your data.

The app has no login and listens on localhost only, but your own browser can still reach it: any
page you visit could submit a hidden form to http://localhost:8000. Two checks block that:

- Host check (TrustedHostMiddleware): only answer requests addressed to localhost. This defeats
  DNS rebinding, where a malicious domain is pointed at 127.0.0.1.
- Origin check (below): a request that changes something (POST etc.) must come from one of the
  app's own pages. Browsers always say where a form was sent from; tools like curl send nothing
  and are allowed.
"""

from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class SameOriginMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            if not same_origin(headers):
                response = PlainTextResponse(
                    "Blocked: this request came from another website.", status_code=403
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def same_origin(headers: dict[str, str]) -> bool:
    """True unless the headers show the request was sent from a different site."""
    if headers.get("sec-fetch-site") == "cross-site":
        return False
    source = headers.get("origin") or headers.get("referer")
    if not source:
        return True  # not sent by a browser page (curl, scripts, tests)
    if source == "null":  # sandboxed frames, file:// pages, some redirects
        return False
    return urlsplit(source).netloc.lower() == headers.get("host", "").lower()
