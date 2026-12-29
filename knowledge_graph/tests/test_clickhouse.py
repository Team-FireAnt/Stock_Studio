"""가짜 ClickHouse 서버를 띄워 묻고 답을 읽는 것까지 본다."""

import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from knowledge_graph.supply.clickhouse import ClickHouse
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.tests.helpers import create_disclosure_row


@pytest.fixture
def server():
    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers["Content-Length"])
            self.server.query = self.rfile.read(size).decode("utf-8")
            self.server.options = parse_qs(urlparse(self.path).query)
            self.server.user = self.headers["X-ClickHouse-User"]
            self.send_response(self.server.status)
            self.end_headers()
            self.wfile.write(self.server.answer.encode("utf-8"))

        def log_message(self, *_):
            pass

    with HTTPServer(("127.0.0.1", 0), _Handler) as fake:
        fake.status, fake.answer = 200, ""
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        yield fake
        fake.shutdown()


def _connect(server):
    url = f"http://127.0.0.1:{server.server_port}"
    return ClickHouse(url, "reader", "secret")


def test_v31_reads_disclosures_from_the_given_day(server):
    server.answer = json.dumps(create_disclosure_row(), ensure_ascii=False)
    file = _connect(server).read_disclosures(date(2026, 12, 22))
    assert [item.seller_name for item in file.disclosures] == ["한미반도체"]
    assert server.options["param_since"] == ["2026-12-22"]
    assert server.options["max_threads"] == ["1"]
    assert "dart_supply_contracts" in server.query
    assert server.user == "reader"


def test_v35_server_error_is_reported_without_the_password(server):
    server.status, server.answer = 500, "Code: 241. Memory limit"
    with pytest.raises(SupplyError, match="Memory limit") as caught:
        _connect(server).read_disclosures(date(2026, 12, 22))
    assert "secret" not in str(caught.value)


def test_v35_closed_server_is_a_supply_error():
    source = ClickHouse("http://127.0.0.1:1", "reader", "secret")
    with pytest.raises(SupplyError, match="clickhouse"):
        source.read_companies()
