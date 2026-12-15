<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Living Context Steward — v0.2.0 for Copilot 365

**Portable Living Context Plugin for Microsoft 365 Copilot Basic** — *Thin Instructions (`<= 1,500` chars) + 1 JIT Skill Pack (`living-context-steward-0.2.0-copilot.zip`) + 100% Python Stdlib Native `.docx` Guard (also supporting `.txt` and `.md`).*

![Symbiotic Workflow Playbook — Living Context Steward](docs/assets/symbiotic-workflow-playbook.png)

Turn any stateless Copilot 365 chat into a durable, human-owned **3-beat shared memory & productive friction loop** (`Shift Start → In-Session Friction → Shift Close`) using native Word **`LIVING_CONTEXT.docx`** files—combining **ephemeral Working Memory** (Section `3`) with **curated Long-Term Business Logic Memory** (Sections `0`, `1`, `4`), with no paid RAG, no Pay-As-You-Go Knowledge connectors, and zero pip dependencies.

> **Why `v0.2.0 for Copilot 365`?** Live field testing showed Microsoft 365 Copilot rejects `.md` uploads. `v0.2.0` upgrades our single canonical guard engine (`living_context_guard.py`) with **pure-stdlib OOXML `.docx` reading and writing** (`zipfile` + `xml.etree.ElementTree`) while keeping full `.txt` and `.md` compatibility for Codex, Antigravity, and local CLI workflows.

---

## 🔓 Portable Memory & Anti-Vendor Lock-in

Rather than trapping operational rules inside any single AI vendor's black-box memory cloud, **Living Context** separates **human-owned memory** from **model execution**:

- **Swappable Memory Layer (100% Portable):** Both **Working Memory** (Section `3`) and **Curated Long-Term Business Logic** (`1. GUIDES`, `0. Superseded`, `4. CO-EVOLUTION LOG`) live in open, auditable files (`.docx` / `.md` / `.txt`) on your OneDrive, Git repo, or local disk—ready to move across **Microsoft 365 Copilot**, **ChatGPT**, **Claude**, **Codex**, **Antigravity**, or **local LLMs** without starting from zero.
- **Zero-SDK Guard Engine:** `living_context_guard.py` uses **100% Python 3.11+ standard library** (`0` vendor SDKs, `0` proprietary RAG APIs) so verification rules travel intact with the file.
- **Honest Scope:** The memory file and business logic are 100% portable out of the box; only the thin **host adapter shell** (e.g., Copilot 365 `.zip` + `.docx` vs. Codex/Antigravity `.agents/skills/` + `.md`) and individual model compliance nuances vary by host—which is why deterministic Tier-B checks remain mandatory.

---

## Architecture: 1 Core Engine + Copilot 365 Release

Built on **Minimal AI Harness Kernel v2.0 (Structural Wu Wei Edition)**, this repository uses **Option A (Single Steward Skill)** so it has **0 routing collisions** and leaves **7 of 8 Copilot Basic skill slots** open for domain skills:

| Layer | Artifact | Role |
| :--- | :--- | :--- |
| **Thin Router (`<= 1,500` chars)** | [`instructions/copilot_basic_instructions.txt`](instructions/copilot_basic_instructions.txt) | Enforces `1. GUIDES` precedence, immutable Section 1, `.docx` output on Copilot 365, abstention on missing evidence, trivial-chat bypass, and skill routing. |
| **JIT Skill Controller** | [`skill/living-context-steward/SKILL.md`](skill/living-context-steward/SKILL.md) | Detects the active beat and loads **at most 1 reference file per turn** (Local RAG without vector DB overhead). |
| **Conditional References (4)** | `skill/living-context-steward/references/` | `01-shift-start-recovery.md`, `02-productive-friction.md`, `03-shift-close-ratchet.md`, `04-template-starter.md`. |
| **Tier-B Deterministic Guard** | [`skill/living-context-steward/scripts/living_context_guard.py`](skill/living-context-steward/scripts/living_context_guard.py) | 100% Python 3.11+ stdlib (`0` pip deps). Reads/writes `.docx`, `.txt`, and `.md`; parses Word `styles.xml` headings, `<w:tbl>` tables, `<w:numPr>` lists, skips deleted `<w:del>` Track Changes, blocks smuggled headers, and enforces a **round-trip verified SHA-256 lock on Section `1. GUIDES`**. |
| **Ready-to-Upload ZIP** | [`skill_zips/living-context-steward-0.2.0-copilot.zip`](skill_zips/living-context-steward-0.2.0-copilot.zip) | Clean Copilot 365 runtime bundle (`SKILL.md` at root, zero `qa/` files). |
| **Starter Templates** | [`templates/LIVING_CONTEXT.docx`](templates/LIVING_CONTEXT.docx) & [`templates/LIVING_CONTEXT.md`](templates/LIVING_CONTEXT.md) | Native Word starter file for Copilot 365 frontline teams + canonical Markdown source (identical canonical Section 1 SHA-256). |

