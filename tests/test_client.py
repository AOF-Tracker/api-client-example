import json
import os
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from aoftracker import APIError, AuthenticationError, Client

KEY = "aof_" + "b" * 64


def response(data, status=200, **headers):
    result = MagicMock(status=status)
    result.read.return_value = data if isinstance(data, bytes) else json.dumps(data).encode()
    result.getheaders.return_value = list(headers.items())
    return result


class ClientTests(unittest.TestCase):
    def setUp(self):
        factory = patch("aoftracker.client.HTTPSConnection")
        self.factory = factory.start()
        self.addCleanup(factory.stop)
        self.conn = self.factory.return_value
        self.client = Client()

    def test_public_does_not_pick_up_env(self):
        self.conn.getresponse.return_value = response({"items": [], "full_access": False})
        with patch.dict(os.environ, {"AOF_API_KEY": KEY}):
            self.assertFalse(Client().indicators()["full_access"])
        self.factory.assert_called_once_with("aoftracker.org", timeout=20.0)
        self.assertNotIn("Authorization", self.conn.request.call_args.kwargs["headers"])
        self.conn.close.assert_called_once()

    def test_key_only_in_header(self):
        self.conn.getresponse.return_value = response({"items": [], "full_access": True})
        with patch.dict(os.environ, {"AOF_API_KEY": KEY}):
            client = Client.from_env()
        client.indicators(value="https://sensor.example/a+b", type="url", min_confidence=0)
        call = self.conn.request.call_args
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + KEY)
        self.assertNotIn(KEY, call.args[1] + repr(client))
        query = parse_qs(urlsplit(call.args[1]).query)
        self.assertEqual(query["value"], ["https://sensor.example/a+b"])
        self.assertEqual(query["min_confidence"], ["0"])

    def test_invalid_inputs_before_network(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(AuthenticationError):
            Client.from_env()
        for key in ("", "wrong", KEY + "\r\nInjected: foo"):
            with self.assertRaises(AuthenticationError):
                Client(key)
        for kw in ({"limit": 0}, {"limit": 501}, {"offset": -1}, {"min_confidence": 101},
                   {"api_key": KEY}, {"format": "csv"}):
            with self.assertRaises(ValueError):
                self.client.indicators(**kw)
        with self.assertRaises(ValueError):
            self.client.detail("../account/key")
        with self.assertRaises(ValueError):
            self.client.export("invalid")
        self.factory.assert_not_called()

    def test_rejected_key_cannot_silently_truncate_a_sync(self):
        self.conn.getresponse.return_value = response({"full_access": False, "items": []})
        with self.assertRaises(AuthenticationError):
            Client(KEY).indicators()
        with self.assertRaises(AuthenticationError):
            Client(KEY).export("stix")
        self.assertEqual(self.conn.request.call_count, 2)
        self.assertNotIn("format=stix", self.conn.request.call_args.args[1])

    def test_pagination(self):
        self.conn.getresponse.side_effect = [
            response({"items": [{"id": 1}], "next_offset": 17}),
            response({"items": [{"id": 2}], "next_offset": None}),
        ]
        items = self.client.iter_indicators(framework="ARTEX", offset=16, limit=1)
        self.assertEqual([row["id"] for row in items], [1, 2])
        uri = self.conn.request.call_args.args[1]
        self.assertIn("offset=17", uri)
        self.assertIn("framework=ARTEX", uri)

    def test_repeated_offset_is_an_error(self):
        self.conn.getresponse.return_value = response({"items": [], "next_offset": 0})
        with self.assertRaises(APIError):
            list(self.client.iter_indicators())

    def test_detail_stats_and_health(self):
        record_id = str(uuid4())
        self.conn.getresponse.return_value = response({})
        self.client.detail(record_id)
        self.client.stats()
        self.client.health()
        self.assertEqual(
            [c.args[1] for c in self.conn.request.call_args_list],
            ["/api/v1/indicators/" + record_id, "/api/v1/stats", "/api/v1/health"],
        )

    def test_exports(self):
        for fmt in ("csv", "json", "misp", "stix"):
            raw = b"id,type\r\n" if fmt == "csv" else b'{"items": []}'
            headers = {"X-Total-Count": "15", "X-Next-Offset": "10"}
            self.conn.getresponse.return_value = response(raw, **headers)
            page = self.client.export(fmt, limit=10)
            self.assertEqual((page.content, page.total, page.next_offset), (raw, 15, 10))
            self.assertIn("format=" + fmt, self.conn.request.call_args.args[1])

    def test_submit_is_explicit_and_bounded(self):
        reports = [{"value": "sensor.example", "type": "domain", "framework": "DEMO",
                    "confidence": 80, "observed_at": "2026-01-10T15:12:00Z"}]
        with self.assertRaises(AuthenticationError):
            self.client.submit_reports(reports)
        for invalid in ([], reports * 51, [{"value": "x" * 65536}]):
            with self.assertRaises(ValueError):
                Client(KEY).submit_reports(invalid)
        self.factory.assert_not_called()
        self.conn.getresponse.return_value = response({"accepted": 1}, 202)
        self.assertEqual(Client(KEY).submit_reports(reports)["accepted"], 1)
        call = self.conn.request.call_args
        self.assertEqual(call.args, ("POST", "/api/v1/reports"))
        self.assertEqual(json.loads(call.kwargs["body"]), {"reports": reports})
        self.assertEqual(call.kwargs["headers"]["Content-Type"], "application/json")

    def test_no_redirects_or_silent_retries(self):
        for status in (302, 401, 404, 429, 503):
            self.conn.getresponse.return_value = response(
                {"error": "rejected " + KEY}, status, **{"Retry-After": "60"}
            )
            with self.assertRaises(APIError) as caught:
                Client(KEY).indicators()
            self.assertNotIn(KEY, str(caught.exception))
            self.assertEqual(caught.exception.status, status)
            self.assertEqual(caught.exception.retry_after, 60)
        self.assertEqual(self.conn.request.call_count, 5)

    def test_transport_error_and_malformed_response(self):
        self.conn.getresponse.side_effect = [TimeoutError(), response(b"<html>")]
        for _ in range(2):
            with self.assertRaises(APIError):
                self.client.stats()
        self.assertEqual(self.conn.close.call_count, 2)
