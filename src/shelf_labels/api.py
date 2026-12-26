"""Read label codes from a Warehouse-inventory-api server (GET /api/v1/skus)."""

import ipaddress
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .data import Label, check_code

KEY_ENV = "INVENTORY_API_KEY"
SKUS_PATH = "/api/v1/skus"
MAX_BYTES = 20 * 1024 * 1024  # the API returns every SKU in one response; this is far above a large catalogue
FIELDS = ("code", "name", "category")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # urllib would resend X-API-Key to wherever a redirect points, so redirects are refused instead.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _is_local(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def skus_url(base: str) -> str:
    """Accept the server address (http://host:8000) or the full .../api/v1/skus URL."""
    base = base.rstrip("/")
    url = base if base.endswith(SKUS_PATH) else base + SKUS_PATH
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"--from-api needs an http:// or https:// address, got {base!r}")
    if parts.username or parts.password:
        raise ValueError(f"--from-api address must not contain a user name or password; use {KEY_ENV}")
    return url


def fetch_labels(
    base: str, text_field: str | None = None, warnings: list[str] | None = None, timeout: float = 30
) -> list[Label]:
    """Codes that cannot go on a label are skipped and reported in `warnings`."""
    if text_field not in (None, *FIELDS):
        raise ValueError(f"with --from-api, --text-column must be one of: {', '.join(FIELDS)}")
    warnings = [] if warnings is None else warnings
    url = skus_url(base)
    key = os.environ.get(KEY_ENV, "")
    host = urllib.parse.urlsplit(url).hostname or ""
    if key and url.startswith("http://") and not _is_local(host):
        raise ValueError(f"refusing to send {KEY_ENV} over plain http to {host}; use https")
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    if key:
        req.add_header("X-API-Key", key)
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as resp:
            body = resp.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        hint = f" (set {KEY_ENV})" if e.code == 401 and not key else ""
        if 300 <= e.code < 400:
            hint = f" (redirect to {e.headers.get('Location')!r} not followed; use that address)"
        raise ValueError(f"{url}: HTTP {e.code} {e.reason}{hint}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ValueError(f"{url}: {getattr(e, 'reason', e)}") from None
    if len(body) > MAX_BYTES:
        raise ValueError(f"{url}: response is larger than {MAX_BYTES // (1024 * 1024)} MB")
    try:
        items = json.loads(body)
    except ValueError:
        raise ValueError(f"{url}: response is not JSON") from None
    if not isinstance(items, list):
        raise ValueError(f"{url}: expected a JSON list of SKUs")  # noqa: TRY004 (server data error)
    labels = []
    for n, item in enumerate(items, 1):
        if not isinstance(item, dict) or not isinstance(item.get("code"), str):
            raise ValueError(f"{url}: item {n} has no code")  # noqa: TRY004 (server data error)
        code = item["code"]
        try:
            check_code(code)
        except ValueError as e:
            warnings.append(f"{url}, item {n}: {e}; skipped")
            continue
        text = item.get(text_field) if text_field else ""
        labels.append(Label(code, text.strip() if isinstance(text, str) else "", source=f"item {n}"))
    if not labels:
        raise ValueError(f"{url}: no SKUs to label")
    return labels
