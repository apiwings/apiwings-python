# apiwings (Python)

Python client for the [APIWings](https://apiwings.com) API: publish to Instagram, Facebook, Threads, LinkedIn, TikTok, YouTube, Bluesky, X and Pinterest with one request. Standard library only (no dependencies), Python 3.10 or later. Responses are the API's JSON as plain dicts, so the [API reference](https://apiwings.com/docs/api) is the documentation.

```bash
pip install apiwings
```

```python
from apiwings import ApiWings, ApiWingsError

aw = ApiWings()  # reads APIWINGS_API_KEY (aw_test_… or aw_live_…, from the dashboard)

try:
    media_id = aw.upload_media("./photo.jpg")
    post = aw.create_post("PROFILE_ID", "Hello from Python", [{"platform": "bluesky"}, {"platform": "linkedin"}], media=[media_id])
    print(post["id"], post["status"])
except ApiWingsError as e:
    print(e.status, e.code, e.message, e.platform_message, e.request_id, e.doc_url)
```

- **Keys:** create them in the dashboard under **API keys**. A test key (`aw_test_`) runs every check and simulates publishing, so nothing reaches the networks. Keep keys on your server.
- **Idempotency:** `create_post` generates an `idempotency_key` if you do not pass one; pass your own to retry safely without posting twice.
- **Check without publishing:** `validate_post(...)` takes the same arguments as `create_post` and returns, per network, whether it would be accepted.
- **Media:** `upload_media(path)` uploads a local file; files already at a public https URL go in `media_urls`.
- **Webhooks:** `verify_webhook(secret, header, body_bytes)` checks the `X-APIWings-Signature` header. `list_webhook_deliveries`, `test_webhook` and `redeliver_webhook` help you debug deliveries.
- **Reconnecting:** with the `data` of an `account.expiring` or `account.disconnected` webhook, `reconnect(data, redirect_url)` returns a fresh connect link for your user.
- **Other address:** `ApiWings(base_url=...)` or `APIWINGS_BASE_URL` (default `https://api.apiwings.com`).

Every method maps to one endpoint: profiles, connect, accounts, posts, media, webhooks, branding and usage. See `examples/publish.py`.

## Development

```bash
pip install -e ".[test]"
pytest
```

Documentation: [quickstart](https://apiwings.com/docs/quickstart) · [API reference](https://apiwings.com/docs/api) · support@apiwings.com

MIT License · LV Tech Labs, S.L.U.
