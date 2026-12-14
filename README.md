<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Living Context Steward (v0.1.0)

**Portable Living Context Plugin for Microsoft 365 Copilot Basic** — *Thin Instructions (`<= 1,500` chars) + 1 JIT Skill Pack (`living-context-steward-0.1.0-copilot.zip`) + 100% Python Stdlib Tier-B Guard.*

Turn any stateless chat into a durable, human-owned **3-beat shared memory & productive friction loop** (`Shift Start → In-Session Friction → Shift Close`) without requiring paid RAG or Pay-As-You-Go Knowledge connectors.

---

## Architecture: Thin Instructions + JIT Skill Harness

Built on the **Minimal AI Harness Kernel v2.0 (Structural Wu Wei Edition)**, this repository uses **Option A (Single Steward Skill)** so it has **0 routing collisions** and leaves **7 of 8 Copilot Basic skill slots** open for domain skills:

| Layer | Artifact | Role |
| :--- | :--- | :--- |
| **Thin Router (`<= 1,500` chars)** | [`instructions/copilot_basic_instructions.txt`](instructions/copilot_basic_instructions.txt) | Enforces `1. GUIDES` precedence, immutable Section 1, abstention on missing evidence, trivial-chat bypass, and skill routing. |
| **JIT Skill Controller** | [`skill/living-context-steward/SKILL.md`](skill/living-context-steward/SKILL.md) | Detects the active beat and loads **at most 1 reference file per turn** (Local RAG without vector DB overhead). |
| **Conditional References (4)** | `skill/living-context-steward/references/` | `01-shift-start-recovery.md`, `02-productive-friction.md`, `03-shift-close-ratchet.md`, `04-template-starter.md`. |
| **Tier-B Deterministic Guard** | [`skill/living-context-steward/scripts/living_context_guard.py`](skill/living-context-steward/scripts/living_context_guard.py) | 100% Python 3.11+ stdlib (`0` pip deps). Runs in Copilot Code Interpreter to check expiry/weeding/bloat/3-Strike Ratchet, block smuggled section headers, and enforce a **byte-for-byte SHA-256 lock on Section `1. GUIDES`**. |
| **Ready-to-Upload ZIP** | [`skill_zips/living-context-steward-0.1.0-copilot.zip`](skill_zips/living-context-steward-0.1.0-copilot.zip) | Clean Copilot Basic runtime bundle (`SKILL.md` at root, zero `qa/` files). |
| **Starter Template** | [`templates/LIVING_CONTEXT.md`](templates/LIVING_CONTEXT.md) | Canonical 5-section Thai/Bilingual `LIVING_CONTEXT.md` template for frontline teams. |

---

## Quickstart (Copilot Basic — 2 Minutes)

1. Open **Copilot Agent Builder** (with **Code Interpreter** enabled).
2. Paste [`instructions/copilot_basic_instructions.txt`](instructions/copilot_basic_instructions.txt) into the **Instructions** field.
3. Upload [`skill_zips/living-context-steward-0.1.0-copilot.zip`](skill_zips/living-context-steward-0.1.0-copilot.zip) under **Skills**.
4. Start a chat by uploading your [`LIVING_CONTEXT.md`](templates/LIVING_CONTEXT.md) (or ask `"สร้างไฟล์ LIVING_CONTEXT.md ใหม่"`).

See [`DEPLOYMENT.md`](DEPLOYMENT.md) for the live 3-beat smoke-test checklist.

---

## Local CLI & QA Verification

Requires **Python 3.11+** (standard library only — no `pip install` required):

```bash
# 1. Initialize a clean starter LIVING_CONTEXT.md
python3 -B skill/living-context-steward/scripts/living_context_guard.py init \
  --owner "วิศรุต / Lead Engineer" \
  --domain "แผนกวางแผนการผลิต" \
  --north-star "ลด Downtime นอกแผนโดยไม่ลดความปลอดภัย" \
  --out /tmp/LIVING_CONTEXT.md

# 2. Run Shift Start deterministic audit
python3 -B skill/living-context-steward/scripts/living_context_guard.py audit \
  /tmp/LIVING_CONTEXT.md --format json

# 3. Rebuild clean Copilot Basic ZIP + SHA256SUMS.txt
python3 -B qa/build_release.py

# 4. Run full local test suite
python3 -B -m unittest discover -s qa/tests -v
```

---

## Companion Ecosystem

`living-context-steward` is designed to occupy **1 skill slot** alongside companion harnesses in the same ecosystem:

- **[lumei-cloud-ai-os](https://github.com/rujirawanich-visarut/lumei-cloud-ai-os)** — Sovereign Agentic Harness & Unified Harness Design Constitution (*Minimal AI Harness Kernel v2.0*).
- **[polymath-cartographer](https://github.com/rujirawanich-visarut/polymath-cartographer)** — Cognitive Transducer & Structural Reasoning Engine (`analyze_graph.py`, `compare_trace.py`).
- **[FDE-Companion-AI](https://github.com/rujirawanich-visarut/FDE-Companion-AI)** — Forward-Deployed Engineering companion harness.
- **[AI-powered-knowledge-curation](https://github.com/rujirawanich-visarut/AI-powered-knowledge-curation)** — Conditional (`KC-*`) and Procedural (`PROC-*`) knowledge curation harness.

---

## Verification Status (Honest Boundary)

- **Verified locally:**
  - `python3 -B -m unittest discover -s qa/tests -v` (functional engine, Section-1 SHA-256 tamper rejection, smuggling defense, `<= 1,500`-char instruction budget, AST stdlib-only check, ZIP hygiene & isolated relocation test).
- **Not yet established by local QA:**
  - Live fresh-session skill discovery and Code Interpreter execution inside your specific Microsoft 365 Copilot Basic tenant (run the 2-minute smoke test in [`DEPLOYMENT.md`](DEPLOYMENT.md) after uploading).
  - Code Interpreter cannot write directly back to OneDrive or local disk; the human owner must review and save the generated `LIVING_CONTEXT_updated.md` manually (enforcing the Human-in-the-Loop Gate).

---

## Licensing

Split by file function matching `FDE-Companion-AI` and `polymath-cartographer`:
- Runtime skill contracts, conditional references, Python guard script, build scripts, and tests: **AGPL-3.0-only** ([`LICENSES/AGPL-3.0-only.txt`](LICENSES/AGPL-3.0-only.txt)).
- Explanatory documentation, starter template, deployment notes, and license inventory: **CC-BY-SA-4.0** ([`LICENSES/CC-BY-SA-4.0.txt`](LICENSES/CC-BY-SA-4.0.txt)).

See [`LICENSE.md`](LICENSE.md) and [`license-map.json`](license-map.json). No employer, platform vendor, or model-provider affiliation or endorsement is asserted.
