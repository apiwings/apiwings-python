"""Thin client over the APIWings OpenAPI (https://api.apiwings.com/v1/openapi.json), no dependencies.

Responses are plain dicts exactly as the API returns them (snake_case), so the OpenAPI is the documentation.
"""
from __future__ import annotations

import json
import mimetypes
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable, Dict, List, Optional

DEFAULT_BASE_URL = "https://api.apiwings.com"
MIME_BY_EXT = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp",
    "gif": "image/gif", "mp4": "video/mp4", "mov": "video/quicktime",
}


class ApiWingsError(Exception):
    """Every non-2xx response: `{code, error, platform_message?, request_id, doc_url}`."""

    def __init__(self, status: int, code: str, message: str, platform_message: Optional[str] = None,
                 request_id: Optional[str] = None, doc_url: Optional[str] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.platform_message = platform_message
        self.request_id = request_id
        self.doc_url = doc_url

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


# transport(method, url, headers, body_bytes) -> (status, response_headers, body_bytes); replaceable in tests
Transport = Callable[[str, str, Dict[str, str], Optional[bytes]], "tuple[int, Dict[str, str], bytes]"]


def _urllib_transport(method: str, url: str, headers: Dict[str, str], body: Optional[bytes]):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return res.status, dict(res.headers.items()), res.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read()


class ApiWings:
    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None, transport: Optional[Transport] = None):
        key = api_key or os.environ.get("APIWINGS_API_KEY")
        if not key:
            raise ValueError("api_key is required (or set APIWINGS_API_KEY)")
        self._key = key
        self._base = (base_url or os.environ.get("APIWINGS_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self._transport: Transport = transport or _urllib_transport

    def _request(self, method: str, path: str, *, query: Optional[Dict[str, Any]] = None, body: Any = None) -> Any:
        url = self._base + path
        q = {k: v for k, v in (query or {}).items() if v is not None}
        if q:
            url += "?" + urllib.parse.urlencode(q)
        headers = {"authorization": f"Bearer {self._key}", "accept": "application/json"}
        data = None
        if body is not None:
            headers["content-type"] = "application/json"
            data = json.dumps(body).encode()
        status, res_headers, raw = self._transport(method, url, headers, data)
        parsed = json.loads(raw) if raw else None
        if not 200 <= status < 300:
            err = parsed if isinstance(parsed, dict) else {}
            lower = {k.lower(): v for k, v in res_headers.items()}
            raise ApiWingsError(status, err.get("code", "unknown"), err.get("error", f"HTTP {status}"),
                                err.get("platform_message"), err.get("request_id") or lower.get("x-request-id"), err.get("doc_url"))
        return parsed

    @staticmethod
    def _seg(value: str) -> str:
        return urllib.parse.quote(str(value), safe="")

    # Profiles
    def create_profile(self, **body: Any) -> Any:
        return self._request("POST", "/v1/profiles", body=body)

    def list_profiles(self, **query: Any) -> Any:
        return self._request("GET", "/v1/profiles", query=query)

    def get_profile(self, profile_id: str) -> Any:
        return self._request("GET", f"/v1/profiles/{self._seg(profile_id)}")

    def delete_profile(self, profile_id: str) -> None:
        self._request("DELETE", f"/v1/profiles/{self._seg(profile_id)}")

    def connect(self, profile_id: str, platform: str, **body: Any) -> Any:
        """Hosted OAuth link for the end user (returns `connect_url`); Bluesky: `bluesky={"identifier":…, "app_password":…}`."""
        return self._request("POST", f"/v1/profiles/{self._seg(profile_id)}/connect/{self._seg(platform)}", body=body)

    def list_accounts(self, profile_id: str) -> Any:
        return self._request("GET", f"/v1/profiles/{self._seg(profile_id)}/accounts")

    # Accounts
    def disconnect_account(self, account_id: str) -> None:
        self._request("DELETE", f"/v1/accounts/{self._seg(account_id)}")

    def publish_options(self, account_id: str) -> Any:
        return self._request("GET", f"/v1/accounts/{self._seg(account_id)}/publish-options")

    def account_limits(self, account_id: str) -> Any:
        return self._request("GET", f"/v1/accounts/{self._seg(account_id)}/limits")

    # Posts
    def create_post(self, profile_id: str, content: str, platforms: List[Dict[str, Any]], *,
                    media: Optional[List[str]] = None, media_urls: Optional[List[str]] = None,
                    scheduled_at: Optional[str] = None, idempotency_key: Optional[str] = None) -> Any:
        """`idempotency_key` is mandatory in the API; one is generated when omitted (pass your own to retry safely)."""
        body: Dict[str, Any] = {
            "profile_id": profile_id, "content": content, "platforms": platforms,
            "media": media or [], "idempotency_key": idempotency_key or str(uuid.uuid4()),
        }
        if media_urls:
            body["media_urls"] = media_urls
        if scheduled_at:
            body["scheduled_at"] = scheduled_at
        return self._request("POST", "/v1/posts", body=body)

    def validate_post(self, profile_id: str, content: str, platforms: List[Dict[str, Any]], *,
                      media: Optional[List[str]] = None, media_urls: Optional[List[str]] = None,
                      scheduled_at: Optional[str] = None) -> Any:
        """Runs every check of create_post (accounts, media, each network's rules, plan, spend cap) and
        publishes nothing. Returns `{"valid": bool, ...}` with every network that would refuse it."""
        body: Dict[str, Any] = {"profile_id": profile_id, "content": content, "platforms": platforms}
        if media:
            body["media"] = media
        if media_urls:
            body["media_urls"] = media_urls
        if scheduled_at:
            body["scheduled_at"] = scheduled_at
        return self._request("POST", "/v1/posts/validate", body=body)

    def list_posts(self, **query: Any) -> Any:
        return self._request("GET", "/v1/posts", query=query)

    def get_post(self, post_id: str) -> Any:
        return self._request("GET", f"/v1/posts/{self._seg(post_id)}")

    def cancel_post(self, post_id: str) -> Any:
        return self._request("DELETE", f"/v1/posts/{self._seg(post_id)}")

    # Media
    def create_media(self, mime: str, bytes: int) -> Any:  # noqa: A002 (API field name)
        return self._request("POST", "/v1/media", body={"mime": mime, "bytes": bytes})

    def get_media(self, media_id: str) -> Any:
        return self._request("GET", f"/v1/media/{self._seg(media_id)}")

    def upload_media(self, file_path: str) -> str:
        """Uploads a local image or video and returns the media id for `create_post(media=[…])`."""
        ext = file_path.rsplit(".", 1)[-1].lower() if "." in file_path else ""
        mime = MIME_BY_EXT.get(ext) or mimetypes.guess_type(file_path)[0]
        if mime not in MIME_BY_EXT.values():
            raise ValueError(f"Unsupported file type for {os.path.basename(file_path)}; use {', '.join(MIME_BY_EXT)}")
        with open(file_path, "rb") as f:
            data = f.read()
        up = self.create_media(mime, len(data))
        # The presigned URL carries its own credentials: no Authorization header
        status, _, _ = self._transport("PUT", up["upload_url"], {"content-type": mime}, data)
        if not 200 <= status < 300:
            raise ApiWingsError(status, "media_invalid", f"Upload of {os.path.basename(file_path)} failed ({status})")
        return up["id"]

    # Webhooks
    def create_webhook(self, url: str, events: List[str]) -> Any:
        return self._request("POST", "/v1/webhooks", body={"url": url, "events": events})

    def list_webhooks(self) -> Any:
        return self._request("GET", "/v1/webhooks")

    def delete_webhook(self, webhook_id: str) -> None:
        self._request("DELETE", f"/v1/webhooks/{self._seg(webhook_id)}")

    def list_webhook_deliveries(self, webhook_id: str, limit: Optional[int] = None, before: Optional[str] = None) -> Any:
        """Deliveries of the last 30 days, newest first, with the body sent and the last response code.
        Pass `next_before` of a page as `before` for the next one."""
        return self._request("GET", f"/v1/webhooks/{self._seg(webhook_id)}/deliveries", query={"limit": limit, "before": before})

    def test_webhook(self, webhook_id: str) -> Any:
        """Sends a `webhook.test` event to this webhook, whatever events it subscribes to."""
        return self._request("POST", f"/v1/webhooks/{self._seg(webhook_id)}/test")

    def redeliver_webhook(self, webhook_id: str, delivery_id: str) -> Any:
        """Sends a delivery again now, with the same id and body (dedupe on the `id`)."""
        return self._request("POST", f"/v1/webhooks/{self._seg(webhook_id)}/deliveries/{self._seg(delivery_id)}/redeliver")

    def reconnect(self, event_data: Dict[str, Any], redirect_url: Optional[str] = None) -> Any:
        """Fresh connect link for an account named in an `account.expiring` / `account.disconnected` webhook
        (its `data`). The link is valid for 15 minutes and works once: call this when the user clicks
        "Reconnect", not when the webhook arrives. Reconnecting keeps the same account_id."""
        call = event_data.get("reconnect")
        if not call:
            raise ValueError("This event has no reconnect call (the account was disconnected on purpose)")
        path = str(call.get("path", ""))
        if not (path.startswith("/v1/profiles/") and "/connect/" in path):
            raise ValueError("Unexpected reconnect path")
        return self._request(call.get("method", "POST"), call["path"], body={"redirect_url": redirect_url} if redirect_url else None)

    # White label of the hosted connect pages
    def get_branding(self) -> Any:
        return self._request("GET", "/v1/branding")

    def set_branding(self, **fields: Any) -> Any:
        """`name`, `logo_url`, `color`; omitted fields are kept, `None` clears one."""
        return self._request("POST", "/v1/branding", body=fields)

    # Usage
    def get_usage(self, month: Optional[str] = None, profile_id: Optional[str] = None) -> Any:
        """Usage in a calendar month (UTC, `"YYYY-MM"`, default the current one): publications per network, video posts,
        paid-network cost and connected accounts. `profile_id` narrows it to one profile."""
        return self._request("GET", "/v1/usage", query={"month": month, "profile_id": profile_id})


def verify_webhook(secret: str, header: str, body: bytes, tolerance_s: int = 300, now_ms: Optional[int] = None) -> bool:
    """Checks `X-APIWings-Signature: t=<ms>,v1=HMAC_SHA256(secret, f"{t}.{body}")` on a delivery."""
    import hashlib
    import hmac
    import time

    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        t = int(parts["t"])
        sig = parts["v1"]
    except (KeyError, ValueError):
        return False
    expected = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    current = now_ms if now_ms is not None else int(time.time() * 1000)
    return hmac.compare_digest(expected, sig) and abs(current - t) <= tolerance_s * 1000
