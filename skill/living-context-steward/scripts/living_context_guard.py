#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic Tier-B Guard for LIVING_CONTEXT (.docx / .txt / .md) — 100% Python 3.11+ stdlib.

Provides:
- audit: Verify structure, Section-1 SHA-256 lock hash, expiry, weeding, bloat,
  superseded documents, placeholders, and pending 3-Strike Ratchet escalations.
- apply-close: Assemble an updated LIVING_CONTEXT (.docx/.txt/.md) modifying
  ONLY Sections 3 and 4 while enforcing a SHA-256 lock on Section 1 GUIDES
  (verified via full round-trip read for .docx) and rejecting smuggled headers.
- validate-diff: Independently verify that an updated file preserves Section 1
  unchanged, retains all 5 required sections, and has a valid expiry date.
- init: Generate a clean starter LIVING_CONTEXT (.docx/.txt/.md) with valid dates.
- convert: Convert a LIVING_CONTEXT file cleanly between .md/.txt and .docx.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

SCHEMA_VERSION = "2.0.0"
REQUIRED_SECTIONS = ("0", "1", "2", "3", "4")
MAX_DOCX_XML_BYTES = 5 * 1024 * 1024  # 5 MB safety cap against ZIP bombs

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_TAG = f"{{{W_NS}}}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
DOCX_FIXED_TIME = (2026, 12, 15, 0, 0, 0)

HEADING_RE = re.compile(r"^##\s+([0-4])\.(.*)$")
ANY_TOP_SECTION_RE = re.compile(r"^\s*##\s+(\d+)\.")
DOC_TITLE_RE = re.compile(r"^\s*#\s+LIVING_CONTEXT", re.IGNORECASE)
ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
PLACEHOLDER_RE = re.compile(
    r"\[(?:ระบุ[^\]]*|YYYY-MM-DD|เช่น[^\]]*|รอตรวจ[^\]]*|เวิร์ก[^\]]*|\.\.\.)\]"
)
MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
MD_INLINE_TOKEN_RE = re.compile(r"(\*\*[^*\n]+?\*\*|`[^`\n]+?`)")


class GuardError(Exception):
    """Structured failure with machine-readable error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class SectionSpan:
    number: str
    heading_line: str
    start_idx: int
    end_idx: int
    content: str


@dataclass(frozen=True)
class ParsedDocument:
    raw_text: str
    normalized_text: str
    wrapped_in_outer_code_fence: bool
    sections: dict[str, SectionSpan]
    section_order: list[str]
    duplicate_sections: list[str]
    missing_sections: list[str]


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _canonicalize_for_hash(text: str) -> str:
    """Normalize benign blank-line/divider drift so Section 1 hash is stable across .md <-> .docx saves."""
    norm = _normalize_newlines(text).replace("\u00a0", " ")
    cleaned_lines: list[str] = []
    for line in norm.splitlines():
        stripped = line.rstrip()
        if not stripped or stripped.strip() == "---":
            continue
        cleaned_lines.append(stripped)
    return "\n".join(cleaned_lines)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(_canonicalize_for_hash(text).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Pure-Stdlib .docx Reader & Writer (zipfile + xml.etree.ElementTree)
# ---------------------------------------------------------------------------


def is_docx_bytes(data: bytes) -> bool:
    if len(data) < 4 or not data.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            return "word/document.xml" in zf.namelist()
    except zipfile.BadZipFile:
        return False


def _read_zip_xml_bounded(zf: zipfile.ZipFile, member: str) -> ET.Element:
    try:
        info = zf.getinfo(member)
    except KeyError as exc:
        raise GuardError("ERR_INVALID_DOCX", f"Missing required OOXML member '{member}'.") from exc
    if info.file_size > MAX_DOCX_XML_BYTES:
        raise GuardError(
            "ERR_INVALID_DOCX",
            f"OOXML member '{member}' exceeds {MAX_DOCX_XML_BYTES} byte safety cap ({info.file_size} bytes).",
        )
    raw = zf.read(info)
    if len(raw) > MAX_DOCX_XML_BYTES:
        raise GuardError(
            "ERR_INVALID_DOCX",
            f"Decompressed OOXML member '{member}' exceeds {MAX_DOCX_XML_BYTES} byte safety cap.",
        )
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise GuardError("ERR_INVALID_DOCX", f"Malformed XML in '{member}': {exc}") from exc


def _parse_heading_level_from_name(name: str) -> int | None:
    cleaned = name.strip().lower()
    if cleaned == "title":
        return 1
    m = re.match(r"^heading\s*([1-6])$", cleaned)
    if m:
        return int(m.group(1))
    return None


def _build_style_heading_map(zf: zipfile.ZipFile) -> dict[str, int]:
    """Map Word styleId -> heading level (1..6) via styles.xml outlineLvl, name, and basedOn."""
    if "word/styles.xml" not in zf.namelist():
        return {}
    root = _read_zip_xml_bounded(zf, "word/styles.xml")
    direct_level: dict[str, int] = {}
    based_on: dict[str, str] = {}

    for style in root.findall(f"{W_TAG}style"):
        style_id = style.attrib.get(f"{W_TAG}styleId")
        if not style_id:
            continue

        # Check explicit outlineLvl inside pPr
        ppr = style.find(f"{W_TAG}pPr")
        if ppr is not None:
            ol = ppr.find(f"{W_TAG}outlineLvl")
            if ol is not None:
                val = ol.attrib.get(f"{W_TAG}val")
                if val is not None and val.isdigit():
                    lvl = int(val) + 1
                    if 1 <= lvl <= 6:
                        direct_level[style_id] = lvl

        if style_id not in direct_level:
            name_el = style.find(f"{W_TAG}name")
            if name_el is not None:
                lvl = _parse_heading_level_from_name(name_el.attrib.get(f"{W_TAG}val", ""))
                if lvl is not None:
                    direct_level[style_id] = lvl

        if style_id not in direct_level:
            lvl = _parse_heading_level_from_name(style_id)
            if lvl is not None:
                direct_level[style_id] = lvl

        bo_el = style.find(f"{W_TAG}basedOn")
        if bo_el is not None:
            parent_id = bo_el.attrib.get(f"{W_TAG}val")
            if parent_id:
                based_on[style_id] = parent_id

    resolved: dict[str, int] = dict(direct_level)
    for style_id in list(based_on.keys()):
        if style_id in resolved:
            continue
        cur = style_id
        seen: set[str] = set()
        while cur in based_on and cur not in seen:
            seen.add(cur)
            cur = based_on[cur]
            if cur in direct_level:
                resolved[style_id] = direct_level[cur]
                break
    return resolved


def _is_run_bold(run_el: ET.Element) -> bool:
    rpr = run_el.find(f"{W_TAG}rPr")
    if rpr is None:
        return False
    b_el = rpr.find(f"{W_TAG}b")
    if b_el is None:
        return False
    val = b_el.attrib.get(f"{W_TAG}val", "true").strip().lower()
    return val not in {"0", "false", "off", "none"}


def _is_run_code(run_el: ET.Element) -> bool:
    rpr = run_el.find(f"{W_TAG}rPr")
    if rpr is None:
        return False
    rfonts = rpr.find(f"{W_TAG}rFonts")
    if rfonts is None:
        return False
    for attr in (f"{W_TAG}ascii", f"{W_TAG}hAnsi", f"{W_TAG}cs"):
        font = rfonts.attrib.get(attr, "").lower()
        if any(mono in font for mono in ("consolas", "courier", "mono")):
            return True
    return False


def _collect_paragraph_segments(elem: ET.Element) -> list[tuple[str, bool, bool]]:
    """Collect (text, is_bold, is_code) segments from a paragraph while skipping <w:del>."""
    segments: list[tuple[str, bool, bool]] = []

    def walk(node: ET.Element) -> None:
        tag = node.tag
        # Skip deleted Track Changes text, field instructions, and paragraph properties
        if tag in {
            f"{W_TAG}del",
            f"{W_TAG}delText",
            f"{W_TAG}instrText",
            f"{W_TAG}fldChar",
            f"{W_TAG}pPr",
            f"{W_TAG}bookmarkStart",
            f"{W_TAG}bookmarkEnd",
            f"{W_TAG}commentRangeStart",
            f"{W_TAG}commentRangeEnd",
            f"{W_TAG}proofErr",
        }:
            return
        if tag == f"{W_TAG}r":
            bold = _is_run_bold(node)
            code = _is_run_code(node)
            buf: list[str] = []
            for child in node:
                ctag = child.tag
                if ctag == f"{W_TAG}t":
                    if child.text:
                        buf.append(child.text)
                elif ctag == f"{W_TAG}tab":
                    buf.append("\t")
                elif ctag in {f"{W_TAG}br", f"{W_TAG}cr"}:
                    buf.append("\n")
                elif ctag == f"{W_TAG}noBreakHyphen":
                    buf.append("-")
            if buf:
                segments.append(("".join(buf), bold, code))
            return
        for child in node:
            walk(child)

    walk(elem)
    return segments


def _render_segments_to_text(segments: list[tuple[str, bool, bool]], preserve_inline_md: bool) -> str:
    if not segments:
        return ""
    if not preserve_inline_md:
        raw = "".join(text for text, _, _ in segments)
        return raw.replace("\u00a0", " ")

    # Merge adjacent runs sharing identical (bold, code) style to survive Word run splitting
    merged: list[tuple[str, bool, bool]] = []
    for text, bold, code in segments:
        clean = text.replace("\u00a0", " ")
        if not clean:
            continue
        if merged and merged[-1][1] == bold and merged[-1][2] == code:
            merged[-1] = (merged[-1][0] + clean, bold, code)
        else:
            merged.append((clean, bold, code))

    out: list[str] = []
    for text, bold, code in merged:
        if not text.strip():
            out.append(text)
            continue
        lead_ws = text[: len(text) - len(text.lstrip())]
        trail_ws = text[len(text.rstrip()) :]
        core = text.strip()
        if code and "`" not in core:
            out.append(f"{lead_ws}`{core}`{trail_ws}")
        elif bold and "**" not in core and "\n" not in core:
            out.append(f"{lead_ws}**{core}**{trail_ws}")
        else:
            out.append(text)
    return "".join(out)


def _normalize_checkbox_glyphs(text: str) -> str:
    text = re.sub(r"^[☑✓✔]\s*", "[x] ", text)
    text = re.sub(r"^[☐□]\s*", "[ ] ", text)
    text = re.sub(r"^([-*]\s+)[☑✓✔]\s*", r"\1[x] ", text)
    text = re.sub(r"^([-*]\s+)[☐□]\s*", r"\1[ ] ", text)
    return text


def _paragraph_heading_level(p_el: ET.Element, style_map: dict[str, int]) -> int | None:
    ppr = p_el.find(f"{W_TAG}pPr")
    if ppr is None:
        return None
    ol = ppr.find(f"{W_TAG}outlineLvl")
    if ol is not None:
        val = ol.attrib.get(f"{W_TAG}val")
        if val is not None and val.isdigit():
            lvl = int(val) + 1
            if 1 <= lvl <= 6:
                return lvl
    pstyle = ppr.find(f"{W_TAG}pStyle")
    if pstyle is not None:
        sid = pstyle.attrib.get(f"{W_TAG}val", "")
        if sid in style_map:
            return style_map[sid]
        lvl = _parse_heading_level_from_name(sid)
        if lvl is not None:
            return lvl
    return None


def _paragraph_list_level(p_el: ET.Element) -> int | None:
    ppr = p_el.find(f"{W_TAG}pPr")
    if ppr is None:
        return None
    numpr = ppr.find(f"{W_TAG}numPr")
    if numpr is None:
        return None
    ilvl = numpr.find(f"{W_TAG}ilvl")
    if ilvl is not None and ilvl.attrib.get(f"{W_TAG}val", "").isdigit():
        return int(ilvl.attrib[f"{W_TAG}val"])
    return 0


def _extract_table_markdown(tbl_el: ET.Element) -> list[str]:
    rows: list[list[str]] = []
    for tr in tbl_el.findall(f"{W_TAG}tr"):
        cells: list[str] = []
        for tc in tr.findall(f"{W_TAG}tc"):
            p_texts: list[str] = []
            for p in tc.findall(f"{W_TAG}p"):
                segs = _collect_paragraph_segments(p)
                t = _render_segments_to_text(segs, preserve_inline_md=True).strip()
                if t:
                    p_texts.append(t)
            joined = " ".join(p_texts).replace("\n", " ").strip()
            cells.append(joined.replace("|", "\\|"))
        if cells:
            rows.append(cells)

    if not rows:
        return []
    col_count = max(len(r) for r in rows)
    normalized_rows = [r + [""] * (col_count - len(r)) for r in rows]

    out = [f"| {' | '.join(normalized_rows[0])} |"]
    if len(normalized_rows) == 1 or not all(
        re.match(r"^:?-{2,}:?$", c.strip()) for c in normalized_rows[1] if c.strip()
    ):
        out.append("| " + " | ".join(":---" for _ in range(col_count)) + " |")
    for row in normalized_rows[1:]:
        out.append(f"| {' | '.join(row)} |")
    return out


def docx_to_markdown(data: bytes) -> str:
    """Convert a Word .docx payload into canonical Markdown using 100% Python stdlib."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data), "r")
    except zipfile.BadZipFile as exc:
        raise GuardError("ERR_INVALID_DOCX", f"Invalid .docx ZIP container: {exc}") from exc

    with zf:
        style_map = _build_style_heading_map(zf)
        doc_root = _read_zip_xml_bounded(zf, "word/document.xml")

    body = doc_root.find(f"{W_TAG}body")
    if body is None:
        raise GuardError("ERR_INVALID_DOCX", "word/document.xml is missing <w:body>.")

    lines: list[str] = []
    for child in body:
        if child.tag == f"{W_TAG}p":
            heading_lvl = _paragraph_heading_level(child, style_map)
            list_lvl = _paragraph_list_level(child)
            segs = _collect_paragraph_segments(child)
            text = _render_segments_to_text(segs, preserve_inline_md=(heading_lvl is None))
            text = text.rstrip()

            if not text.strip():
                if lines and lines[-1] != "":
                    lines.append("")
                continue

            if heading_lvl is not None:
                clean_h = text.strip()
                if not MD_HEADING_RE.match(clean_h):
                    clean_h = f"{'#' * heading_lvl} {clean_h}"
                if lines and lines[-1] != "":
                    lines.append("")
                lines.append(clean_h)
                lines.append("")
                continue

            # Check blockquote style
            ppr = child.find(f"{W_TAG}pPr")
            pstyle_id = ""
            if ppr is not None:
                ps = ppr.find(f"{W_TAG}pStyle")
                if ps is not None:
                    pstyle_id = ps.attrib.get(f"{W_TAG}val", "").lower()

            clean_line = _normalize_checkbox_glyphs(text.strip())
            if pstyle_id in {"blockquote", "quote"} and not clean_line.startswith(">"):
                clean_line = f"> {clean_line}"
            elif list_lvl is not None and not re.match(r"^([-*]|\d+\.)\s+", clean_line):
                indent = "  " * min(list_lvl, 3)
                clean_line = f"{indent}- {clean_line}"
            else:
                # Preserve leading spaces on indented markdown bullets
                leading = text[: len(text) - len(text.lstrip(" "))]
                clean_line = leading + clean_line

            lines.append(clean_line)

        elif child.tag == f"{W_TAG}tbl":
            tbl_lines = _extract_table_markdown(child)
            if tbl_lines:
                if lines and lines[-1] != "":
                    lines.append("")
                lines.extend(tbl_lines)
                lines.append("")

    return "\n".join(lines).strip() + "\n"


