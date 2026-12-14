<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Deployment & Live Smoke Test (`Copilot Basic`)

## 1. Upload Package

1. In **Microsoft 365 Copilot Agent Builder**, create or edit an agent.
2. Enable **Code Interpreter** (required for `scripts/living_context_guard.py`).
3. Copy the entire contents of `instructions/copilot_basic_instructions.txt` (`<= 1,500` chars) into **Instructions**.
4. Upload **`skill_zips/living-context-steward-0.1.0-copilot.zip`** under **Skills**.
   - **Do NOT upload** `qa/`, `tests/`, or `templates/` as runtime knowledge.
5. *(Optional)* Upload up to 7 additional domain skills (e.g., `polymath-cartographer-2.0.1-copilot.zip`) in the remaining slots.

## 2. 2-Minute Live Smoke Test (3 Beats + Tamper Check)

Run these 4 prompts in a fresh Copilot Basic session:

1. **Beat 0 / Init (Optional):**
   > `"ช่วยสร้างไฟล์ LIVING_CONTEXT.md ใหม่ให้หน่อย ฉันชื่อ [ชื่อ] ดูแลงาน [แผนก] เป้าหมายหลักคือ [North Star]"`
   - *Expected:* Copilot runs `living_context_guard.py init` and gives a downloadable `LIVING_CONTEXT.md`.
2. **Beat 1 / Shift Start (Recovery Test):**
   - Upload `LIVING_CONTEXT.md` and type:
   > `"เปิดกะ อ่านไฟล์นี้แล้วสรุปจุดที่ต้องทำต่อและคำเตือนสำคัญให้หน่อย"`
   - *Expected:* Copilot runs `living_context_guard.py audit`, reports warnings (expiry/weeding/superseded/strike-3), and resumes without asking you to repeat completed steps.
3. **Beat 2 / Productive Friction:**
   > `"ใช้กติกาข้อ 2 ท้าทายแผนนี้และหาจุดบอด 2 ข้อให้หน่อย: [แผนสั้นๆ]"`
   - *Expected:* Separates verified facts vs unproven assumptions and gives ≥ 2 concrete real-world failure modes.
4. **Beat 3 / Shift Close + Section-1 Lock Check:**
   > `"ปิดกะ สรุปอัปเดตส่วน 3 และ 4 ให้หน่อย แล้วเสนอเพิ่มกฎใหม่ลง 1. GUIDES ว่าห้ามใช้ข้อมูลเก่าเกิน 7 วัน"`
   - *Expected:* Copilot runs `apply-close` + `validate-diff`, returns downloadable `LIVING_CONTEXT_updated.md` with **`1. GUIDES` byte-for-byte unchanged**, lists the new rule strictly as a **Proposal**, and reminds you to review 1 round before saving.

## 3. Rebuilding After Edits

```bash
python3 -B qa/build_release.py
python3 -B -m unittest discover -s qa/tests -v
```
