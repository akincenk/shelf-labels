import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pytest

from shelf_labels.api import fetch_labels, skus_url
from shelf_labels.cli import main
from shelf_labels.data import Label

KEY = "test-key-not-a-secret"


class Stub(BaseHTTPRequestHandler):
    """Answers like Warehouse-inventory-api: GET /api/v1/skus with X-API-Key."""

    skus: ClassVar[list] = []
    status = 200
    body: bytes | None = None
    seen: ClassVar[list] = []

    def do_GET(self):
        Stub.seen.append((self.path, self.headers.get("X-API-Key")))
        if self.path == "/old/api/v1/skus":
            self.send_response(302)
            self.send_header("Location", "http://other.invalid/api/v1/skus")
            self.end_headers()
            return
        if self.path != "/api/v1/skus":
            self.send_response(404)
            self.end_headers()
            return
        if self.headers.get("X-API-Key") != KEY:
            self.send_response(401, "Unauthorized")
            self.end_headers()
            return
        body = self.body if self.body is not None else json.dumps(self.skus).encode()
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    Stub.skus = [
        {"id": 1, "code": "WID-0042", "name": "Blue widget 40 mm", "category": "widgets"},
        {"id": 2, "code": "GS-1041", "name": "  Grass seed 1 kg ", "category": None},
    ]
    Stub.body, Stub.status, Stub.seen = None, 200, []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("INVENTORY_API_KEY", KEY)
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_reads_codes_and_sends_key(server):
    assert fetch_labels(server, "name") == [Label("WID-0042", "Blue widget 40 mm"), Label("GS-1041", "Grass seed 1 kg")]
    assert Stub.seen == [("/api/v1/skus", KEY)]
    assert fetch_labels(server + "/api/v1/skus/", "category") == [Label("WID-0042", "widgets"), Label("GS-1041", "")]
    assert fetch_labels(server) == [Label("WID-0042"), Label("GS-1041")]


def test_unusable_codes_are_skipped_with_a_warning(server):
    Stub.skus.append({"id": 3, "code": "Çim-01", "name": "x"})
    warnings = []
    assert len(fetch_labels(server, warnings=warnings)) == 2
    assert warnings == [
        f"{server}/api/v1/skus, item 3: code 'Çim-01' has characters outside printable ASCII: 'Ç'; skipped"
    ]


def test_missing_or_wrong_key(server, monkeypatch):
    monkeypatch.delenv("INVENTORY_API_KEY")
    with pytest.raises(ValueError, match="HTTP 401 Unauthorized \\(set INVENTORY_API_KEY\\)"):
        fetch_labels(server)
    assert Stub.seen[-1][1] is None
    monkeypatch.setenv("INVENTORY_API_KEY", "wrong")
    with pytest.raises(ValueError, match="HTTP 401 Unauthorized$"):
        fetch_labels(server)


def test_bad_responses(server):
    for body, msg in (
        (b"<html>", "not JSON"),
        (b'{"detail": "x"}', "JSON list"),
        (b'[{"name": "x"}]', "item 1 has no code"),
        (b"[]", "no SKUs"),
    ):
        Stub.body = body
        with pytest.raises(ValueError, match=msg):
            fetch_labels(server)


def test_redirect_is_not_followed(server):
    with pytest.raises(ValueError, match="HTTP 302.*not followed"):
        fetch_labels(server + "/old")
    assert [p for p, _ in Stub.seen] == ["/old/api/v1/skus"]


def test_key_never_sent_over_plain_http_to_another_host(monkeypatch):
    monkeypatch.setenv("INVENTORY_API_KEY", KEY)
    with pytest.raises(
        ValueError, match="refusing to send INVENTORY_API_KEY over plain http to inventory.example; use https"
    ):
        fetch_labels("http://inventory.example")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://x/y", "inventory.example", "https://user:pw@x.example"])
def test_only_plain_http_or_https_addresses(url):
    with pytest.raises(ValueError, match="--from-api"):
        skus_url(url)


def test_cli_pdf_and_zpl_from_api(server, tmp_path, capsys):
    Stub.skus.append({"id": 3, "code": "Çim-01", "name": "x"})
    out = tmp_path / "l.pdf"
    assert main(["pdf", "--from-api", server, "-o", str(out), "--layout", "avery-5160", "--text-column", "name"]) == 0
    assert out.read_bytes().startswith(b"%PDF")
    cap = capsys.readouterr()
    assert cap.out.strip() == f"wrote 2 labels on 1 page(s) to {out}, 1 code(s) skipped"
    assert "warning: " in cap.err and KEY not in cap.out + cap.err
    assert main(["zpl", "--from-api", server, "-o", str(tmp_path / "l.zpl"), "--layout", "zebra-2x1", "--strict"]) == 1
    assert "1 warning(s) and --strict given" in capsys.readouterr().err


def test_fit_error_keeps_api_item_number_after_skipped_code(server, tmp_path, capsys):
    code = "00012345678905123456"
    Stub.skus.extend([{"code": ""}, {"code": code}])
    out = tmp_path / "labels.zpl"
    assert main(["zpl", "--from-api", server, "-o", str(out), "--layout", "zebra-2x1"]) == 1
    assert f"item 4: {code!r} does not fit as code128" in capsys.readouterr().err
    assert not out.exists()


def test_cli_needs_exactly_one_source(server, tmp_path, capsys):
    csv = tmp_path / "in.csv"
    csv.write_text("sku\nA\n")
    out = str(tmp_path / "l.pdf")
    assert main(["pdf", "-o", out, "--layout", "avery-5160"]) == 1
    assert "give either a CSV file or --from-api URL" in capsys.readouterr().err
    assert main(["pdf", str(csv), "--from-api", server, "-o", out, "--layout", "avery-5160"]) == 1
    assert "give either" in capsys.readouterr().err
    assert main(["pdf", "--from-api", server, "--column", "code", "-o", out, "--layout", "avery-5160"]) == 1
    assert "--column is for CSV input" in capsys.readouterr().err
    assert main(["pdf", "--from-api", server, "--text-column", "price", "-o", out, "--layout", "avery-5160"]) == 1
    assert "must be one of: code, name, category" in capsys.readouterr().err