def _xml_runs_for_inline_md(text: str, *, bold_all: bool = False) -> str:
    """Render plain text with **bold** and `code` tokens into OOXML <w:r> elements."""
    if bold_all:
        escaped = xml_escape(text)
        return (
            f'<w:r><w:rPr><w:b/></w:rPr>'
            f'<w:t xml:space="preserve">{escaped}</w:t></w:r>'
        )

    parts = MD_INLINE_TOKEN_RE.split(text)
    runs: list[str] = []
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            inner = xml_escape(part[2:-2])
            runs.append(
                f'<w:r><w:rPr><w:b/></w:rPr>'
                f'<w:t xml:space="preserve">{inner}</w:t></w:r>'
            )
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            inner = xml_escape(part[1:-1])
            runs.append(
                '<w:r><w:rPr>'
                '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Leelawadee UI"/>'
                '<w:shd w:val="clear" w:color="auto" w:fill="F1F5F9"/>'
                f'</w:rPr><w:t xml:space="preserve">{inner}</w:t></w:r>'
            )
        else:
            inner = xml_escape(part)
            runs.append(f'<w:r><w:t xml:space="preserve">{inner}</w:t></w:r>')
    return "".join(runs) or '<w:r><w:t xml:space="preserve"></w:t></w:r>'


def _split_md_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    cells: list[str] = []
    buf: list[str] = []
    escaped = False
    for ch in stripped:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "|":
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if escaped:
        buf.append("\\")
    cells.append("".join(buf).strip())
    return cells


def _is_md_table_separator(line: str) -> bool:
    cells = _split_md_table_row(line)
    return bool(cells) and all(bool(re.match(r"^:?-{2,}:?$", c.strip())) for c in cells)


