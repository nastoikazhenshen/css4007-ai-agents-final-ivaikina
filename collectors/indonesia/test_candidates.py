import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

from attachments import Documents, links
from collector_state import State
from connectors.indonesia.scope import candidate_reason
from indonesia import batam, bank, TenderRecord

NOW = datetime(2026,11,21,tzinfo=timezone.utc)


class CandidateTests(unittest.TestCase):
    def test_insulators_and_grid_without_construction_word(self):
        self.assertIsNotNone(candidate_reason("Pengadaan Isolator Kaca"))
        self.assertIsNotNone(candidate_reason("Supply of line hardware 20 kV"))
        self.assertIsNotNone(candidate_reason("Extension of 20 kV distribution network"))
        self.assertIsNotNone(candidate_reason("Lot 1",project="Power Transmission Development"))
        self.assertIsNone(candidate_reason("Office furniture and chairs"))

    def test_batam_keeps_card_when_document_is_denied(self):
        url = "https://www.plnbatam.com/wp-content/uploads/2026/11/isolator.pdf"
        markup = f'<p>Pengadaan Isolator Kaca</p><div><a href="{url}">Pengadaan Isolator Kaca</a></div>'
        def respond(request):
            if request.url.path.endswith("robots.txt"):
                return httpx.Response(404)
            if request.url.path.endswith(".pdf"):
                return httpx.Response(403)
            return httpx.Response(200,text=markup)
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            cards, info = batam(client,NOW,False)
        self.assertEqual(len(cards),1)
        self.assertEqual(str(cards[0].tender_url),url)
        self.assertEqual(cards[0].entry_status,"unknown")
        self.assertEqual(cards[0].contacts,[])
        self.assertEqual(info["status"],"partial")

    def test_world_bank_keeps_sparse_candidate(self):
        data = {"id":"OP987","project_ctry_name":"Indonesia","bid_description":"Glass insulators",
                "notice_text":'<a href="https://documents1.worldbank.org/report.pdf">Specification</a>'}
        def respond(request):
            return httpx.Response(200,json={"total":1,"os":0,"procnotices":[data]})
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            cards, _ = bank(client,NOW,1)
        self.assertEqual(len(cards),1)
        self.assertIsNone(cards[0].deadline_at_utc)
        self.assertEqual(cards[0].contacts,[])
        self.assertEqual(len(cards[0].documents),1)
        self.assertEqual(cards[0].processing_status,"pending_verification")

    def test_attachment_is_linked_persisted_and_denial_retained(self):
        url = "https://www.plnbatam.com/notice.pdf"
        def respond(request):
            if request.url.path.endswith("robots.txt"):
                return httpx.Response(404)
            if request.url.path=="/denied.pdf":
                return httpx.Response(403)
            return httpx.Response(200,content=b"%PDF-fixture")
        with tempfile.TemporaryDirectory() as directory:
            state=State(Path(directory)/"state")
            with httpx.Client(transport=httpx.MockTransport(respond)) as client:
                download=Documents(client,state,Path(directory)/"files")
                doc=download.fetch("pln_batam","1",{"source_url":url,"document_kind":"tender_document"})
                denied=download.fetch("pln_batam","2",{"source_url":url.replace("notice","denied")})
            self.assertEqual(doc["download_status"],"downloaded")
            self.assertTrue(Path(doc["local_path"]).exists())
            self.assertEqual(denied["download_status"],"access_restricted")
            self.assertIn("403",denied["download_reason"])
            self.assertEqual(state.db.execute("SELECT COUNT(*) FROM documents").fetchone()[0],2)
            state.close()

    def test_public_link_allowlist(self):
        text = '<a href="https://attacker.invalid/x.pdf">Bad</a><a href="https://pubdocs.worldbank.org/x.zip">Good</a>'
        self.assertEqual(len(links(text,"https://worldbank.org")),1)

    def test_vms_list_parser_keeps_title_without_link(self):
        from connectors.indonesia.pln_vms import listed_rows
        data='<main><table><tbody><tr><td>1</td><td>21 November</td><td>Pembangunan jaringan listrik</td></tr></tbody></table></main>'
        records=listed_rows(data)
        self.assertEqual(len(records),1)
        self.assertIsNone(records[0]["url"])
        self.assertIn("jaringan listrik",records[0]["title"])

    def test_pln_list_parse_without_authentication(self):
        from connectors.indonesia.pln_eproc import collect
        def respond(request):
            path=request.url.path
            if "pengumumanPengadaan.js" in path:
                return httpx.Response(200,text='url: BASE_URL + "portal/pengumuman_pengadaan/alldata"')
            if path.endswith("/alldata"):
                return httpx.Response(200,json={"data":{"pengumumanPengadaanList":[
                    {"noPengadaan":"abc","namaPengadaan":"Pengadaan Isolator"}]}})
            return httpx.Response(200,text='<script src="/assets/pengumumanPengadaan.js"></script>')
        with tempfile.TemporaryDirectory() as temp,httpx.Client(transport=httpx.MockTransport(respond)) as client:
            state=State(Path(temp))
            rows,stats=collect(client,NOW,state)
            self.assertEqual(len(rows),1)
            self.assertEqual(stats["records_loaded"],1)
            self.assertEqual(stats["status"],"partial")
            state.close()

    def test_generic_notice_label_gets_official_project_subject(self):
        from indonesia import notice_title
        description="Sehubungan Tender Terbuka Pekerjaan Pengadaan Monitoring Dan Fault Indicator Jaringan Tegangan Rendah di PT PLN Batam"
        self.assertEqual(notice_title("Pengumuman Tender Terbuka",description),
                         "Pengadaan Monitoring Dan Fault Indicator Jaringan Tegangan Rendah")
