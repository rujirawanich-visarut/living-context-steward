<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Beat 3: Shift Close, Co-Evolution & 3-Strike Ratchet (`ปิดกะ`)

Load this file ONLY when closing a session, handing over a shift, recording real-world trial outcomes, or updating `LIVING_CONTEXT.docx`.

## Separation Rule ("Memory ≠ Guides")

- **Section `3. WORKING MEMORY`** records *temporary shift state* (what happened, what is left, and an explicit future `Checkpoint Expiration` date `YYYY-MM-DD`). If the mission is finished, clear completed transient details and summarize lessons into Section `4`.
- **Section `4. CO-EVOLUTION LOG`** records *real-world outcomes* (`4.1`) and recurring failure counts (`4.2` — **3-Strike Ratchet**):
  - **Strike 1 (`พบซ้ำ 1 ครั้ง`):** Propose a dated invariant for `1.3 Guides` (do NOT edit Section 1 directly).
  - **Strike 2:** Verify whether the AI actually read and obeyed the existing rule.
  - **Strike 3 (`พบซ้ำ 3 ครั้ง`):** Escalate out of prose into a **hard deterministic gate** (mandatory checklist, Python validation script, or tool restriction).
- **Section `1. GUIDES`** is **LOCKED**. Never edit it inside the updated file.

## Mandatory Execution Steps (Code Interpreter)

1. **Assemble Updated `.docx` File via Guard Script (Hard Section-1 Lock + Round-Trip Verification):**
   ```bash
   python3 scripts/living_context_guard.py apply-close <uploaded_living_context.docx> \
     --mission "<current mission or 'ว่าง (ปิดงานแล้ว)'>" \
     --framing "<human framing summary>" \
     --completed "<completed step 1>" \
     --blocker "<open blocker 1>" \
     --expires <YYYY-MM-DD> \
     --outcome-date <YYYY-MM-DD> \
     --outcome-action "<what was tried>" \
     --outcome-result "<Work/Fail & why in physical reality>" \
     --outcome-gate "รอตรวจ" \
     --guide-proposal "<optional permanent rule proposal — NEVER written to Section 1>" \
     --out LIVING_CONTEXT_updated.docx \
     --format json
   ```
   *(Always use `--out LIVING_CONTEXT_updated.docx` on Microsoft 365 Copilot so the user can re-upload directly on the next shift. Omit `--outcome-*`, `--ratchet-*`, or `--guide-proposal` flags when there is no new item for that field.)*

2. **Run Independent Diff Verification:**
   ```bash
   python3 scripts/living_context_guard.py validate-diff <uploaded_living_context.docx> LIVING_CONTEXT_updated.docx --format json
   ```
   - Confirm `passed: true` and `section_1_unchanged: true` before presenting the file.

3. **Present Handover Output to the Human:**
   - Provide the downloadable **`LIVING_CONTEXT_updated.docx`** (and concise summary of changes in Sections `3` & `4`).
   - If any `--guide-proposal` exists, display it in a separate **`ข้อเสนอแก้ไข 1. GUIDES (รอ Owner อนุมัติเองใน Word)`** block.
   - Always close with the Human-in-the-Loop reminder:
     > **กรุณาเปิดอ่านทวน 1 รอบใน Word ก่อน Save ทับไฟล์เดิมบนเครื่อง/OneDrive เสมอ** เพื่อป้องกันทางลัดที่ผิดกฎหรือข้อมูลคลาดเคลื่อนถูกบันทึกเป็นมาตรฐานถาวร
