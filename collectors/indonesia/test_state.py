import gzip
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from collector_state import State
from connectors.indonesia.pln_eproc import check
from indonesia import batam_record, bank


class IncrementalTests(unittest.TestCase):
    def test_repeat_and_expiration(self):
        before = datetime(2026, 11, 13, tzinfo=timezone.utc)
        after = before + timedelta(days=10)
        url = "https://www.plnbatam.com/notice.pdf"
        text = ("Pendaftaran peserta 20 November 2026 pukul 13.00 WIB • "
                "Pemasukan Dokumen Penawaran 22 November 2026 pukul 13.00 WIB • "
                "Pelaksana Pengadaan melalui email: bids@example.com")
        def record(now):
            return batam_record("Pembangunan transmisi", "Tender Terbuka mengundang penyedia",
                                url, b"pdf", text, "PDF p. 1", now)

        with tempfile.TemporaryDirectory() as temp:
            state = State(Path(temp))
            self.assertEqual(record(before).procurement_status, "open")
            self.assertEqual(record(before).deadline_basis, "registration")
            self.assertEqual(state.merge("pln_batam", [record(before)], before)["new"], 1)
            second = before + timedelta(hours=1)
            self.assertEqual(state.merge("pln_batam", [record(second)], second)["unchanged"], 1)
            self.assertEqual(state.merge("pln_batam", [record(after)], after)["changed"], 1)
            state.merge("pln_batam", [], after)
            self.assertEqual(len(state.all()), 1)
            self.assertEqual(state.all()[0]["entry_status"], "closed")
            state.close()

    def test_api_archives_rows_before_screening(self):
        now = datetime(2026, 11, 13, tzinfo=timezone.utc)
        rows = [{"id": "OP123", "project_ctry_name": "Indonesia", "procurement_group": "GO",
                 "bid_description": "Reconstruction of power transmission lines",
                 "noticedate": "02-Jan-2026", "submission_deadline_date": "2026-01-15"}]
        def respond(request):
            self.assertNotIn("procurement_group", request.url.params)
            return httpx.Response(200, json={"total": 1, "os": 0, "procnotices": rows})

        with tempfile.TemporaryDirectory() as temp, httpx.Client(transport=httpx.MockTransport(respond)) as client:
            state = State(Path(temp))
            records, stats = bank(client, now, 2, state)
            self.assertTrue(stats["verified_complete"])
            self.assertEqual(records[0].entry_status, "closed")
            body, = state.db.execute("SELECT body FROM raw").fetchone()
            self.assertIn(b"OP123", gzip.decompress(body))
            state.close()

    def test_pln_retries_are_bounded(self):
        waits = []
        def respond(request):
            return httpx.Response(503, headers={"Retry-After": "1"})
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            result = check(client, waits.append)
        self.assertEqual([row["http_status"] for row in result["attempts"]], [503, 503, 503])
        self.assertEqual(waits, [2, 4])

    def test_conditional_pdf_reuses_verified_bytes(self):
        from unittest.mock import patch
        from urllib.robotparser import RobotFileParser
        from indonesia import fetch_batam_pdf

        url = "https://www.plnbatam.com/notice.pdf"
        requests = []

        def respond(request):
            requests.append(request)
            if request.headers.get("If-None-Match") == '"v1"':
                return httpx.Response(304)
            return httpx.Response(200, headers={"ETag": '"v1"'}, content=b"pdf fixture")

        robots = RobotFileParser()
        robots.parse([])
        with (tempfile.TemporaryDirectory() as temp,
              httpx.Client(transport=httpx.MockTransport(respond)) as client,
              patch("indonesia.pdf_text", return_value=("original text", "PDF p. 1"))):
            state = State(Path(temp))
            first = fetch_batam_pdf(client, robots, url, False, state)
            second = fetch_batam_pdf(client, robots, url, False, state)
            self.assertEqual(first[:3], second[:3])
            self.assertFalse(first[3])
            self.assertTrue(second[3])
            self.assertEqual(len(requests), 2)
            state.close()