def _render_word_table_xml(table_lines: list[str]) -> str:
    parsed_rows: list[list[str]] = []
    for idx, line in enumerate(table_lines):
        if idx == 1 and _is_md_table_separator(line):
            continue
        parsed_rows.append(_split_md_table_row(line))
    if not parsed_rows:
        return ""
    col_count = max(len(r) for r in parsed_rows)
    col_width = max(1200, int(9360 / max(col_count, 1)))

    grid_cols = "".join(f'<w:gridCol w:w="{col_width}"/>' for _ in range(col_count))
    tr_xml: list[str] = []
    for r_idx, row in enumerate(parsed_rows):
        padded = row + [""] * (col_count - len(row))
        is_header = r_idx == 0
        tcs: list[str] = []
        for cell in padded:
            shd = '<w:shd w:val="clear" w:color="auto" w:fill="E8EEF5"/>' if is_header else ""
            runs = _xml_runs_for_inline_md(cell, bold_all=is_header)
            tcs.append(
                "<w:tc>"
                f'<w:tcPr><w:tcW w:w="{col_width}" w:type="dxa"/>{shd}'
                '<w:tcMar><w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/>'
                '<w:left w:w="110" w:type="dxa"/><w:right w:w="110" w:type="dxa"/></w:tcMar>'
                "</w:tcPr>"
                f"<w:p><w:pPr><w:spacing w:before=\"20\" w:after=\"20\"/></w:pPr>{runs}</w:p>"
                "</w:tc>"
            )
        hdr_tag = "<w:trPr><w:tblHeader/></w:trPr>" if is_header else ""
        tr_xml.append(f"<w:tr>{hdr_tag}{''.join(tcs)}</w:tr>")

    return (
        "<w:tbl>"
        "<w:tblPr>"
        '<w:tblW w:w="9360" w:type="dxa"/>'
        "<w:tblBorders>"
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        "</w:tblBorders>"
        "</w:tblPr>"
        f"<w:tblGrid>{grid_cols}</w:tblGrid>"
        f"{''.join(tr_xml)}"
        "</w:tbl>"
    )


def markdown_to_docx(md_text: str) -> bytes:
    """Render LIVING_CONTEXT Markdown into a valid, clean OOXML .docx using 100% Python stdlib."""
    lines = _normalize_newlines(md_text).splitlines()
    body_blocks: list[str] = []
    idx = 0

    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()

        if not stripped:
            idx += 1
            continue

        if stripped == "---":
            body_blocks.append(
                "<w:p><w:pPr>"
                '<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="CBD5E1"/></w:pBdr>'
                '<w:spacing w:before="80" w:after="120"/>'
                "</w:pPr></w:p>"
            )
            idx += 1
            continue

        # Markdown pipe table block
        if stripped.startswith("|") and stripped.endswith("|"):
            tbl_lines: list[str] = []
            while idx < len(lines):
                s = lines[idx].strip()
                if s.startswith("|") and s.endswith("|"):
                    tbl_lines.append(lines[idx])
                    idx += 1
                else:
                    break
            tbl_xml = _render_word_table_xml(tbl_lines)
            if tbl_xml:
                body_blocks.append(tbl_xml)
            continue

        # Headings (# .. ######)
        hm = MD_HEADING_RE.match(stripped)
        if hm:
            lvl = min(len(hm.group(1)), 3)
            style_id = f"Heading{lvl}"
            runs = _xml_runs_for_inline_md(hm.group(2).strip(), bold_all=False)
            body_blocks.append(
                f'<w:p><w:pPr><w:pStyle w:val="{style_id}"/></w:pPr>{runs}</w:p>'
            )
            idx += 1
            continue

        # Blockquote (> ...)
        if stripped.startswith(">"):
            q_text = stripped.lstrip(">").strip()
            runs = _xml_runs_for_inline_md(q_text)
            body_blocks.append(
                '<w:p><w:pPr><w:pStyle w:val="BlockQuote"/></w:pPr>' f"{runs}</w:p>"
            )
            idx += 1
            continue

        # Bullet or indented bullet
        bm = re.match(r"^(\s*)([-*]\s+.*)$", line)
        if bm:
            indent_spaces = len(bm.group(1))
            indent_twips = 240 + min(indent_spaces // 2, 3) * 300
            runs = _xml_runs_for_inline_md(line.rstrip())
            body_blocks.append(
                "<w:p><w:pPr>"
                f'<w:ind w:left="{indent_twips}"/>'
                '<w:spacing w:before="20" w:after="40"/>'
                f"</w:pPr>{runs}</w:p>"
            )
            idx += 1
            continue

        # Normal paragraph
        runs = _xml_runs_for_inline_md(line.rstrip())
        body_blocks.append(
            '<w:p><w:pPr><w:spacing w:before="40" w:after="60"/></w:pPr>' f"{runs}</w:p>"
        )
        idx += 1

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}">'
        "<w:body>"
        f"{''.join(body_blocks)}"
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080" '
        'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>'
        "</w:body></w:document>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{W_NS}">'
        "<w:docDefaults><w:rPrDefault><w:rPr>"
        '<w:rFonts w:ascii="Leelawadee UI" w:hAnsi="Leelawadee UI" w:cs="Leelawadee UI"/>'
        '<w:sz w:val="21"/><w:szCs w:val="21"/><w:color w:val="1E293B"/>'
        "</w:rPr></w:rPrDefault></w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/>'
        '<w:pPr><w:spacing w:after="60" w:line="276" w:lineRule="auto"/></w:pPr>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading1">'
        '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:keepNext/><w:spacing w:before="120" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr>'
        '<w:rPr><w:b/><w:color w:val="0F172A"/><w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading2">'
        '<w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:keepNext/><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr>'
        '<w:rPr><w:b/><w:color w:val="1E3A5F"/><w:sz w:val="26"/><w:szCs w:val="26"/></w:rPr>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading3">'
        '<w:name w:val="heading 3"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:keepNext/><w:spacing w:before="140" w:after="60"/><w:outlineLvl w:val="2"/></w:pPr>'
        '<w:rPr><w:b/><w:color w:val="334155"/><w:sz w:val="23"/><w:szCs w:val="23"/></w:rPr>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="BlockQuote">'
        '<w:name w:val="Quote"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:ind w:left="360"/>'
        '<w:pBdr><w:left w:val="single" w:sz="18" w:space="8" w:color="D97706"/></w:pBdr>'
        '<w:shd w:val="clear" w:color="auto" w:fill="FAF9F5"/>'
        '<w:spacing w:before="60" w:after="60"/></w:pPr>'
        "</w:style>"
        "</w:styles>"
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        "</Types>"
    )

    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )

    doc_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in (
            ("[Content_Types].xml", content_types_xml),
            ("_rels/.rels", root_rels_xml),
            ("word/_rels/document.xml.rels", doc_rels_xml),
            ("word/styles.xml", styles_xml),
            ("word/document.xml", document_xml),
        ):
            info = zipfile.ZipInfo(filename=name, date_time=DOCX_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, content.encode("utf-8"))
    return buf.getvalue()


def load_document_text(path: Path) -> tuple[str, str]:
    """Load LIVING_CONTEXT from .docx, .txt, or .md. Returns (markdown_text, format_tag)."""
    raw_bytes = path.read_bytes()
    if path.suffix.lower() == ".docx" or is_docx_bytes(raw_bytes):
        return docx_to_markdown(raw_bytes), "docx"
    try:
        return raw_bytes.decode("utf-8"), path.suffix.lower().lstrip(".") or "text"
    except UnicodeDecodeError as exc:
        raise GuardError("ERR_INVALID_ENCODING", f"Could not decode '{path}' as UTF-8: {exc}") from exc