---

## Quickstart (Microsoft 365 Copilot Basic — 2 Minutes)

1. Open **Copilot Agent Builder** (with **Code Interpreter** enabled).
2. Paste [`instructions/copilot_basic_instructions.txt`](instructions/copilot_basic_instructions.txt) into the **Instructions** field.
3. Upload [`skill_zips/living-context-steward-0.2.0-copilot.zip`](skill_zips/living-context-steward-0.2.0-copilot.zip) under **Skills**.
4. Start a chat by uploading [`templates/LIVING_CONTEXT.docx`](templates/LIVING_CONTEXT.docx) (or ask `"สร้างไฟล์ LIVING_CONTEXT.docx ใหม่"`).

See [`DEPLOYMENT.md`](DEPLOYMENT.md) for the live 3-beat `.docx` smoke-test checklist.

---

## Local CLI & QA Verification

Requires **Python 3.11+** (standard library only — no `pip install` required):

```bash
# 1. Initialize a native Word LIVING_CONTEXT.docx starter file
python3 -B skill/living-context-steward/scripts/living_context_guard.py init \
  --owner "วิศรุต / Lead Engineer" \
  --domain "แผนกวางแผนการผลิต" \
  --north-star "ลด Downtime นอกแผนโดยไม่ลดความปลอดภัย" \
  --out /tmp/LIVING_CONTEXT.docx

# 2. Run Shift Start deterministic audit on .docx (also works on .txt / .md)
python3 -B skill/living-context-steward/scripts/living_context_guard.py audit \
  /tmp/LIVING_CONTEXT.docx --format json

# 3. Convert cleanly between .md and .docx (verifies Section-1 SHA-256)
python3 -B skill/living-context-steward/scripts/living_context_guard.py convert \
  templates/LIVING_CONTEXT.md --out templates/LIVING_CONTEXT.docx

# 4. Rebuild clean Copilot 365 ZIP + SHA256SUMS.txt
python3 -B qa/build_release.py

# 5. Run full local test suite
python3 -B -m unittest discover -s qa/tests -v
```

---

## Companion Ecosystem

`living-context-steward` occupies **1 skill slot** alongside companion harnesses in the same ecosystem:

- **[lumei-cloud-ai-os](https://github.com/rujirawanich-visarut/lumei-cloud-ai-os)** — Sovereign Agentic Harness & Unified Harness Design Constitution (*Minimal AI Harness Kernel v2.0*).
- **[polymath-cartographer](https://github.com/rujirawanich-visarut/polymath-cartographer)** — Cognitive Transducer & Structural Reasoning Engine (`analyze_graph.py`, `compare_trace.py`).
- **[FDE-Companion-AI](https://github.com/rujirawanich-visarut/FDE-Companion-AI)** — Forward-Deployed Engineering companion harness.
- **[AI-powered-knowledge-curation](https://github.com/rujirawanich-visarut/AI-powered-knowledge-curation)** — Conditional (`KC-*`) and Procedural (`PROC-*`) knowledge curation harness.

---

## Verification Status (Honest Boundary)

- **Verified locally (Linux Python 3.12):**
  - `python3 -B -m unittest discover -s qa/tests -v`: functional engine, `.docx` multi-shift round-trip idempotency, WordprocessingML edge cases (`styles.xml`, `<w:tbl>`, `<w:numPr>`, `<w:del>` Track Changes exclusion, `\u00a0`), Section-1 SHA-256 tamper rejection, smuggling defense, `<= 1,500`-char instruction budget, AST stdlib-only check (`0` non-stdlib imports), ZIP hygiene & isolated `.docx` relocation test.
- **Not yet established by local QA:**
  - Live fresh-session `.docx` upload, skill discovery, and Code Interpreter round-trip inside your specific Microsoft 365 Copilot Basic tenant (run the 2-minute smoke test in [`DEPLOYMENT.md`](DEPLOYMENT.md) after uploading).
  - Code Interpreter cannot write directly back to OneDrive or local disk; the human owner must open and review `LIVING_CONTEXT_updated.docx` in Word before saving over their file (enforcing the Human-in-the-Loop Gate).

---

## Licensing

Split by file function matching `FDE-Companion-AI` and `polymath-cartographer`:
- Runtime skill contracts, thin router instructions, conditional references, Python guard script, build scripts, and tests: **AGPL-3.0-only** ([`LICENSES/AGPL-3.0-only.txt`](LICENSES/AGPL-3.0-only.txt)).
- Explanatory documentation, starter templates (`.docx` & `.md`), deployment notes, and license inventory: **CC-BY-SA-4.0** ([`LICENSES/CC-BY-SA-4.0.txt`](LICENSES/CC-BY-SA-4.0.txt)).

See [`LICENSE.md`](LICENSE.md) and [`license-map.json`](license-map.json). No employer, platform vendor, or model-provider affiliation or endorsement is asserted.
