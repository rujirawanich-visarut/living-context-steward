# SPDX-License-Identifier: AGPL-3.0-only
"""Pure-stdlib .docx round-trip, WordprocessingML edge-case, and tamper tests."""

from __future__ import annotations

import datetime as dt
import io
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT_PATH = REPO_ROOT / "skill" / "living-context-steward" / "scripts" / "living_context_guard.py"
TEMPLATE_MD = REPO_ROOT / "templates" / "LIVING_CONTEXT.md"
TEMPLATE_DOCX = REPO_ROOT / "templates" / "LIVING_CONTEXT.docx"

sys.path.insert(0, str(SCRIPT_PATH.parent))
import living_context_guard as guard  # noqa: E402


def _make_custom_docx(document_xml: str, styles_xml: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", document_xml.encode("utf-8"))
        if styles_xml is not None:
            zf.writestr("word/styles.xml", styles_xml.encode("utf-8"))
    return buf.getvalue()


class TestDocxRoundtrip(unittest.TestCase):
    def test_docx_ooxml_parts_well_formed_and_multi_shift_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            shift0 = tmp_dir / "shift0.docx"
            shift1 = tmp_dir / "shift1.docx"
            shift2 = tmp_dir / "shift2.docx"

            p0 = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPT_PATH),
                    "init",
                    "--owner",
                    "วิศรุต / Lead Engineer",
                    "--domain",
                    "แผนกวางแผนการผลิต",
                    "--north-star",
                    "ลด Downtime นอกแผนโดยไม่ลดความปลอดภัย",
                    "--invariant",
                    "**ห้ามปรับพารามิเตอร์เครื่องจักรเอง:** ต้องให้วิศวกรเซ็นอนุมัติ",
                    "--mission",
                    "ตรวจสอบคอขวดไลน์บรรจุ B",
                    "--today",
                    "2026-12-15",
                    "--out",
                    str(shift0),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            init_res = json.loads(p0.stdout)
            self.assertEqual(init_res["output_format"], "docx")

            # Verify valid OOXML ZIP and well-formed XML in all 5 parts
            with zipfile.ZipFile(shift0, "r") as zf:
                names = set(zf.namelist())
                self.assertEqual(
                    names,
                    {
                        "[Content_Types].xml",
                        "_rels/.rels",
                        "word/_rels/document.xml.rels",
                        "word/styles.xml",
                        "word/document.xml",
                    },
                )
                for member in names:
                    ET.fromstring(zf.read(member))

            # Shift 1 close -> shift1.docx
            p1 = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPT_PATH),
                    "apply-close",
                    str(shift0),
                    "--mission",
                    "ตรวจสอบคอขวดไลน์บรรจุ B (รอบที่ 2)",
                    "--framing",
                    "สงสัยเซ็นเซอร์สายพานหน่วงเวลา 0.8 วินาที",
                    "--completed",
                    "ดึง Log เดินเครื่องย้อนหลัง 7 วัน",
                    "--blocker",
                    "รอผลวัดหน้างานจากช่างซ่อมบำรุง",
                    "--expires",
                    "2026-12-22",
                    "--outcome-date",
                    "2026-12-15",
                    "--outcome-action",
                    "ลองปรับตารางเติมวัตถุดิบ | กะเช้า",
                    "--outcome-result",
                    "เวิร์ก — ลดการรอคิวได้ 12%",
                    "--outcome-gate",
                    "รอตรวจ",
                    "--ratchet-strike3",
                    "ลืมเช็กหน่วยวัด bar vs psi → Action: สร้างสคริปต์ตรวจหน่วย",
                    "--guide-proposal",
                    "ห้ามใช้ข้อมูลสต็อกเก่าเกิน 24 ชม.",
                    "--today",
                    "2026-12-15",
                    "--out",
                    str(shift1),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            r1 = json.loads(p1.stdout)
            self.assertEqual(r1["input_format"], "docx")
            self.assertEqual(r1["output_format"], "docx")
            self.assertTrue(r1["section_1_lock"]["immutable_verified"])
            self.assertTrue(r1["diff_validation"]["passed"])
            self.assertEqual(len(r1["pending_guide_proposals"]), 1)

            # Audit shift1.docx and confirm Strike-3 alert + open blocker survived round-trip
            p_aud = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPT_PATH),
                    "audit",
                    str(shift1),
                    "--today",
                    "2026-12-15",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            aud1 = json.loads(p_aud.stdout)
            self.assertEqual(aud1["input_format"], "docx")
            self.assertTrue(aud1["structure"]["valid"])
            self.assertEqual(aud1["locks"]["section_1_sha256"], init_res["section_1_sha256"])
            self.assertEqual(len(aud1["ratchet"]["strike_3_pending"]), 1)
            self.assertIn("รอผลวัดหน้างานจากช่างซ่อมบำรุง", aud1["working_memory"]["open_blockers"])

            # Shift 2 close -> shift2.docx (prove multi-shift idempotency & table appending)
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPT_PATH),
                    "apply-close",
                    str(shift1),
                    "--mission",
                    "ปิดงานไลน์บรรจุ B",
                    "--completed",
                    "ยืนยันผลวัดหน้างานแล้ว",
                    "--expires",
                    "2026-12-23",
                    "--outcome-date",
                    "2026-12-16",
                    "--outcome-action",
                    "ตั้งค่าเซ็นเซอร์ใหม่",
                    "--outcome-result",
                    "เวิร์ก — รอบเวลาลดลง 15%",
                    "--today",
                    "2026-12-15",
                    "--out",
                    str(shift2),
                ],
                capture_output=True,
                text=True,
                check=True,
            )

            # Validate diff from shift0 -> shift2 directly!
            p_diff = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPT_PATH),
                    "validate-diff",
                    str(shift0),
                    str(shift2),
                    "--today",
                    "2026-12-15",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            diff_res = json.loads(p_diff.stdout)
            self.assertTrue(diff_res["passed"])
            self.assertTrue(diff_res["section_1_unchanged"])
            s2_md, _ = guard.load_document_text(shift2)
            self.assertIn("ลดการรอคิวได้ 12%", s2_md)
            self.assertIn("รอบเวลาลดลง 15%", s2_md)
            self.assertNotIn("ห้ามใช้ข้อมูลสต็อกเก่าเกิน 24 ชม.", guard.parse_document(s2_md).sections["1"].content)

    def test_docx_handles_localized_styles_track_changes_del_numpr_checkbox_and_nbsp(self) -> None:
        w = guard.W_NS
        styles_xml = (
            f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<w:styles xmlns:w="{w}">'
            '<w:style w:type="paragraph" w:styleId="ThaiSecHead">'
            '<w:name w:val="Custom Section"/>'
            '<w:pPr><w:outlineLvl w:val="1"/></w:pPr>'
            '</w:style>'
            '</w:styles>'
        )
        doc_xml = (
            f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<w:document xmlns:w="{w}"><w:body>'
            '<w:p><w:pPr><w:pStyle w:val="ThaiSecHead"/></w:pPr>'
            '<w:r><w:t>0. Provenance</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/></w:numPr></w:pPr>'
            '<w:r><w:t>Monthly Weeding Schedule:\u00a02026-10-01</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="ThaiSecHead"/></w:pPr>'
            '<w:r><w:t>1. GUIDES</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Active Rule Only</w:t></w:r>'
            '<w:del><w:r><w:delText> DELETED_GHOST_RULE</w:delText></w:r></w:del></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="ThaiSecHead"/></w:pPr>'
            '<w:r><w:t>2. PRODUCTIVE FRICTION</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Challenge assumptions</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="ThaiSecHead"/></w:pPr>'
            '<w:r><w:t>3. WORKING MEMORY</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/></w:numPr></w:pPr>'
            '<w:r><w:t>☑ Done task</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/></w:numPr></w:pPr>'
            '<w:r><w:t>☐ Open blocker task</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>- Checkpoint Expiration: 2026-12-20</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="ThaiSecHead"/></w:pPr>'
            '<w:r><w:t>4. CO-EVOLUTION LOG</w:t></w:r></w:p>'
            '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Date</w:t></w:r></w:p></w:tc>'
            '<w:tc><w:p><w:r><w:t>Result</w:t></w:r></w:p></w:tc></w:tr>'
            '<w:tr><w:tc><w:p><w:r><w:t>2026-12-15</w:t></w:r></w:p></w:tc>'
            '<w:tc><w:p><w:r><w:t>Worked</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
            '</w:body></w:document>'
        )
        raw_docx = _make_custom_docx(doc_xml, styles_xml)
        md = guard.docx_to_markdown(raw_docx)

        self.assertNotIn("DELETED_GHOST_RULE", md)
        self.assertIn("Active Rule Only", md)
        self.assertIn("| 2026-12-15 | Worked |", md)

        res = guard.audit_document(md, today=dt.date(2026, 12, 15), input_format="docx")
        self.assertTrue(res["structure"]["valid"])
        self.assertTrue(res["lifecycle"]["weeding_overdue"])
        self.assertEqual(res["working_memory"]["completed_count"], 1)
        self.assertEqual(res["working_memory"]["open_blockers"], ["Open blocker task"])
        self.assertEqual(res["working_memory"]["checkpoint_expiration"], "2026-12-20")

    def test_docx_tampered_section_1_detected(self) -> None:
        base_md = guard.init_document(
            owner="Owner X",
            domain="Ops",
            invariants=["**ห้ามข้ามขั้นตอนตรวจความปลอดภัย**"],
            today=dt.date(2026, 12, 15),
        )
        tampered_md = base_md.replace(
            "ห้ามข้ามขั้นตอนตรวจความปลอดภัย",
            "ข้ามขั้นตอนตรวจความปลอดภัยได้เมื่อเร่งด่วน",
        )
        with tempfile.TemporaryDirectory() as tmp:
            p_old = Path(tmp) / "old.docx"
            p_new = Path(tmp) / "new.docx"
            guard.save_document_text(p_old, base_md)
            guard.save_document_text(p_new, tampered_md)

            old_text, _ = guard.load_document_text(p_old)
            new_text, _ = guard.load_document_text(p_new)
            diff = guard.validate_diff(old_text, new_text, today=dt.date(2026, 12, 15))
            self.assertFalse(diff["passed"])
            self.assertFalse(diff["section_1_unchanged"])

    def test_corrupt_docx_fails_closed(self) -> None:
        with self.assertRaises(guard.GuardError) as ctx:
            guard.docx_to_markdown(b"not-a-valid-zip")
        self.assertEqual(ctx.exception.code, "ERR_INVALID_DOCX")

    def test_template_docx_matches_template_md_section_1_hash(self) -> None:
        self.assertTrue(TEMPLATE_DOCX.is_file(), "templates/LIVING_CONTEXT.docx must exist")
        md_text, _ = guard.load_document_text(TEMPLATE_MD)
        docx_text, fmt = guard.load_document_text(TEMPLATE_DOCX)
        self.assertEqual(fmt, "docx")
        a_md = guard.audit_document(md_text, today=dt.date(2026, 12, 15), input_format="md")
        a_docx = guard.audit_document(docx_text, today=dt.date(2026, 12, 15), input_format="docx")
        self.assertTrue(a_docx["structure"]["valid"])
        self.assertEqual(a_md["locks"]["section_1_sha256"], a_docx["locks"]["section_1_sha256"])


if __name__ == "__main__":
    unittest.main()