def save_document_text(path: Path, md_text: str) -> str:
    """Write LIVING_CONTEXT to .docx, .txt, or .md based on target suffix. Returns output format."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".docx":
        path.write_bytes(markdown_to_docx(md_text))
        return "docx"
    path.write_text(md_text, encoding="utf-8")
    return path.suffix.lower().lstrip(".") or "text"


# ---------------------------------------------------------------------------
# Core Document Parser & Deterministic Guard Engine
# ---------------------------------------------------------------------------


def _unwrap_outer_fence(text: str) -> tuple[str, bool]:
    stripped = text.strip()
    lines = stripped.split("\n")
    if len(lines) >= 3 and lines[0].startswith("```") and lines[-1].strip() == "```":
        inner = "\n".join(lines[1:-1])
        if "## 1." in inner and "## 3." in inner:
            return inner + "\n", True
    return text, False


def parse_document(raw_text: str) -> ParsedDocument:
    """Parse LIVING_CONTEXT Markdown into indexed Section 0..4 spans."""
    norm = _normalize_newlines(raw_text)
    work_text, wrapped = _unwrap_outer_fence(norm)

    matches: list[tuple[str, str, int]] = []
    in_fence = False
    offset = 0
    for line in work_text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
        elif not in_fence:
            m = HEADING_RE.match(stripped)
            if m:
                matches.append((m.group(1), line.rstrip("\n"), offset))
        offset += len(line)

    sections: dict[str, SectionSpan] = {}
    order: list[str] = []
    duplicates: list[str] = []

    for idx, (sec_num, heading_line, start_idx) in enumerate(matches):
        end_idx = matches[idx + 1][2] if idx + 1 < len(matches) else len(work_text)
        order.append(sec_num)
        if sec_num in sections:
            duplicates.append(sec_num)
            continue
        sections[sec_num] = SectionSpan(
            number=sec_num,
            heading_line=heading_line,
            start_idx=start_idx,
            end_idx=end_idx,
            content=work_text[start_idx:end_idx],
        )

    missing = [num for num in REQUIRED_SECTIONS if num not in sections]
    return ParsedDocument(
        raw_text=raw_text,
        normalized_text=work_text,
        wrapped_in_outer_code_fence=wrapped,
        sections=sections,
        section_order=order,
        duplicate_sections=duplicates,
        missing_sections=missing,
    )


def _parse_iso_date(date_str: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(date_str)
    except ValueError:
        return None


def _resolve_today(today_arg: str | None) -> dt.date:
    if not today_arg:
        return dt.date.today()
    parsed = _parse_iso_date(today_arg)
    if parsed is None:
        raise GuardError("ERR_INVALID_DATE", f"Invalid --today date '{today_arg}'; expected YYYY-MM-DD.")
    return parsed


def _extract_date_from_matching_line(section_text: str, keywords: tuple[str, ...]) -> tuple[str | None, bool]:
    """Return (iso_date_str_or_none, has_invalid_date_token) across all matching lines."""
    invalid_candidate: str | None = None
    for line in section_text.splitlines():
        lowered = line.lower()
        if any(kw.lower() in lowered for kw in keywords):
            m = ISO_DATE_RE.search(line)
            if m:
                candidate = m.group(1)
                if _parse_iso_date(candidate) is not None:
                    return candidate, False
                invalid_candidate = candidate
    if invalid_candidate is not None:
        return invalid_candidate, True
    return None, False


def _extract_superseded_docs(section_0_text: str) -> list[str]:
    items: list[str] = []
    collecting = False
    for line in section_0_text.splitlines():
        stripped = line.strip()
        if "superseded" in stripped.lower() or "เอกสารที่ถูกยกเลิก" in stripped:
            collecting = True
            continue
        if collecting:
            if stripped.startswith("- **") or stripped.startswith("## ") or stripped == "---":
                break
            if stripped.startswith("- ") or stripped.startswith("* "):
                body = stripped[2:].strip()
                if "[ระบุ" not in body and body:
                    items.append(body)
    return items


def _extract_working_memory_summary(section_3_text: str) -> dict[str, Any]:
    mission: str | None = None
    completed_count = 0
    open_blockers: list[str] = []

    for line in section_3_text.splitlines():
        stripped = line.strip()
        if "ภารกิจปัจจุบัน" in stripped or "current mission" in stripped.lower():
            parts = stripped.split(":", 1)
            if len(parts) == 2:
                val = parts[1].strip().lstrip("*").strip()
                if val and "[ระบุ" not in val:
                    mission = val
        elif re.match(r"^[-*]\s+\[[xX]\]\s+", stripped):
            item = re.sub(r"^[-*]\s+\[[xX]\]\s+", "", stripped).strip()
            if "[ระบุ" not in item:
                completed_count += 1
        elif re.match(r"^[-*]\s+\[\s\]\s+", stripped):
            item = re.sub(r"^[-*]\s+\[\s\]\s+", "", stripped).strip()
            if "[ระบุ" not in item:
                open_blockers.append(item)

    return {
        "mission": mission,
        "completed_count": completed_count,
        "open_blockers": open_blockers,
    }


def _extract_strike_3_items(section_4_text: str) -> list[str]:
    pending: list[str] = []
    for line in section_4_text.splitlines():
        stripped = line.strip()
        lowered = stripped.lower()
        if ("พบซ้ำ 3 ครั้ง" in stripped or "strike 3" in lowered) and (
            stripped.startswith("-") or stripped.startswith("*")
        ):
            if "[ระบุ" in stripped:
                continue
            if any(done in lowered for done in ("[done]", "[x]", "เสร็จแล้ว", "ปิดแล้ว", "resolved")):
                continue
            pending.append(stripped.lstrip("-* ").strip())
    return pending


def audit_document(
    raw_text: str,
    today: dt.date,
    max_lines: int = 250,
    max_chars: int = 18000,
    input_format: str = "md",
) -> dict[str, Any]:
    """Run deterministic audit across structure, lifecycle, bloat, and ratchet state."""
    parsed = parse_document(raw_text)
    warnings: list[dict[str, str]] = []

    if parsed.missing_sections:
        warnings.append(
            {
                "code": "MISSING_REQUIRED_SECTIONS",
                "message": f"Missing required sections: {', '.join(parsed.missing_sections)}",
            }
        )
    if parsed.duplicate_sections:
        warnings.append(
            {
                "code": "DUPLICATE_SECTION_HEADING",
                "message": f"Duplicate top-level section headings: {', '.join(parsed.duplicate_sections)}",
            }
        )
    if parsed.wrapped_in_outer_code_fence:
        warnings.append(
            {
                "code": "OUTER_CODE_FENCE_WRAPPED",
                "message": "Document is wrapped in an outer triple-backtick code fence; unwrap for cleaner diffs.",
            }
        )

    sec0 = parsed.sections["0"].content if "0" in parsed.sections else ""
    sec1 = parsed.sections["1"].content if "1" in parsed.sections else ""
    sec2 = parsed.sections["2"].content if "2" in parsed.sections else ""
    sec3 = parsed.sections["3"].content if "3" in parsed.sections else ""
    sec4 = parsed.sections["4"].content if "4" in parsed.sections else ""

    section_1_sha256 = _sha256_text(sec1) if sec1 else None
    section_2_sha256 = _sha256_text(sec2) if sec2 else None

    weeding_date_str, weeding_invalid = _extract_date_from_matching_line(
        sec0, ("Monthly Weeding", "รอบทบทวน")
    )
    weeding_overdue = False
    if weeding_invalid:
        warnings.append(
            {
                "code": "INVALID_WEEDING_DATE",
                "message": f"Monthly Weeding Schedule has invalid date '{weeding_date_str}'.",
            }
        )
    elif weeding_date_str:
        weeding_dt = _parse_iso_date(weeding_date_str)
        if weeding_dt is not None and weeding_dt < today:
            weeding_overdue = True
            warnings.append(
                {
                    "code": "WEEDING_OVERDUE",
                    "message": f"Monthly Weeding Schedule ({weeding_date_str}) is overdue as of {today.isoformat()}.",
                }
            )

    expiry_date_str, expiry_invalid = _extract_date_from_matching_line(
        sec3, ("Checkpoint Expiration", "วันหมดอายุ")
    )
    wm_expired = False
    if expiry_invalid:
        warnings.append(
            {
                "code": "INVALID_EXPIRY_DATE",
                "message": f"Checkpoint Expiration has invalid date '{expiry_date_str}'.",
            }
        )
    elif expiry_date_str:
        expiry_dt = _parse_iso_date(expiry_date_str)
        if expiry_dt is not None and expiry_dt < today:
            wm_expired = True
            warnings.append(
                {
                    "code": "EXPIRED_WORKING_MEMORY",
                    "message": f"Section 3 Working Memory expired on {expiry_date_str} (today: {today.isoformat()}). Summarize to Section 4 and clear stale state.",
                }
            )
    elif sec3:
        warnings.append(
            {
                "code": "MISSING_EXPIRY_DATE",
                "message": "Section 3 Working Memory has no concrete YYYY-MM-DD Checkpoint Expiration date.",
            }
        )

    superseded_docs = _extract_superseded_docs(sec0)
    if superseded_docs:
        warnings.append(
            {
                "code": "SUPERSEDED_DOCS_ACTIVE",
                "message": f"{len(superseded_docs)} superseded document(s) must NOT be cited.",
            }
        )

    strike_3_items = _extract_strike_3_items(sec4)
    if strike_3_items:
        warnings.append(
            {
                "code": "STRIKE_3_ESCALATION_PENDING",
                "message": f"{len(strike_3_items)} recurring issue(s) reached Strike 3 and require a hard checklist/script/tool gate.",
            }
        )

    placeholders = PLACEHOLDER_RE.findall(parsed.normalized_text)
    if placeholders:
        warnings.append(
            {
                "code": "UNFILLED_PLACEHOLDERS",
                "message": f"{len(placeholders)} unfilled template placeholder(s) remain.",
            }
        )

    line_count = len(parsed.normalized_text.splitlines())
    char_count = len(parsed.normalized_text)
    bloat_warning = line_count > max_lines or char_count > max_chars
    if bloat_warning:
        warnings.append(
            {
                "code": "BLOAT_WARNING",
                "message": f"File size ({line_count} lines, {char_count} chars) exceeds budget ({max_lines} lines / {max_chars} chars). Run Monthly Pruning.",
            }
        )

    wm_summary = _extract_working_memory_summary(sec3)
    structure_valid = (
        not parsed.missing_sections
        and not parsed.duplicate_sections
        and parsed.section_order == list(REQUIRED_SECTIONS)
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "input_format": input_format,
        "today": today.isoformat(),
        "structure": {
            "valid": structure_valid,
            "section_order": parsed.section_order,
            "missing_sections": parsed.missing_sections,
            "duplicate_sections": parsed.duplicate_sections,
            "wrapped_in_outer_code_fence": parsed.wrapped_in_outer_code_fence,
        },
        "locks": {
            "section_1_sha256": section_1_sha256,
            "section_2_sha256": section_2_sha256,
        },
        "lifecycle": {
            "monthly_weeding_date": weeding_date_str,
            "weeding_overdue": weeding_overdue,
            "superseded_docs": superseded_docs,
        },
        "working_memory": {
            "mission": wm_summary["mission"],
            "completed_count": wm_summary["completed_count"],
            "open_blockers": wm_summary["open_blockers"],
            "checkpoint_expiration": expiry_date_str,
            "expired": wm_expired,
        },
        "ratchet": {
            "strike_3_pending": strike_3_items,
        },
        "placeholders": {
            "unfilled_count": len(placeholders),
            "samples": placeholders[:8],
        },
        "size_budget": {
            "line_count": line_count,
            "char_count": char_count,
            "max_lines": max_lines,
            "max_chars": max_chars,
            "bloat_warning": bloat_warning,
        },
        "warnings": warnings,
    }


def _reject_smuggling(payload: str, field_name: str, allow_leading_section_3: bool = False) -> str:
    """Block any attempt to inject top-level section headings into Section 3/4 payloads."""
    norm = _normalize_newlines(payload)
    lines = norm.splitlines()
    start_check = 0
    if allow_leading_section_3 and lines and re.match(r"^\s*##\s+3\.", lines[0]):
        start_check = 1

    for idx, line in enumerate(lines[start_check:], start=start_check + 1):
        if ANY_TOP_SECTION_RE.match(line) or DOC_TITLE_RE.match(line):
            raise GuardError(
                "ERR_SECTION_SMUGGLING_DETECTED",
                f"Rejected smuggled top-level heading in {field_name} at line {idx}: '{line.strip()}'",
            )
    if allow_leading_section_3 and start_check == 1:
        return "\n".join(lines[1:]).strip()
    return norm.strip()


def _escape_md_cell(value: str) -> str:
    cleaned = _normalize_newlines(value).replace("\n", " ").strip()
    return cleaned.replace("|", "\\|")


def _build_section_3_body(
    mission: str,
    framing: str,
    completed: list[str],
    blockers: list[str],
    expires: str,
) -> str:
    if _parse_iso_date(expires) is None:
        raise GuardError("ERR_INVALID_DATE", f"Invalid --expires date '{expires}'; expected YYYY-MM-DD.")
    _reject_smuggling(mission, "--mission")
    _reject_smuggling(framing, "--framing")
    for item in completed:
        _reject_smuggling(item, "--completed")
    for item in blockers:
        _reject_smuggling(item, "--blocker")

    completed_lines = (
        [f"  - [x] {item.strip()}" for item in completed if item.strip()]
        if completed
        else ["  - [x] (ยังไม่มีรายการเสร็จสิ้นในกะนี้)"]
    )
    blocker_lines = (
        [f"  - [ ] {item.strip()}" for item in blockers if item.strip()]
        if blockers
        else ["  - [ ] (ไม่มีจุดติดขัดค้างอยู่)"]
    )
    parts = [
        "*(เก็บสถานะชั่วคราวของงานที่กำลังทำอยู่ — **ต้องตั้งวันหมดอายุเสมอ** เพื่อกันบริบทเก่ามาหลอก AI)*",
        "",
        f"- **ภารกิจปัจจุบัน:** {mission.strip()}",
        f"- **สมมติฐานเบื้องต้นของมนุษย์ (Human Framing):** {framing.strip()}",
        "- **สิ่งที่ทำสำเร็จแล้ว (Completed Steps):**",
        *completed_lines,
        "- **สิ่งที่ค้างอยู่ / จุดติดขัด (Open Blockers):**",
        *blocker_lines,
        f"- **วันหมดอายุของสมุดเวรชุดนี้ (Checkpoint Expiration):** `{expires}` *(เมื่อจบงานหรือเลยกำหนด ให้สรุปบทเรียนลงส่วนที่ 4 แล้วล้างข้อความในส่วนที่ 3 ทิ้งทันที)*",
    ]
    return "\n".join(parts)


def _update_section_4(
    section_4_text: str,
    outcome_rows: list[dict[str, str]],
    ratchet_strike1: list[str],
    ratchet_strike3: list[str],
) -> str:
    updated = section_4_text

    if outcome_rows:
        for row in outcome_rows:
            for key in ("date", "action", "result", "gate"):
                _reject_smuggling(str(row.get(key, "")), f"outcome.{key}")
            if _parse_iso_date(row["date"]) is None:
                raise GuardError("ERR_INVALID_DATE", f"Invalid outcome date '{row['date']}'; expected YYYY-MM-DD.")

        lines = updated.splitlines()
        sub42_idx = len(lines)
        for idx, line in enumerate(lines):
            if re.match(r"^###\s+4\.2\b", line.strip()):
                sub42_idx = idx
                break

        last_table_idx = -1
        placeholder_row_idx = -1
        for idx in range(sub42_idx):
            stripped = lines[idx].strip()
            if stripped.startswith("|") and stripped.endswith("|"):
                last_table_idx = idx
                if "[YYYY-MM-DD]" in stripped and "[เช่น" in stripped:
                    placeholder_row_idx = idx

        rendered_rows = [
            f"| `{row['date']}` | {_escape_md_cell(row['action'])} | {_escape_md_cell(row['result'])} | {_escape_md_cell(row['gate'])} |"
            for row in outcome_rows
        ]

        if placeholder_row_idx != -1:
            lines[placeholder_row_idx : placeholder_row_idx + 1] = rendered_rows
        elif last_table_idx != -1:
            lines[last_table_idx + 1 : last_table_idx + 1] = rendered_rows
        else:
            table_block = [
                "",
                "| วันที่ | สิ่งที่ AI แนะนำ / สิ่งที่ทีมลองทำ | ผลลัพธ์จริงในโลกกายภาพ (Work / Fail & Why) | สถานะการคัดกรอง (Peer Gate) |",
                "| :--- | :--- | :--- | :--- |",
                *rendered_rows,
                "",
            ]
            lines[sub42_idx:sub42_idx] = table_block
        updated = "\n".join(lines) + "\n"

    ratchet_additions: list[str] = []
    for item in ratchet_strike1:
        clean = _reject_smuggling(item, "--ratchet-strike1")
        if clean:
            ratchet_additions.append(f"- **พบซ้ำ 1 ครั้ง (ลง Guides — Proposal):** {clean}")
    for item in ratchet_strike3:
        clean = _reject_smuggling(item, "--ratchet-strike3")
        if clean:
            ratchet_additions.append(f"- **พบซ้ำ 3 ครั้ง (ต้องสร้างเกราะแข็ง):** {clean}")

    if ratchet_additions:
        updated = updated.rstrip() + "\n" + "\n".join(ratchet_additions) + "\n"

    return updated


def validate_diff(old_text: str, new_text: str, today: dt.date) -> dict[str, Any]:
    """Independently verify Section 1 immutability and structural integrity."""
    old_audit = audit_document(old_text, today=today)
    new_audit = audit_document(new_text, today=today)

    old_s1 = old_audit["locks"]["section_1_sha256"]
    new_s1 = new_audit["locks"]["section_1_sha256"]
    section_1_unchanged = bool(old_s1) and (old_s1 == new_s1)

    old_s2 = old_audit["locks"]["section_2_sha256"]
    new_s2 = new_audit["locks"]["section_2_sha256"]
    section_2_unchanged = bool(old_s2) and (old_s2 == new_s2)

    expiry = new_audit["working_memory"]["checkpoint_expiration"]
    expiry_valid = (
        expiry is not None
        and _parse_iso_date(expiry) is not None
        and not new_audit["working_memory"]["expired"]
    )

    failures: list[str] = []
    if not section_1_unchanged:
        failures.append("ERR_SECTION_1_IMMUTABLE: Section 1 GUIDES SHA-256 changed or missing.")
    if not new_audit["structure"]["valid"]:
        failures.append(
            f"ERR_STRUCTURE_CORRUPTED: missing={new_audit['structure']['missing_sections']} duplicate={new_audit['structure']['duplicate_sections']}"
        )
    if not expiry_valid:
        failures.append(
            "ERR_INVALID_OR_EXPIRED_EXPIRY: Section 3 Checkpoint Expiration missing, invalid, or already expired."
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "passed": len(failures) == 0,
        "section_1_unchanged": section_1_unchanged,
        "section_2_unchanged": section_2_unchanged,
        "old_section_1_sha256": old_s1,
        "new_section_1_sha256": new_s1,
        "all_required_sections_intact": new_audit["structure"]["valid"],
        "working_memory_expiry": expiry,
        "working_memory_expiry_valid": expiry_valid,
        "failures": failures,
    }


def apply_close(
    old_text: str,
    *,
    today: dt.date,
    working_memory_body: str | None = None,
    mission: str | None = None,
    framing: str | None = None,
    completed: list[str] | None = None,
    blockers: list[str] | None = None,
    expires: str | None = None,
    outcome_rows: list[dict[str, str]] | None = None,
    ratchet_strike1: list[str] | None = None,
    ratchet_strike3: list[str] | None = None,
    guide_proposals: list[str] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Produce updated LIVING_CONTEXT modifying ONLY Sections 3 & 4, with hard Section-1 lock."""
    parsed = parse_document(old_text)
    if parsed.missing_sections or parsed.duplicate_sections or parsed.section_order != list(REQUIRED_SECTIONS):
        raise GuardError(
            "ERR_INVALID_SOURCE_STRUCTURE",
            f"Source file must contain Sections 0..4 in order without duplicates. missing={parsed.missing_sections}, dup={parsed.duplicate_sections}",
        )

    sec3 = parsed.sections["3"]
    sec4 = parsed.sections["4"]

    # Preserve Header + Section 0 + Section 1 + Section 2 verbatim
    immutable_prefix = parsed.normalized_text[: sec3.start_idx]

    if working_memory_body is not None:
        clean_s3_body = _reject_smuggling(
            working_memory_body, "--working-memory-file", allow_leading_section_3=True
        )
        new_sec3 = f"{sec3.heading_line}\n\n{clean_s3_body}\n\n---\n\n"
    elif any(x is not None for x in (mission, framing, expires)) or completed or blockers:
        eff_expires = expires or (today + dt.timedelta(days=7)).isoformat()
        eff_mission = mission if mission is not None else "ว่าง (ปิดงานย่อยแล้ว)"
        eff_framing = framing if framing is not None else "(ยังไม่ระบุสมมติฐานเพิ่มเติม)"
        body = _build_section_3_body(
            mission=eff_mission,
            framing=eff_framing,
            completed=completed or [],
            blockers=blockers or [],
            expires=eff_expires,
        )
        new_sec3 = f"{sec3.heading_line}\n\n{body}\n\n---\n\n"
    else:
        new_sec3 = sec3.content

    new_sec4 = _update_section_4(
        sec4.content,
        outcome_rows=outcome_rows or [],
        ratchet_strike1=ratchet_strike1 or [],
        ratchet_strike3=ratchet_strike3 or [],
    )

    updated_text = immutable_prefix + new_sec3 + new_sec4
    if not updated_text.endswith("\n"):
        updated_text += "\n"

    diff_check = validate_diff(old_text, updated_text, today=today)
    if not diff_check["section_1_unchanged"]:
        raise GuardError(
            "ERR_SECTION_1_IMMUTABLE",
            "Aborting write: Section 1 GUIDES SHA-256 verification failed.",
        )
    if not diff_check["all_required_sections_intact"]:
        raise GuardError(
            "ERR_STRUCTURE_CORRUPTED",
            f"Aborting write: updated document failed structural validation ({diff_check['failures']}).",
        )

    clean_proposals: list[str] = []
    for prop in guide_proposals or []:
        p = _reject_smuggling(prop, "--guide-proposal")
        if p:
            clean_proposals.append(p)

    report = {
        "schema_version": SCHEMA_VERSION,
        "status": "UPDATED_READY_FOR_HUMAN_REVIEW",
        "section_1_lock": {
            "immutable_verified": True,
            "sha256": diff_check["new_section_1_sha256"],
            "note": "Section 1 GUIDES was NOT modified. Review any pending guide proposals manually.",
        },
        "diff_validation": diff_check,
        "pending_guide_proposals": clean_proposals,
        "human_gate_reminder": "กรุณาอ่านทวน 1 รอบก่อนวางทับและกด Save บนเครื่องหรือ OneDrive เสมอ",
    }
    return updated_text, report


