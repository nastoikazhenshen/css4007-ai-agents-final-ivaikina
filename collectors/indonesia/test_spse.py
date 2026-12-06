import unittest

from connectors.indonesia.spse import result_rows


class SpseTests(unittest.TestCase):
    def test_only_first_party_tender_links_from_tender_table(self):
        markup = """
        <a href="/esdm/lelang/42/pengumumanlelang">Outside table</a>
        <table id="tbllelang"><tbody>
          <tr><td>123</td><td><a href="/esdm/lelang/123/pengumumanlelang">Pembangunan jaringan listrik</a></td>
            <td>ESDM</td><td><a href="/esdm/lelang/123/jadwal">Pendaftaran</a></td></tr>
          <tr><td><a href="https://example.com/esdm/lelang/5/pengumumanlelang">Other site</a></td></tr>
          <tr><td>Tidak ditemukan data yang sesuai</td></tr>
        </tbody></table>"""
        rows = result_rows(markup, "esdm")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "123")
        self.assertEqual(rows[0]["buyer"], "ESDM")
        self.assertEqual(rows[0]["stage"], "Pendaftaran")
        self.assertEqual(rows[0]["schedule"], "https://spse.inaproc.id/esdm/lelang/123/jadwal")
