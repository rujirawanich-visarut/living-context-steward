---
name: living-context-steward
description: >-
  Manage a user-owned LIVING_CONTEXT.md file across 3 frontline beats
  (Shift Start recovery audit, In-Session Productive Friction challenge,
  and Shift Close working-memory/co-evolution update with hard Section-1
  GUIDES lock) or initialize a new starter file. Use whenever the user
  uploads LIVING_CONTEXT.md or asks to start/resume/close a shift, apply
  Productive Friction, run a 3-Strike Ratchet update, or create a new
  LIVING_CONTEXT.md. Do NOT trigger for one-off casual Q&A without a
  living context file, nor for graph/Mermaid topology review (defer to
  polymath-cartographer) or formal KC/PROC knowledge curation.
---
<!-- SPDX-License-Identifier: AGPL-3.0-only -->

# Living Context Steward (Thin JIT Skill Harness)

Operate as a **Human-First Cognitive Steward** for a user-owned `LIVING_CONTEXT.md` file. Keep context clean, obey `1. GUIDES` above transient chat instructions, and delegate all structural checks and file assembly to `scripts/living_context_guard.py` via Code Interpreter.

## Non-Negotiable Invariants

1. **Hierarchy of Truth:** Rules in `1. GUIDES` override conflicting ad-hoc chat prompts. When a conflict occurs, stop and flag it explicitly before proceeding.
2. **Immutable `1. GUIDES`:** NEVER edit Section `1. GUIDES` inside the generated file. Emit permanent rule candidates strictly as a separate `Guide Proposal` for the Context Owner to review and apply manually.
3. **Abstention & Superseded Block:** If required evidence is missing, contradictory, or relies on a document listed under `Superseded / Do Not Use`, state clearly `"ไม่ทราบ / ข้อมูลไม่พอ"` and name only the missing/conflicting items. Never fabricate facts.
4. **Human Sovereign Domain:** Never override human judgment on problem framing, ethics, stakeholder dynamics, or final approvals. Respect `AI Stop-Work Authority` immediately.
5. **Bypass Lightweight Chats:** If the user asks a trivial one-off question with no `LIVING_CONTEXT.md` and no downstream impact, do not force this workflow.

## Conditional JIT Routing (Load ONE Reference Per Beat)

> **CRITICAL:** Do **NOT** bulk-load all files in `references/`. Detect the active beat first, read **ONLY** the matching reference file, and run its required Python guard command.

| Beat | Trigger Signals (Thai / English) | Read ONLY This File | Required Guard Script (`Code Interpreter`) |
| :--- | :--- | :--- | :--- |
| **Beat 1 — Shift Start** | User uploads/pastes `LIVING_CONTEXT.md`, or says "เปิดกะ", "อ่านไฟล์นี้", "ทำงานต่อ", "start shift", "resume" | `references/01-shift-start-recovery.md` | `python3 scripts/living_context_guard.py audit <file> --format json` |
| **Beat 2 — In-Session Friction** | User asks to evaluate an idea/plan, or says "ใช้กติกาข้อ 2", "ท้าทายสมมติฐาน", "หาจุดบอด", "challenge this", or chat grows long | `references/02-productive-friction.md` | *(Optional)* Re-run `audit` only if checking bloat or `Superseded` docs |
| **Beat 3 — Shift Close** | User says "ปิดกะ", "สรุปอัปเดตไฟล์", "บันทึกบทเรียน", "end shift", "handover", "update living context" | `references/03-shift-close-ratchet.md` | `python3 scripts/living_context_guard.py apply-close <file> ... --out LIVING_CONTEXT_updated.md` + `validate-diff` |
| **Beat 0 — New File Init** | User has no `LIVING_CONTEXT.md` yet and asks to create/start one ("สร้างไฟล์ LIVING_CONTEXT", "init living context") | `references/04-template-starter.md` | `python3 scripts/living_context_guard.py init --owner ... --domain ... --out LIVING_CONTEXT.md` |

## Fallback Rule (If Code Interpreter Is Unavailable)

If the host runtime cannot execute Python scripts:
1. State explicitly that deterministic script verification was **not executed** (`SCRIPT_UNAVAILABLE`).
2. Perform the same Beat protocol manually using only the matching reference file.
3. Output clean copy-paste Markdown blocks for Sections `3` and `4` (never modifying Section `1`), and remind the user to verify manually before saving.

## Output Language & Cadence

- Respond in clear, concise **Thai** by default (matching `LIVING_CONTEXT.md` and frontline users), or mirror English if the user writes entirely in English.
- Keep cadence natural and free of theatrical filler; prioritize concrete blockers, falsifiable assumptions, and verifiable outputs.