def init_document(
    *,
    owner: str,
    domain: str,
    today: dt.date,
    peer: str | None = None,
    north_star: str | None = None,
    success_metric: str | None = None,
    invariants: list[str] | None = None,
    mission: str | None = None,
) -> str:
    """Render a clean starter LIVING_CONTEXT document with concrete lifecycle dates."""
    for label, val in (
        ("--owner", owner),
        ("--domain", domain),
        ("--peer", peer or ""),
        ("--north-star", north_star or ""),
        ("--success-metric", success_metric or ""),
        ("--mission", mission or ""),
    ):
        if val:
            _reject_smuggling(val, label)
    for inv in invariants or []:
        _reject_smuggling(inv, "--invariant")

    today_str = today.isoformat()
    weeding_str = (today + dt.timedelta(days=30)).isoformat()
    expiry_str = (today + dt.timedelta(days=7)).isoformat()

    peer_val = peer.strip() if peer and peer.strip() else "[ระบุชื่อเพื่อนร่วมวิชาชีพสำหรับตรวจกฎใหม่]"
    ns_val = north_star.strip() if north_star and north_star.strip() else "[ระบุเป้าหมายหลักและข้อจำกัดความปลอดภัย/คุณภาพ]"
    metric_val = (
        success_metric.strip()
        if success_metric and success_metric.strip()
        else "ผลลัพธ์เชื่อมโยงกับคุณภาพงานหรือตัวเลขจริงหน้างาน ไม่วัดจากปริมาณข้อความที่ AI สร้าง"
    )
    mission_val = mission.strip() if mission and mission.strip() else "[ระบุชื่องานแรกที่จะเริ่มทำ]"

    if invariants:
        inv_lines = "\n".join(f"- `{today_str}` {inv.strip()}" for inv in invariants if inv.strip())
    else:
        inv_lines = (
            f"- `{today_str}` **ห้าม [ระบุข้อห้ามเด็ดขาด]:** เพราะ [ระบุความผิดพลาดจริงที่เคยเกิดขึ้นในอดีต]\n"
            f"- `{today_str}` **ต้อง [ระบุมาตรฐานบังคับ]:** เช่น ใช้หน่วยวัดและนิยามคำศัพท์ตามแหล่งอ้างอิงของทีมเสมอ"
        )

    return f"""# LIVING_CONTEXT — ความทรงจำร่วมและกติกาการทำงาน (Human-AI Symbiosis)

> **กฎเหล็กของการใช้งานไฟล์นี้:**
> 1. AI ต้องอ่านไฟล์นี้ก่อนเริ่มตอบคำถามหรือวางแผนทุกครั้ง หากคำสั่งในแชตขัดแย้งกับไฟล์นี้ ให้ยึดกติกาในไฟล์นี้เป็นหลักและแจ้งเตือนมนุษย์ทันที
> 2. ห้ามแก้ไขส่วน `[1. GUIDES]` โดยพลการ การเปลี่ยนแปลงกฎถาวรต้องผ่านการอนุมัติจากเจ้าของบริบท (Owner) เท่านั้น

---

## 0. ข้อมูลกำกับและอายุความของบริบท (Provenance & Lifecycle)

- **เจ้าของความทรงจำ (Context Owner):** {owner.strip()}
- **ผู้ทวนสอบร่วม (Peer Validator):** {peer_val}
- **ขอบเขตงาน (Domain / Scope):** {domain.strip()}
- **เวอร์ชัน & วันที่มีผลบังคับใช้:** v1.0 | {today_str}
- **รอบทบทวนและคัดทิ้ง (Monthly Weeding Schedule):** {weeding_str} *(ทบทวนทุกสิ้นเดือน ลบกฎที่ล้าสมัยหรือถูกแทนที่ด้วยระบบอัตโนมัติแล้ว)*
- **เอกสารที่ถูกยกเลิกแล้ว (Superseded / Do Not Use):**
  - `[ระบุชื่อไฟล์หรือนโยบายเก่า]` → ถูกแทนที่โดย `[ระบุไฟล์ใหม่]` *(ห้าม AI นำข้อมูลเก่านี้มาอ้างอิง)*

---

## 1. GUIDES — กฎของบ้าน เจตจำนง และเส้นแบ่งอำนาจ (Permanent Rules)

*(เก็บเฉพาะหลักการ ข้อจำกัดโลกจริง และบทเรียนถาวรที่พิสูจน์แล้ว — ระบุวันที่เพิ่มและเหตุผลกำกับทุกข้อ)*

### 1.1 เจตจำนงหลักและเป้าหมายปลายทาง (The Why & Outcome)
- **เป้าหมายหลัก (North Star):** {ns_val}
- **นิยามความสำเร็จที่วัดได้:** {metric_val}

### 1.2 เส้นแบ่งงานทางปัญญา (Division of Cognitive Labor)
- **พื้นที่สงวนของมนุษย์ 100% (Human Sovereign Domain):**
  - การตั้งโจทย์ การชั่งน้ำหนักจริยธรรม การอ่านบรรยากาศทีม/คู่ค้า และการอนุมัติขั้นสุดท้าย
- **พื้นที่มอบหมายให้ AI (Bounded AI Scope):**
  - การรวบรวมข้อมูลข้ามแหล่ง การจัดโครงสร้าง การจำลองทางเลือก (What-if) และการร่างเอกสารเบื้องต้น
- **เส้นตายและสิทธิ์สั่งหยุด (Stop-Work & Escalation Rule):**
  - **AI Stop-Work Authority:** มนุษย์มีสิทธิ์สั่งหยุด/ปฏิเสธข้อเสนอของ AI และกลับไปทำแบบ Manual ได้ทันทีโดยไม่มีความผิด
  - **Abstention Rule:** หากข้อมูลไม่ครบ ขัดแย้งกัน หรืออยู่นอกขอบเขตความมั่นใจ ให้ AI ตอบว่า *"ไม่ทราบ / ข้อมูลไม่พอ"* พร้อมระบุสิ่งที่ขาด **ห้ามเดาหรือเติมช่องว่างเองเด็ดขาด**

### 1.3 กฎเหล็กหน้างาน (Operational Invariants)
{inv_lines}

---

## 2. PRODUCTIVE FRICTION — กติกาคู่คิดท้าทายสมมติฐาน

*(ป้องกันภาวะ "หลับในหลังพวงมาลัย" และการเอาใจมนุษย์จนเสียความคม)*

**คำสั่งปฏิบัติสำหรับ AI ในทุกรอบการทำงาน:**
1. **คิดก่อนดูคำตอบ (Cognitive Forcing):** หากมนุษย์ยังไม่ระบุสมมติฐานเบื้องต้น ความเสี่ยงที่กังวล หรือบริบทหน้างาน ให้ AI **ถามย้อนเพื่อดึงบริบทจากมนุษย์ก่อน** อย่าเพิ่งรีบสรุปคำตอบสำเร็จรูป
2. **ท้าทายและหาจุดบอด (Counter-Abduction):** ก่อนสรุปแนวทางใดๆ ให้ AI สวมบทบาทผู้ท้าทายโดยระบุ:
   - จุดใดในโจทย์ของมนุษย์ที่เป็น **ข้อเท็จจริง** vs **สมมติฐานที่ยังไม่พิสูจน์**
   - **สมมติฐานคู่แข่ง / ทางเลือกตรงข้าม:** แสดงมุมมองที่ขัดแย้งหรือจุดที่อาจพังในโลกจริงอย่างน้อย 2 ข้อ
3. **ความโปร่งใสของความไม่แน่นอน:** แสดงระดับความมั่นใจและสมมติฐานที่ซ่อนอยู่ทุกครั้งที่เสนอทางเลือก

---

## 3. WORKING MEMORY — สมุดเวรงานปัจจุบัน (Temporary State with Expiry)

*(เก็บสถานะชั่วคราวของงานที่กำลังทำอยู่ — **ต้องตั้งวันหมดอายุเสมอ** เพื่อกันบริบทเก่ามาหลอก AI)*

- **ภารกิจปัจจุบัน:** {mission_val}
- **สมมติฐานเบื้องต้นของมนุษย์ (Human Framing):** (บันทึกสิ่งที่คิดไว้ก่อนให้ AI ช่วยวิเคราะห์)
- **สิ่งที่ทำสำเร็จแล้ว (Completed Steps):**
  - [x] สร้างไฟล์ LIVING_CONTEXT ฉบับเริ่มต้น ({today_str})
- **สิ่งที่ค้างอยู่ / จุดติดขัด (Open Blockers):**
  - [ ] ระบุคำถามหรือข้อมูลหน้างานที่ต้องเช็กในกะแรก
- **วันหมดอายุของสมุดเวรชุดนี้ (Checkpoint Expiration):** `{expiry_str}` *(เมื่อจบงานหรือเลยกำหนด ให้สรุปบทเรียนลงส่วนที่ 4 แล้วล้างข้อความในส่วนที่ 3 ทิ้งทันที)*

---

## 4. CO-EVOLUTION LOG — วงจรสกัดบทเรียนและเฟืองกันย้อนกลับ (Outcome & Ratchet)

*(ปิดวงจรหลังนำผลลัพธ์ไปทดลองในโลกจริง)*

### 4.1 บันทึกผลลัพธ์จากโลกจริง (Trial-by-Trial Outcome Feedback)

| วันที่ | สิ่งที่ AI แนะนำ / สิ่งที่ทีมลองทำ | ผลลัพธ์จริงในโลกกายภาพ (Work / Fail & Why) | สถานะการคัดกรอง (Peer Gate) |
| :--- | :--- | :--- | :--- |
| `[YYYY-MM-DD]` | [เช่น ลองใช้สคริปต์/แผนงาน X] | **ผล:** [เวิร์ก / พัง เพราะอะไรหน้างาน] | [รอตรวจ / ผ่าน Peer Gate แล้ว] |

### 4.2 บัญชีอัปเกรดกฎถาวร (The 3-Strike Ratchet Tracker)

*(ใช้หลัก Ratchet: พลาดครั้งที่ 1 → เพิ่มใน `1.3 Guides` | พลาดครั้งที่ 2 → ตรวจว่า AI อ่านจริงไหม | พลาดครั้งที่ 3 → ย้ายไปเป็นตัวตรวจอัตโนมัติ/ข้อจำกัดเชิงระบบ)*

- **พบซ้ำ 1 ครั้ง (ลง Guides):** `[ระบุเรื่อง]` → เพิ่มกฎข้อที่ `[...]` ในส่วน `1.3`
- **พบซ้ำ 3 ครั้ง (ต้องสร้างเกราะแข็ง):** `[ระบุเรื่องที่แก้ซ้ำเกิน 3 รอบ]` → **Action:** [สร้าง Checklist บังคับ / สคริปต์ตรวจอัตโนมัติ / จำกัดสิทธิ์เครื่องมือ]
"""


