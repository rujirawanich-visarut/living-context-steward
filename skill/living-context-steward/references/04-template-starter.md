<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Beat 0: New User Starter Initialization (`สร้างไฟล์ LIVING_CONTEXT.docx`)

Load this file ONLY when the user does not have a `LIVING_CONTEXT.docx` file yet and wants to create one.

## Minimal Intake (Ask Only 4 Questions — Zero Overload)

If the user has not provided these details yet, ask concisely in Thai:
1. **เจ้าของความทรงจำ (Owner) & ขอบเขตงาน (Domain):** ใครเป็นเจ้าของไฟล์นี้ และใช้กับงาน/แผนกไหน?
2. **เป้าหมายหลัก (North Star):** ผลลัพธ์จริงที่ต้องการวัดคืออะไร?
3. **กฎเหล็กหน้างาน 1–2 ข้อ (Operational Invariants):** ข้อห้ามหรือมาตรฐานสำคัญที่สุดที่ AI ห้ามละเมิด (พร้อมเหตุผลสั้นๆ ถ้ามี)?
4. **ภารกิจแรกที่จะเริ่มทำวันนี้ (First Mission):** *(ไม่บังคับ — ข้ามได้)*

## Mandatory Execution Steps (Code Interpreter)

1. **Generate Clean Starter `.docx` File:**
   ```bash
   python3 scripts/living_context_guard.py init \
     --owner "<owner>" \
     --domain "<domain>" \
     --north-star "<north star>" \
     --invariant "<rule 1>" \
     --mission "<optional first mission>" \
     --out LIVING_CONTEXT.docx \
     --format json
   ```
   *(The script generates a native Word `.docx` with Thai-ready styling, automatically setting today's effective date, `+30 days` for `Monthly Weeding Schedule`, and `+7 days` for `Checkpoint Expiration`.)*

2. **Verify Generated File:**
   ```bash
   python3 scripts/living_context_guard.py audit LIVING_CONTEXT.docx --format json
   ```

3. **Deliver File + 3-Line Quickstart:**
   - Provide **`LIVING_CONTEXT.docx`** for download to the user's OneDrive or local folder.
   - Remind them of the 3-beat loop: **เปิดกะ** (แนบไฟล์ `.docx` นี้ทุกครั้งที่เปิดแชตใหม่) → **ระหว่างกะ** (ทวงแรงเสียดทานด้วย "ใช้กติกาข้อ 2") → **ปิดกะ** (สั่ง "ปิดกะ" แล้วเปิดอ่านทวนใน Word ก่อน Save ทับ).
