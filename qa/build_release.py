#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Build clean, reproducible Copilot 365 runtime Skill ZIP for living-context-steward."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

VERSION = "0.2.0"
SKILL_NAME = "living-context-steward"
ZIP_FILENAME = f"{SKILL_NAME}-{VERSION}-copilot.zip"
FIXED_ZIP_TIME = (2026, 12, 15, 0, 0, 0)

ALLOWED_TOP_FILES = {"SKILL.md"}
ALLOWED_SUBDIRS = {"references", "scripts"}
FORBIDDEN_PARTS = {"__pycache__", ".git", ".DS_Store", "qa", "tests"}
FORBIDDEN_SUFFIXES = {".pyc", ".pyo", ".env"}


def collect_skill_files(skill_dir: Path) -> list[Path]:
    if not skill_dir.is_dir():
        raise FileNotFoundError(f"Skill directory not found: {skill_dir}")

    files: list[Path] = []
    for path in sorted(skill_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(skill_dir)
        if any(part in FORBIDDEN_PARTS for part in rel.parts):
            continue
        if path.suffix in FORBIDDEN_SUFFIXES:
            continue
        if len(rel.parts) == 1 and rel.name in ALLOWED_TOP_FILES:
            files.append(path)
        elif len(rel.parts) >= 2 and rel.parts[0] in ALLOWED_SUBDIRS:
            files.append(path)
    return files


def build_zip(repo_root: Path) -> dict[str, object]:
    skill_dir = repo_root / "skill" / SKILL_NAME
    out_dir = repo_root / "skill_zips"
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / ZIP_FILENAME

    # Remove stale older version zips so only current release bundle sits in skill_zips/
    for old_zip in out_dir.glob(f"{SKILL_NAME}-*-copilot.zip"):
        if old_zip.name != ZIP_FILENAME:
            old_zip.unlink()

    files = collect_skill_files(skill_dir)
    if not any(p.relative_to(skill_dir).as_posix() == "SKILL.md" for p in files):
        raise RuntimeError("SKILL.md missing from skill root.")

    entries: list[str] = []
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in files:
            arcname = file_path.relative_to(skill_dir).as_posix()
            info = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            data = file_path.read_bytes()
            zf.writestr(info, data)
            entries.append(arcname)

    zip_sha256 = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    sums_path = out_dir / "SHA256SUMS.txt"
    sums_path.write_text(f"{zip_sha256}  {ZIP_FILENAME}\n", encoding="utf-8")

    return {
        "version": VERSION,
        "zip_path": str(zip_path.relative_to(repo_root)),
        "sha256": zip_sha256,
        "byte_size": zip_path.stat().st_size,
        "file_count": len(entries),
        "entries": entries,
    }


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    result = build_zip(repo_root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