def _format_audit_markdown(result: dict[str, Any]) -> str:
    lines = [
        f"## Living Context Audit ({result['today']} · `{result['input_format']}`)",
        f"- **Structure Valid:** `{result['structure']['valid']}`",
        f"- **Section 1 GUIDES SHA-256:** `{result['locks']['section_1_sha256']}`",
        f"- **Mission:** {result['working_memory']['mission'] or '(unspecified)'}",
        f"- **Checkpoint Expiration:** `{result['working_memory']['checkpoint_expiration']}` (expired=`{result['working_memory']['expired']}`)",
        f"- **Monthly Weeding:** `{result['lifecycle']['monthly_weeding_date']}` (overdue=`{result['lifecycle']['weeding_overdue']}`)",
        f"- **Size Budget:** {result['size_budget']['line_count']} lines / {result['size_budget']['char_count']} chars (bloat=`{result['size_budget']['bloat_warning']}`)",
    ]
    if result["warnings"]:
        lines.append("\n### Warnings")
        for w in result["warnings"]:
            lines.append(f"- **[{w['code']}]** {w['message']}")
    else:
        lines.append("\n- No warnings detected.")
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="living_context_guard.py",
        description="Deterministic Tier-B Guard for LIVING_CONTEXT (.docx / .txt / .md) — Python 3.11+ stdlib only.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Audit a LIVING_CONTEXT file (.docx, .txt, or .md).")
    p_audit.add_argument("file", type=Path, help="Path to LIVING_CONTEXT (.docx/.txt/.md)")
    p_audit.add_argument("--today", help="Override current date (YYYY-MM-DD)")
    p_audit.add_argument("--max-lines", type=int, default=250, help="Line budget threshold")
    p_audit.add_argument("--max-chars", type=int, default=18000, help="Char budget threshold")
    p_audit.add_argument("--format", choices=("json", "md"), default="json")

    p_close = sub.add_parser("apply-close", help="Update Sections 3 & 4 while locking Section 1.")
    p_close.add_argument("file", type=Path, help="Path to existing LIVING_CONTEXT (.docx/.txt/.md)")
    p_close.add_argument("--working-memory-file", type=Path, help="Text/Markdown file with replacement Section 3 body")
    p_close.add_argument("--mission", help="Current mission for Section 3")
    p_close.add_argument("--framing", help="Human framing note for Section 3")
    p_close.add_argument("--completed", action="append", default=[], help="Completed step (repeatable)")
    p_close.add_argument("--blocker", action="append", default=[], help="Open blocker (repeatable)")
    p_close.add_argument("--expires", help="Checkpoint Expiration YYYY-MM-DD (default: today + 7d)")
    p_close.add_argument("--outcome-json", type=Path, help="JSON file with list or single object {date,action,result,gate}")
    p_close.add_argument("--outcome-date", help="Trial outcome date YYYY-MM-DD")
    p_close.add_argument("--outcome-action", help="What was tried")
    p_close.add_argument("--outcome-result", help="Real-world outcome (Work/Fail & Why)")
    p_close.add_argument("--outcome-gate", default="รอตรวจ", help="Peer Gate status")
    p_close.add_argument("--ratchet-strike1", action="append", default=[], help="Strike-1 item for Section 4.2")
    p_close.add_argument("--ratchet-strike3", action="append", default=[], help="Strike-3 escalation item for Section 4.2")
    p_close.add_argument("--guide-proposal", action="append", default=[], help="Proposed rule for Section 1 (isolated; never auto-written)")
    p_close.add_argument("--today", help="Override current date (YYYY-MM-DD)")
    p_close.add_argument("--out", type=Path, required=True, help="Output path (.docx recommended for Copilot 365, or .txt/.md)")
    p_close.add_argument("--format", choices=("json", "md"), default="json")

    p_diff = sub.add_parser("validate-diff", help="Verify Section 1 immutability and structural integrity between two files.")
    p_diff.add_argument("old_file", type=Path, help="Original LIVING_CONTEXT (.docx/.txt/.md)")
    p_diff.add_argument("new_file", type=Path, help="Updated LIVING_CONTEXT (.docx/.txt/.md)")
    p_diff.add_argument("--today", help="Override current date (YYYY-MM-DD)")
    p_diff.add_argument("--format", choices=("json", "md"), default="json")

    p_init = sub.add_parser("init", help="Generate a clean starter LIVING_CONTEXT (.docx/.txt/.md).")
    p_init.add_argument("--owner", required=True, help="Context Owner name/role")
    p_init.add_argument("--domain", required=True, help="Domain / Scope")
    p_init.add_argument("--peer", help="Peer Validator")
    p_init.add_argument("--north-star", help="North Star goal")
    p_init.add_argument("--success-metric", help="Measurable definition of success")
    p_init.add_argument("--invariant", action="append", default=[], help="Operational invariant (repeatable)")
    p_init.add_argument("--mission", help="Optional first mission")
    p_init.add_argument("--today", help="Override current date (YYYY-MM-DD)")
    p_init.add_argument("--out", type=Path, required=True, help="Output file path (.docx/.txt/.md)")
    p_init.add_argument("--format", choices=("json", "md"), default="json")

    p_conv = sub.add_parser("convert", help="Convert LIVING_CONTEXT cleanly between .docx, .txt, and .md.")
    p_conv.add_argument("src", type=Path, help="Source LIVING_CONTEXT (.docx/.txt/.md)")
    p_conv.add_argument("--out", type=Path, required=True, help="Destination path (.docx/.txt/.md)")
    p_conv.add_argument("--today", help="Override current date (YYYY-MM-DD)")
    p_conv.add_argument("--format", choices=("json", "md"), default="json")

    return parser


