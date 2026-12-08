import json
import hashlib
import hmac

import pytest

from apiwings import ApiWings, ApiWingsError
from apiwings.client import verify_webhook

PROFILE = "11111111-1111-4111-8111-111111111111"


def make(routes):
    calls = []

    def transport(method, url, headers, body):
        calls.append({"method": method, "url": url, "headers": headers, "body": json.loads(body) if body and headers.get("content-type") == "application/json" else body})
        status, data, hdrs = routes(method, url)
        return status, hdrs or {}, (json.dumps(data).encode() if data is not None else b"")

    return ApiWings("aw_test_k", base_url="https://api.test/", transport=transport), calls


def test_requires_a_key(monkeypatch):
    monkeypatch.delenv("APIWINGS_API_KEY", raising=False)
    with pytest.raises(ValueError):
        ApiWings()


def test_create_post_sends_idempotency_key_and_bearer():
    aw, calls = make(lambda m, u: (202, {"id": "p1"}, None))
    assert aw.create_post(PROFILE, "hi", [{"platform": "bluesky"}], media_urls=["https://e.com/a.png"])["id"] == "p1"
    c = calls[0]
    assert c["method"] == "POST" and c["url"] == "https://api.test/v1/posts"
    assert c["headers"]["authorization"] == "Bearer aw_test_k"
    assert len(c["body"]["idempotency_key"]) == 36 and c["body"]["media"] == []
    assert c["body"]["media_urls"] == ["https://e.com/a.png"]
    aw.create_post(PROFILE, "hi", [{"platform": "x"}], idempotency_key="k1", scheduled_at="2030-01-01T10:00:00Z")
    assert calls[1]["body"]["idempotency_key"] == "k1" and calls[1]["body"]["scheduled_at"] == "2030-01-01T10:00:00Z"


def test_errors_carry_code_platform_message_and_request_id():
    aw, _ = make(lambda m, u: (422, {"code": "validation_failed", "error": "too long", "platform_message": "limit"}, {"X-Request-Id": "r1"}))
    with pytest.raises(ApiWingsError) as e:
        aw.get_post("p1")
    assert (e.value.status, e.value.code, e.value.platform_message, e.value.request_id) == (422, "validation_failed", "limit", "r1")
    assert str(e.value) == "validation_failed: too long"


def test_paths_are_escaped_and_204_returns_none():
    aw, calls = make(lambda m, u: (204, None, None))
    assert aw.disconnect_account("a/b") is None
    assert calls[0]["url"] == "https://api.test/v1/accounts/a%2Fb"


def test_query_skips_none_and_connect_branding_webhooks():
    aw, calls = make(lambda m, u: (200, {"data": []}, None))
    aw.list_posts(limit=5, before=None)
    assert calls[0]["url"] == "https://api.test/v1/posts?limit=5"
    aw.connect(PROFILE, "bluesky", bluesky={"identifier": "a", "app_password": "b"})
    assert calls[1]["url"].endswith(f"/v1/profiles/{PROFILE}/connect/bluesky") and calls[1]["body"]["bluesky"]["identifier"] == "a"
    aw.set_branding(name="Acme", color=None)
    assert calls[2]["body"] == {"name": "Acme", "color": None}
    aw.create_webhook("https://e.com/h", ["post.published", "account.expiring"])
    assert calls[3]["body"]["events"] == ["post.published", "account.expiring"]


def test_get_usage_month_and_profile_are_optional():
    aw, calls = make(lambda m, u: (200, {"month": "2026-10", "posts": {"total": 3}}, None))
    assert aw.get_usage("2026-10")["posts"]["total"] == 3
    aw.get_usage()
    aw.get_usage(profile_id=PROFILE)
    assert [c["url"] for c in calls] == [
        "https://api.test/v1/usage?month=2026-10",
        "https://api.test/v1/usage",
        f"https://api.test/v1/usage?profile_id={PROFILE}",
    ]
    assert calls[0]["method"] == "GET"


def test_upload_media_puts_bytes_without_the_api_key(tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b"\x01\x02\x03")

    def routes(m, u):
        return (201, {"id": "m1", "upload_url": "https://s3.test/put"}, None) if u.endswith("/v1/media") else (200, None, None)

    aw, calls = make(routes)
    assert aw.upload_media(str(f)) == "m1"
    assert calls[0]["body"] == {"mime": "image/png", "bytes": 3}
    assert calls[1]["method"] == "PUT" and calls[1]["body"] == b"\x01\x02\x03"
    assert "authorization" not in calls[1]["headers"]
    with pytest.raises(ValueError):
        aw.upload_media(str(tmp_path / "x.txt"))


def test_verify_webhook():
    body = b'{"event":"post.published"}'
    t = 1_700_000_000_000
    sig = hmac.new(b"s3cret", f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    header = f"t={t},v1={sig}"
    assert verify_webhook("s3cret", header, body, now_ms=t + 1000)
    assert not verify_webhook("other", header, body, now_ms=t + 1000)
    assert not verify_webhook("s3cret", header, body + b" ", now_ms=t + 1000)
    assert not verify_webhook("s3cret", header, body, now_ms=t + 10 * 60_000)
    assert not verify_webhook("s3cret", "garbage", body)


def test_validate_post_sends_no_idempotency_key():
    aw, calls = make(lambda m, u: (200, {"valid": True, "platforms": []}, None))
    assert aw.validate_post(PROFILE, "hi", [{"platform": "bluesky"}])["valid"] is True
    c = calls[0]
    assert c["method"] == "POST" and c["url"] == "https://api.test/v1/posts/validate"
    assert c["body"] == {"profile_id": PROFILE, "content": "hi", "platforms": [{"platform": "bluesky"}]}


def test_webhook_deliveries_test_and_redeliver():
    aw, calls = make(lambda m, u: (202 if m == "POST" else 200, {"data": [], "next_before": None} if m == "GET" else {"id": "d1"}, None))
    aw.list_webhook_deliveries("w/1", limit=10)
    aw.list_webhook_deliveries("w1")
    aw.test_webhook("w1")
    aw.redeliver_webhook("w1", "d 1")
    assert calls[0]["url"] == "https://api.test/v1/webhooks/w%2F1/deliveries?limit=10"
    assert calls[1]["url"] == "https://api.test/v1/webhooks/w1/deliveries"
    assert (calls[2]["method"], calls[2]["url"]) == ("POST", "https://api.test/v1/webhooks/w1/test")
    assert calls[3]["url"] == "https://api.test/v1/webhooks/w1/deliveries/d%201/redeliver"


def test_reconnect_uses_the_call_from_the_webhook():
    aw, calls = make(lambda m, u: (200, {"connect_url": "https://api.test/connect/s1", "account_id": None, "expires_at": "x"}, None))
    data = {"account_id": "a1", "reconnect": {"method": "POST", "path": f"/v1/profiles/{PROFILE}/connect/linkedin"}}
    assert aw.reconnect(data, redirect_url="https://app.example.com/back")["connect_url"].endswith("/s1")
    assert calls[0]["url"] == f"https://api.test/v1/profiles/{PROFILE}/connect/linkedin"
    assert calls[0]["body"] == {"redirect_url": "https://app.example.com/back"}
    with pytest.raises(ValueError):
        aw.reconnect({"account_id": "a1", "reason": "api_request"})
    with pytest.raises(ValueError):
        aw.reconnect({"reconnect": {"method": "DELETE", "path": "/v1/profiles/x"}})
