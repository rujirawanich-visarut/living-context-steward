# SPDX-License-Identifier: AGPL-3.0-only
"""Copilot 365 portability, budget, AST stdlib-only, and ZIP relocation tests."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
INSTRUCTIONS_PATH = REPO_ROOT / "instructions" / "copilot_basic_instructions.txt"
SKILL_DIR = REPO_ROOT / "skill" / "living-context-steward"
SCRIPT_PATH = SKILL_DIR / "scripts" / "living_context_guard.py"

sys.path.insert(0, str(REPO_ROOT / "qa"))
import build_release  # noqa: E402


class TestCopilotPortability(unittest.TestCase):
    def test_thin_instructions_within_1500_char_budget(self) -> None:
        text = INSTRUCTIONS_PATH.read_text(encoding="utf-8").strip()
        self.assertGreater(len(text), 200)
        self.assertLessEqual(
            len(text),
            1500,
            f"Thin Router Instructions exceeded 1,500 chars ({len(text)} chars).",
        )
        self.assertIn("living-context-steward", text)
        self.assertIn("LIVING_CONTEXT.docx", text)
        self.assertIn("1. GUIDES", text)

    def test_skill_md_frontmatter_and_budget(self) -> None:
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        self.assertIn("name: living-context-steward", skill_md)
        self.assertIn("LIVING_CONTEXT.docx", skill_md)
        self.assertIn("description:", skill_md)
        self.assertLess(len(skill_md), 20000)
        refs = sorted((SKILL_DIR / "references").glob("*.md"))
        self.assertGreaterEqual(len(refs), 1)
        self.assertLessEqual(len(refs), 20)
        for ref in refs:
            self.assertIn(f"references/{ref.name}", skill_md)

    def test_script_is_100_percent_python_stdlib(self) -> None:
        tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"), filename=str(SCRIPT_PATH))
        stdlib = set(sys.stdlib_module_names)
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        non_stdlib = sorted(m for m in imported if m not in stdlib)
        self.assertEqual(non_stdlib, [], f"Non-stdlib imports detected: {non_stdlib}")

    def test_built_zip_hygiene_and_isolated_docx_relocation_execution(self) -> None:
        manifest = build_release.build_zip(REPO_ROOT)
        self.assertEqual(manifest["version"], "0.2.0")
        zip_path = REPO_ROOT / str(manifest["zip_path"])
        self.assertTrue(zip_path.is_file())

        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            self.assertIn("SKILL.md", names)
            self.assertIn("scripts/living_context_guard.py", names)
            ref_entries = [n for n in names if n.startswith("references/")]
            self.assertEqual(len(ref_entries), 4)
            for name in names:
                self.assertFalse(name.startswith("qa/"), f"QA leaked into ZIP: {name}")
                self.assertNotIn("__pycache__", name)
                self.assertFalse(name.endswith(".pyc"))

            with tempfile.TemporaryDirectory() as tmp:
                extract_dir = Path(tmp) / "extracted"
                zf.extractall(extract_dir)
                relocated_script = extract_dir / "scripts" / "living_context_guard.py"
                out_docx = Path(tmp) / "LIVING_CONTEXT.docx"
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        str(relocated_script),
                        "init",
                        "--owner",
                        "Relocation Test",
                        "--domain",
                        "Copilot 365 Sandbox",
                        "--today",
                        "2026-12-15",
                        "--out",
                        str(out_docx),
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                payload = json.loads(proc.stdout)
                self.assertEqual(payload["status"], "INITIALIZED")
                self.assertEqual(payload["output_format"], "docx")
                self.assertTrue(out_docx.is_file())


if __name__ == "__main__":
    unittest.main()
