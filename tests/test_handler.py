"""Offline tests - no network. The fixture is 2 records copied from a real
TMview response captured in the browser; it is used ONLY in tests, never served."""
import json
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import unittest
from unittest import mock

os.environ["PROXY_URLS"] = "http://u:p@10.0.0.1:8080,http://u:p@10.0.0.2:8080"
os.environ["MIN_INTERVAL_S"] = "0"

from app import handler, tmview  # noqa: E402
from app.proxy import ProxyPool, redact  # noqa: E402

FIXTURE = {
    "tradeMarks": [
        {"ST13": "CR500002002000163", "tmName": "NIKE", "tmOffice": "CR",
         "applicationNumber": "2002-000163", "tradeMarkStatus": "Registered",
         "niceClass": [9], "applicantName": ["NIKE INNOVATE C.V."],
         "applicationDate": "2002-01-10T12:00:00.000Z"},
        {"ST13": "BR500000811058913", "tmName": "NIKE", "tmOffice": "BR",
         "applicationNumber": "811058913", "tradeMarkStatus": "Registered",
         "applicantName": ["Nike Innovate C.V."],
         "applicationDate": "1983-01-05T12:00:00.000Z"},
    ],
    "page": 1, "totalPages": 533, "totalResults": 15989,
}


def ev(path, **qs):
    return {"rawPath": path, "queryStringParameters": qs,
            "requestContext": {"http": {"method": "GET"}}}


class MapTest(unittest.TestCase):
    def test_shape(self):
        r = tmview.map_result(FIXTURE["tradeMarks"][0])
        self.assertEqual(r, {
            "name": "NIKE", "office": "CR", "status": "Registered",
            "application_number": "2002-000163", "nice_classes": [9],
            "applicant": "NIKE INNOVATE C.V.", "application_date": "2002-01-10",
            "st13": "CR500002002000163",
            "source_url": "https://www.tmdn.org/tmdsview-cdc/trademark/data/CR500002002000163",
        })

    def test_missing_nice_class(self):
        self.assertEqual(tmview.map_result(FIXTURE["tradeMarks"][1])["nice_classes"], [])


class HandlerTest(unittest.TestCase):
    def setUp(self):
        handler._pool = None

    @mock.patch("app.tmview.prime_session")
    @mock.patch("app.tmview.search", return_value=FIXTURE)
    @mock.patch("app.handler.egress_ip", return_value="203.0.113.7")
    def test_search(self, _ip, search, _prime):
        out = handler.lambda_handler(ev("/search", q="nike", page="2"), None)
        body = json.loads(out["body"])
        self.assertEqual(out["statusCode"], 200)
        self.assertEqual(body["total_results"], 15989)
        self.assertEqual(body["count"], 2)
        self.assertEqual(body["page"], 2)
        self.assertEqual(body["egress_ip"], "203.0.113.7")
        self.assertEqual(search.call_args.args[1:], ("nike", 2))
        self.assertEqual(set(body), {"query", "page", "total_results", "count",
                                     "results", "egress_ip", "fetched_live_at"})

    def test_validation(self):
        self.assertEqual(handler.lambda_handler(ev("/search"), None)["statusCode"], 400)
        self.assertEqual(handler.lambda_handler(ev("/search", q="x", page="abc"), None)["statusCode"], 400)
        self.assertEqual(handler.lambda_handler(ev("/search", q="x", page="0"), None)["statusCode"], 400)
        self.assertEqual(handler.lambda_handler(ev("/nope"), None)["statusCode"], 404)

    @mock.patch("app.handler.egress_ip")
    def test_retry_rotates_proxy(self, ip):
        used = []

        def fake(opener):
            used.append(opener)
            if len(used) == 1:
                raise OSError("proxy dead")
            return "198.51.100.1"
        ip.side_effect = fake
        with mock.patch("app.handler.build_opener", side_effect=lambda u: u):
            out = handler.lambda_handler(ev("/health"), None)
        self.assertEqual(json.loads(out["body"]), {"status": "ok", "egress_ip": "198.51.100.1"})
        self.assertNotEqual(used[0], used[1])  # second attempt used a different proxy

    @mock.patch("app.handler.egress_ip", side_effect=tmview.UpstreamError("blocked"))
    def test_upstream_failure_is_502_not_fake_data(self, _):
        out = handler.lambda_handler(ev("/health"), None)
        self.assertEqual(out["statusCode"], 502)


class PoolTest(unittest.TestCase):
    def test_round_robin(self):
        p = ProxyPool(["a", "b", "c"])
        self.assertEqual(sorted(p.next() for _ in range(3)), ["a", "b", "c"])

    def test_redact(self):
        self.assertEqual(redact("http://user:secret@1.2.3.4:80"), "1.2.3.4:80")


class WafDetectionTest(unittest.TestCase):
    def test_html_is_error(self):
        html = b"<html><head><title>Request Rejected</title></head><body>Your support ID is: <123></body></html>"
        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        resp.read.return_value = html
        resp.headers = {"Content-Type": "text/html"}
        opener = mock.MagicMock()
        opener.open.return_value = resp
        with self.assertRaisesRegex(tmview.UpstreamError, "WAF support ID 123"):
            tmview.search(opener, "nike", 1)


if __name__ == "__main__":
    unittest.main()