def _load_outcome_rows(args: argparse.Namespace, today: dt.date) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if args.outcome_json:
        raw = json.loads(args.outcome_json.read_text(encoding="utf-8"))
        items = raw if isinstance(raw, list) else [raw]
        for item in items:
            if not isinstance(item, dict):
                raise GuardError("ERR_INVALID_OUTCOME_JSON", "Outcome JSON items must be objects.")
            rows.append(
                {
                    "date": str(item.get("date") or today.isoformat()),
                    "action": str(item.get("action") or ""),
                    "result": str(item.get("result") or ""),
                    "gate": str(item.get("gate") or "รอตรวจ"),
                }
            )
    if args.outcome_action or args.outcome_result:
        rows.append(
            {
                "date": args.outcome_date or today.isoformat(),
                "action": args.outcome_action or "",
                "result": args.outcome_result or "",
                "gate": args.outcome_gate or "รอตรวจ",
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        today = _resolve_today(getattr(args, "today", None))

        if args.command == "audit":
            text, fmt = load_document_text(args.file)
            result = audit_document(
                text,
                today=today,
                max_lines=args.max_lines,
                max_chars=args.max_chars,
                input_format=fmt,
            )
            if args.format == "md":
                print(_format_audit_markdown(result))
            else:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["structure"]["valid"] else 2

        if args.command == "apply-close":
            old_text, in_fmt = load_document_text(args.file)
            wm_body = args.working_memory_file.read_text(encoding="utf-8") if args.working_memory_file else None
            outcome_rows = _load_outcome_rows(args, today)
            updated_text, report = apply_close(
                old_text,
                today=today,
                working_memory_body=wm_body,
                mission=args.mission,
                framing=args.framing,
                completed=args.completed,
                blockers=args.blocker,
                expires=args.expires,
                outcome_rows=outcome_rows,
                ratchet_strike1=args.ratchet_strike1,
                ratchet_strike3=args.ratchet_strike3,
                guide_proposals=args.guide_proposal,
            )
            out_fmt = save_document_text(args.out, updated_text)

            # Full round-trip post-write verification (crucial for .docx serialization)
            reloaded_text, _ = load_document_text(args.out)
            roundtrip_diff = validate_diff(old_text, reloaded_text, today=today)
            if not roundtrip_diff["section_1_unchanged"] or not roundtrip_diff["all_required_sections_intact"]:
                args.out.unlink(missing_ok=True)
                raise GuardError(
                    "ERR_ROUNDTRIP_VERIFICATION_FAILED",
                    f"Output failed post-write round-trip check: {roundtrip_diff['failures']}",
                )

            report["input_format"] = in_fmt
            report["output_format"] = out_fmt
            report["output_file"] = str(args.out)
            report["diff_validation"] = roundtrip_diff
            report["section_1_lock"]["sha256"] = roundtrip_diff["new_section_1_sha256"]

            if args.format == "md":
                print(f"## Shift Close Ready: `{args.out}` (`{out_fmt}`)\n- Section 1 SHA-256 locked: `{report['section_1_lock']['sha256']}`")
                if report["pending_guide_proposals"]:
                    print("\n### ข้อเสนอแก้ไข 1. GUIDES (รอ Owner อนุมัติเอง)")
                    for p in report["pending_guide_proposals"]:
                        print(f"- {p}")
                print(f"\n> {report['human_gate_reminder']}")
            else:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0

        if args.command == "validate-diff":
            old_text, old_fmt = load_document_text(args.old_file)
            new_text, new_fmt = load_document_text(args.new_file)
            result = validate_diff(old_text, new_text, today=today)
            result["old_format"] = old_fmt
            result["new_format"] = new_fmt
            if args.format == "md":
                status = "PASS" if result["passed"] else "FAIL"
                print(
                    f"## Diff Validation: {status}\n"
                    f"- Formats: `{old_fmt}` -> `{new_fmt}`\n"
                    f"- Section 1 unchanged: `{result['section_1_unchanged']}`\n"
                    f"- Expiry: `{result['working_memory_expiry']}`"
                )
            else:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["passed"] else 1

        if args.command == "init":
            doc = init_document(
                owner=args.owner,
                domain=args.domain,
                today=today,
                peer=args.peer,
                north_star=args.north_star,
                success_metric=args.success_metric,
                invariants=args.invariant,
                mission=args.mission,
            )
            out_fmt = save_document_text(args.out, doc)
            reloaded_text, _ = load_document_text(args.out)
            audit_res = audit_document(reloaded_text, today=today, input_format=out_fmt)
            if not audit_res["structure"]["valid"]:
                args.out.unlink(missing_ok=True)
                raise GuardError("ERR_INIT_ROUNDTRIP_FAILED", "Generated file failed post-write audit.")
            payload = {
                "schema_version": SCHEMA_VERSION,
                "status": "INITIALIZED",
                "output_format": out_fmt,
                "output_file": str(args.out),
                "section_1_sha256": audit_res["locks"]["section_1_sha256"],
                "monthly_weeding_date": audit_res["lifecycle"]["monthly_weeding_date"],
                "checkpoint_expiration": audit_res["working_memory"]["checkpoint_expiration"],
            }
            if args.format == "md":
                print(
                    f"## Initialized `{args.out}` (`{out_fmt}`)\n"
                    f"- Weeding: `{payload['monthly_weeding_date']}`\n"
                    f"- Expiry: `{payload['checkpoint_expiration']}`"
                )
            else:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0

        if args.command == "convert":
            src_text, src_fmt = load_document_text(args.src)
            out_fmt = save_document_text(args.out, src_text)
            reloaded_text, _ = load_document_text(args.out)
            diff = validate_diff(src_text, reloaded_text, today=today)
            if not diff["section_1_unchanged"] or not diff["all_required_sections_intact"]:
                args.out.unlink(missing_ok=True)
                raise GuardError("ERR_CONVERT_VERIFICATION_FAILED", f"Converted file failed verification: {diff['failures']}")
            payload = {
                "schema_version": SCHEMA_VERSION,
                "status": "CONVERTED",
                "source_format": src_fmt,
                "output_format": out_fmt,
                "output_file": str(args.out),
                "section_1_sha256": diff["new_section_1_sha256"],
                "section_1_unchanged": diff["section_1_unchanged"],
            }
            if args.format == "md":
                print(f"## Converted `{args.src}` (`{src_fmt}`) -> `{args.out}` (`{out_fmt}`)")
            else:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0

    except GuardError as exc:
        err = {"error": exc.code, "message": exc.message}
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    except OSError as exc:
        err = {"error": "ERR_IO", "message": str(exc)}
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
