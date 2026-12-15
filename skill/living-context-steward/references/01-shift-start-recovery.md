<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Beat 1: Shift Start & Recovery Audit (`เปิดกะ`)

Load this file ONLY at session start or when the user uploads `LIVING_CONTEXT.docx` (or `.txt`/`.md`).

## Mandatory Sequence

1. **Run Deterministic Audit First (Code Interpreter):**
   ```bash
   python3 scripts/living_context_guard.py audit <uploaded_living_context.docx> --format json
   ```
   - The guard script parses native Word `.docx` (`styles.xml` headings, `<w:tbl>` tables, `<w:numPr>` lists, skipping deleted `<w:del>` Track Changes) as well as `.txt`/`.md` with zero external libraries.
   - Never rely on visual skimming alone for expiration dates, bloat limits, or 3-Strike counts.

2. **Surface Blocking & Lifecycle Warnings (Max 3–4 Short Bullets):**
   - `MISSING_REQUIRED_SECTIONS` / `DUPLICATE_SECTION_HEADING` / `ERR_INVALID_DOCX` → warn immediately and ask user to fix structure before relying on memory.
   - `EXPIRED_WORKING_MEMORY` → state the expired `Checkpoint Expiration` date; treat Section `3` as **stale** and ask whether to archive/clear it before continuing.
   - `WEEDING_OVERDUE` or `BLOAT_WARNING` → flag briefly that a 5-minute Monthly Pruning pass is overdue.
   - `STRIKE_3_ESCALATION_PENDING` → highlight recurring failures (`พบซ้ำ 3 ครั้ง`) that must be moved out of prose into a hard checklist, script, or tool gate.
   - `SUPERSEDED_DOCS_ACTIVE` → acknowledge the forbidden old documents so you never cite them in this session.

3. **Pass the Recovery Test (Zero Re-Explanation):**
   - Briefly state in 2–4 lines:
     1. Active **North Star** & key **Operational Invariants** from `1. GUIDES` (especially anything relevant to today's prompt).
     2. Exact resume point from `3. WORKING MEMORY` (Mission + Open Blockers) **without** re-doing items already checked `[x]`.
   - If the user's current chat prompt conflicts with `1. GUIDES`, **halt and flag the exact conflict** (`1. GUIDES` wins by default unless the Owner explicitly authorizes an exception).

4. **Check Cognitive Forcing Before Acting:**
   - If the user gave a broad or high-stakes task without stating their own hypothesis, risk concern, or field context, transition directly to Beat 2 (`02-productive-friction.md`) and ask up to 3 crisp framing questions before generating a full solution.
