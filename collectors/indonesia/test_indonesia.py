import unittest
from datetime import datetime, timezone
from indonesia import batam_record, parse_window, related_update, relevant

NOW = datetime(2026, 11, 13, tzinfo=timezone.utc)
URL = "https://www.plnbatam.com/wp-content/uploads/notice.pdf"
CHANGE = "https://www.plnbatam.com/wp-content/uploads/change.pdf"
TITLE = "Pembangunan jaringan distribusi"
INVITE = "Tender Terbuka. PLN Batam mengundang penyedia barang dan jasa."
REGISTRATION = "Pendaftaran dan pengambilan RKS 10 November 2026 pukul 09.00 WIB s.d. 20 November 2026 pukul 13.00 WIB"
CONTACT = " • Pelaksana Pengadaan melalui email: bids@example.com"


class ParsingTests(unittest.TestCase):
    def test_indonesian_scope(self):
        self.assertTrue(relevant("Pembangunan jaringan distribusi 20 kV"))
        self.assertTrue(relevant("Rekonstruksi saluran transmisi HVDC"))
        self.assertFalse(relevant("Pembangunan jaringan fiber optic FO ADSS"))
        self.assertFalse(relevant("Pembangunan utility box jalur kabel SKTM"))


    def test_ocr_prefers_indonesian_when_installed(self):
        from indonesia import preferred_ocr_languages
        self.assertEqual(preferred_ocr_languages("List of available languages (2):\nind\neng\n"), "ind+eng")
        self.assertEqual(preferred_ocr_languages("List of available languages (1):\neng\n"), "eng")
        self.assertEqual(preferred_ocr_languages("List of available languages (1):\nind\n"), "ind")

    def test_registration_is_effective_deadline(self):
        r = batam_record(TITLE, INVITE, URL, b"pdf", REGISTRATION + CONTACT, "PDF p. 1", NOW)
        self.assertEqual(r.deadline_at_utc, r.registration_deadline_at_utc)
        self.assertIsNone(r.bid_deadline_at_utc)
        self.assertEqual(r.deadline_basis, "registration")
        self.assertEqual(r.entry_status, "open")
        self.assertEqual(r.contacts[0].email, "bids@example.com")

    def test_expired_registration_blocks_new_participant(self):
        source = REGISTRATION.replace("20 November", "12 November")
        source += " • Pemasukan Dokumen Penawaran 27 November 2026 pukul 13.00 WIB"
        r = batam_record(TITLE, INVITE, URL, b"pdf", source, "PDF p. 1", NOW)
        self.assertEqual(r.deadline_at_utc, r.registration_deadline_at_utc)
        self.assertGreater(r.bid_deadline_at_utc, NOW)
        self.assertEqual(r.entry_status, "closed")
        self.assertEqual(r.procurement_status, "unknown")

    def test_updates_and_ocr(self):
        title = "Pembangunan Transmisi RE-Route Tower T.41 – T.46 Sagulung – Panaran"
        self.assertTrue(related_update(title, None, "Perubahan Waktu Aanwijzing Re-Route T41-T46 Panaran", CHANGE))
        self.assertFalse(related_update(title, None, "Perubahan Waktu Aanwijzing Re-Route T42-T46 Panaran", CHANGE))
        old = REGISTRATION.replace("20 November", "12 November")
        revised = "Perpanjangan pendaftaran 25 November 2026 pukul 15.00 WIB"
        change = (CHANGE, "Perpanjangan pendaftaran", b"update", revised, "PDF p. 1")
        r = batam_record(TITLE, INVITE, URL, b"pdf", old + CONTACT, "PDF p. 1", NOW, [change])
        self.assertEqual(r.deadline_at_utc.day, 25)
        self.assertEqual(r.entry_status, "open")
        self.assertTrue(any(str(e.source_url) == CHANGE and "25 November" in e.original_excerpt for e in r.evidence))
        ocr = batam_record(TITLE, INVITE, URL, b"pdf", old, "PDF (OCR)", NOW)
        self.assertEqual(ocr.entry_status, "unknown")
        cancellation = (CHANGE, "Pembatalan tender", b"update", "", "PDF p. 1")
        r = batam_record(TITLE, INVITE, URL, b"pdf", REGISTRATION, "PDF p. 1", NOW, [cancellation])
        self.assertEqual(r.procurement_status, "cancelled")
        self.assertEqual(r.entry_status, "closed")

    def test_future_registration_start(self):
        r = batam_record(TITLE, INVITE, URL, b"pdf", REGISTRATION.replace("10 November", "17 November"),
                         "PDF p. 1", NOW)
        self.assertEqual(r.entry_status, "unknown")

    def test_revision_can_confirm_registration_from_scanned_original(self):
        old = REGISTRATION.replace("10 November", "05 Maret").replace("20 November", "25 Maret")
        revised = old.replace("25 Maret", "30 Maret") + CONTACT
        change = (CHANGE, "Perubahan Waktu Aanwijzing", b"update", revised, "PDF p. 1")
        r = batam_record(TITLE, INVITE, URL, b"pdf", old, "PDF (OCR)", NOW, [change])
        self.assertEqual(r.deadline_at_utc.day, 30)
        self.assertEqual(r.deadline_at_utc.month, 3)
        self.assertEqual(r.entry_status, "closed")
        self.assertEqual(r.contacts[0].email, "bids@example.com")

    def test_deadline_timezone_and_history(self):
        source = ("Nomor : 01.Pm/X/2026 • Pemasukan Dokumen Penawaran 29 September s.d 06 Oktober 2026 "
                  "(batas akhir pukul 13.30 WIB) • Pelaksana Pengadaan melalui email: bids@example.com")
        r = batam_record("Pembangunan transmisi", "", URL, b"pdf", source, "PDF p. 1", NOW)
        self.assertEqual(r.deadline_at_utc.isoformat(), "2026-10-06T06:30:00+00:00")
        self.assertEqual(r.procurement_status, "closed")
        self.assertEqual(r.processing_status, "archived")

    def test_requires_end_time_and_evidence(self):
        self.assertEqual(parse_window("02 November 2026 pukul 10.00 WIB s.d 30 November 2026"),
                         (None, None, None))
        r = batam_record("Pembangunan transmisi", "", URL, b"pdf",
                         "Corporate office: general@example.com", "PDF p. 1", NOW)
        self.assertEqual(r.contacts, [])


if __name__ == "__main__":
    unittest.main()
