# SPDX-License-Identifier: AGPL-3.0-only
"""Functional unit tests for living_context_guard.py."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT_PATH = REPO_ROOT / "skill" / "living-context-steward" / "scripts" / "living_context_guard.py"
TEMPLATE_PATH = REPO_ROOT / "templates" / "LIVING_CONTEXT.md"

sys.path.insert(0, str(SCRIPT_PATH.parent))
import living_context_guard as guard  # noqa: E402


class TestGuardEngine(unittest.TestCase):
    def test_audit_canonical_thai_template(self) -> None:
        raw = TEMPLATE_PATH.read_text(encoding="utf-8")
        res = guard.audit_document(raw, today=dt.date(2026, 12, 14))
        self.assertTrue(res["structure"]["valid"])
        self.assertEqual(res["structure"]["section_order"], ["0", "1", "2", "3", "4"])
        self.assertTrue(res["locks"]["section_1_sha256"])
        self.assertGreater(res["placeholders"]["unfilled_count"], 0)
        codes = {w["code"] for w in res["warnings"]}
        self.assertIn("UNFILLED_PLACEHOLDERS", codes)
        self.assertIn("MISSING_EXPIRY_DATE", codes)

    def test_init_roundtrip_and_audit_clean(self) -> None:
        doc = guard.init_document(
            owner="วิศรุต / Lead Engineer",
            domain="แผนกวางแผนการผลิต",
            peer="สมชาย / Senior Ops",
            north_star="ลด Downtime นอกแผนโดยไม่ลดความปลอดภัย",
            invariants=["**ห้ามปรับค่าพารามิเตอร์เครื่องจักรเอง:** ต้องให้วิศวกรหน้างานเซ็นอนุมัติ"],
            mission="วิเคราะห์สาเหตุคอขวดไลน์บรรจุ B",
            today=dt.date(2026, 12, 14),
        )
        res = guard.audit_document(doc, today=dt.date(2026, 12, 14))
        self.assertTrue(res["structure"]["valid"])
        self.assertEqual(res["lifecycle"]["monthly_weeding_date"], "2027-01-13")
        self.assertFalse(res["lifecycle"]["weeding_overdue"])
        self.assertEqual(res["working_memory"]["checkpoint_expiration"], "2026-12-21")
        self.assertFalse(res["working_memory"]["expired"])
        self.assertEqual(res["working_memory"]["mission"], "วิเคราะห์สาเหตุคอขวดไลน์บรรจุ B")
        self.assertEqual(len(res["working_memory"]["open_blockers"]), 1)

    def test_detects_expired_weeding_superseded_strike3_and_bloat(self) -> None:
        doc = guard.init_document(
            owner="Owner A",
            domain="Ops",
            today=dt.date(2026, 10, 1),
        )
        doc = doc.replace(
            "- `[ระบุชื่อไฟล์หรือนโยบายเก่า]` → ถูกแทนที่โดย `[ระบุไฟล์ใหม่]` *(ห้าม AI นำข้อมูลเก่านี้มาอ้างอิง)*",
            "- `SOP-2023-Old.pdf` → ถูกแทนที่โดย `SOP-2026-v4.pdf`",
        )
        doc += "\n- **พบซ้ำ 3 ครั้ง (ต้องสร้างเกราะแข็ง):** ลืมตรวจหน่วยวัด kW vs MW → **Action:** สร้างสคริปต์ตรวจหน่วย\n"
        doc += "\n".join(f"<!-- filler line {i} -->" for i in range(260))

        res = guard.audit_document(doc, today=dt.date(2026, 12, 14), max_lines=250)
        codes = {w["code"] for w in res["warnings"]}
        self.assertTrue(res["lifecycle"]["weeding_overdue"])
        self.assertTrue(res["working_memory"]["expired"])
        self.assertTrue(res["size_budget"]["bloat_warning"])
        self.assertEqual(len(res["lifecycle"]["superseded_docs"]), 1)
        self.assertEqual(len(res["ratchet"]["strike_3_pending"]), 1)
        self.assertTrue(
            {
                "WEEDING_OVERDUE",
                "EXPIRED_WORKING_MEMORY",
                "SUPERSEDED_DOCS_ACTIVE",
                "STRIKE_3_ESCALATION_PENDING",
                "BLOAT_WARNING",
            }.issubset(codes)
        )

    def test_apply_close_updates_sec3_sec4_and_locks_sec1(self) -> None:
        base = guard.init_document(
            owner="Owner A",
            domain="Supply Chain",
            invariants=["**ห้ามอนุมัติ PO เกินงบ:** ต้องผ่านหัวหน้าแผนก"],
            today=dt.date(2026, 12, 14),
        )
        updated, report = guard.apply_close(
            base,
            today=dt.date(2026, 12, 14),
            mission="ตรวจแผนสำรองวัตถุดิบ Q1",
            framing="คาดว่าซัพพลายเออร์เจ้า A ส่งช้า 5 วัน",
            completed=["ดึงสต็อกคงเหลือล่าสุดจาก ERP"],
            blockers=["รอคำยืนยัน Lead Time จากฝ่ายจัดซื้อ"],
            expires="2026-12-20",
            outcome_rows=[
                {
                    "date": "2026-12-14",
                    "action": "ใช้สูตรคำนวณ Safety Stock ใหม่ | แบบแยก SKU",
                    "result": "เวิร์ก — ลดของขาดได้ 18% บนชุดข้อมูลย้อนหลัง",
                    "gate": "รอตรวจ",
                }
            ],
            ratchet_strike1=["ตรวจสอบสกุลเงิน USD vs THB ทุกครั้งก่อนสรุปต้นทุน"],
            guide_proposals=["เพิ่มข้อห้าม: ห้ามใช้เรตแลกเปลี่ยนเก่าเกิน 7 วัน"],
        )

        self.assertTrue(report["section_1_lock"]["immutable_verified"])
        self.assertTrue(report["diff_validation"]["passed"])
        self.assertEqual(len(report["pending_guide_proposals"]), 1)
        # Ensure guide proposal was NOT injected into Section 1 of updated file
        parsed_new = guard.parse_document(updated)
        self.assertNotIn("ห้ามใช้เรตแลกเปลี่ยนเก่าเกิน 7 วัน", parsed_new.sections["1"].content)
        # Ensure pipe in outcome cell was escaped cleanly
        self.assertIn(r"แบบแยก SKU", parsed_new.sections["4"].content)
        self.assertIn(r"\|", parsed_new.sections["4"].content)
        self.assertIn("รอคำยืนยัน Lead Time จากฝ่ายจัดซื้อ", parsed_new.sections["3"].content)

    def test_cli_end_to_end_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            init_file = tmp_dir / "LIVING_CONTEXT.md"
            updated_file = tmp_dir / "LIVING_CONTEXT_updated.md"

            p1 = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPT_PATH),
                    "init",
                    "--owner",
                    "กัปตัน",
                    "--domain",
                    "AI Harness",
                    "--today",
                    "2026-12-14",
                    "--out",
                    str(init_file),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            init_json = json.loads(p1.stdout)
            self.assertEqual(init_json["status"], "INITIALIZED")

            p2 = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPT_PATH),
                    "apply-close",
                    str(init_file),
                    "--mission",
                    "ทดสอบ Copilot Basic Skill",
                    "--completed",
                    "สร้างสคริปต์ guard เสร็จแล้ว",
                    "--blocker",
                    "รออัปโหลดทดสอบจริงบน Copilot Basic",
                    "--expires",
                    "2026-12-21",
                    "--today",
                    "2026-12-14",
                    "--out",
                    str(updated_file),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            close_json = json.loads(p2.stdout)
            self.assertTrue(close_json["section_1_lock"]["immutable_verified"])

            p3 = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPT_PATH),
                    "validate-diff",
                    str(init_file),
                    str(updated_file),
                    "--today",
                    "2026-12-14",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            diff_json = json.loads(p3.stdout)
            self.assertTrue(diff_json["passed"])
            self.assertTrue(diff_json["section_1_unchanged"])


if __name__ == "__main__":
    unittest.main()
