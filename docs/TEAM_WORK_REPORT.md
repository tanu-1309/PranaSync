# Team work report: what each person did, changed, still owes, and what they used

Written 24 November 2026 for PranaSync (Team 8, COMP 8967, PranaChain × University of Windsor).

**How to read this honestly.**
- *Before (October to early November)* comes from the GitHub history and `TEAM_ROLES.md`, `TEAM_WORK_SPLIT.md`, `SNEHA_FUTURE_PLAN.md`. Those are facts.
- *Round 2 (this phase)* was **written in working sessions with Claude** and is planned to be committed by each owner from their own account (`GIT_COMMITS_ROUND2.md`). **Nothing is committed or pushed yet.** The split below is *ownership*, so each person can explain and defend their part. It is not a record of who typed it. Each person must read their own part before presenting it.
- *Hurdles* lists the problems recorded in this project's work. Personal obstacles that only a teammate knows (time, access, illness, exams) are marked **"confirm with them"** and left blank on purpose, not invented.

---

## 1. Uday Kumar Reddy Yarradoddi: team lead, backend, security, QA

### Before
- Merged the first checkpoint pull requests (data pipeline, validation doc, portal API) on 27 Oct and built the **insight layer** (7 Oct, `feat: add insight layer, context linking, and pipeline`): history linking, evidence, missing-data detection, explanation, pipeline (`src/prana/insight/`).
- Owned the plan, limits and demo guide, the portal shell and sign-in screen, and the QA role: `tests/conftest.py`, `test_api.py`, `test_security.py`, `test_e2e.py`, `scripts/qa_audit.py`, CI, `QA_AUTOMATION.md`.
- Sign-in security: scrypt password hashes, lockout, session versioning (`src/prana/api/auth.py`, written earlier under Sneha's PR, then owned here).

### Updated in round 2
| Area | What changed | Files |
|---|---|---|
| Sealed document store | A separate database for uploaded documents. One JSON document per upload, sealed with AES-256-GCM, a key per person derived by HKDF. Owner and document id are bound into the seal. Only the owner or an administrator (read-only) can open it. Everyone else gets "not found". Administrator reads are audit-logged | `src/prana/data/docstore.py` |
| Database | `profiles` table, `document_observations`, `replace_observations`, `get_document`. Fixed the **500 on upload** for dataset patients (PC0001 had no `accounts` row, so a foreign key failed) | `src/prana/data/db.py` |
| Portal API | Register, upload (threadpool, so slow reads do not block), review values, profile, export, clinical data, administrator routes, `/api/models` | `src/prana/api/risk_routes.py`, `account_routes.py`, `server.py` |
| Security | Rate limits on uploads and sign-ups; admin list in `PRANA_ADMIN_IDS`; audit events (`admin_document_view`, `admin_denied`, `profile_edit`, `document_values_reviewed`) | `docstore.py`, `risk_routes.py` |
| QA / CI | `tests.yml` workflow, ruff settings, new tests (document store, account, guardrails, extra labs, OCR, extraction), browser tests rewritten for the five-place layout | `.github/workflows/tests.yml`, `ruff.toml`, `tests/` |
| Config | `.env.example`, `.gitignore` (keys, uploads, password sheets), `requirements.txt` (cryptography, OCR, PDF libraries) | root |

Latest suite result: **387 passed, 25 skipped, 0 failed**, ruff clean.

### Technologies
Python 3.12, FastAPI, Starlette sessions, SQLAlchemy 2 Core, PostgreSQL 16 (pgserver on port 5433) with SQLite fallback, `cryptography` (AES-GCM, HKDF), scrypt, pytest, Playwright (browser tests, run with `RUN_E2E=1`), GitHub Actions, ruff.

### Hurdles faced (project record)
- Upload returned **HTTP 500** for dataset patients (missing `accounts` row). Fixed in `db.add_document`.
- Tests wrote into the **real** document store. Fixed with isolated fixtures and one orphan row removed.
- Old browser tests expected the old twelve-page layout, and the chat test raced replies. Rewritten and fixed.
- PostgreSQL stops after every restart and must be started by hand (`python scripts/pg_local.py start`).
- Confirm with them: anything else.

### Status now

Everything software, writing or measurement can finish is done (see `TEAM_TASKS.md`). What remains needs someone else: HTTPS and a deployed server (needs a host); Multi-factor sign-in and key rotation (future work).

### Suggested improvements
Key rotation with re-sealing, an administrator screen, a person-visible "who viewed my documents" log, dependency scanning (`pip-audit`), load tests on the new routes.

---

## 2. Gavinnolla Tanusree Reddy: front end, UX, conversational AI

### Before
- Set up the repo (package skeleton, config helper, requirements, pytest settings, gitignore, Makefile, run guide) from 3 to 5 Oct.
- Built the **Streamlit checkpoint dashboard** (12 Oct), CI and one-command demo scripts (13 Oct), dashboard screenshots, the validation report with metrics and figures (20 Oct), the team workflow document (21 Oct). The dashboard was later replaced by the portal.
- Built the patient portal pages (`web/js/app.js`, `ui.js`, `record.js`, `outlook.js`, `glance.js`, `hero.js`, `charts.js`), the landing and sign-in screens, the look and feel (`web/css/`), and **Prana**, the chat assistant (`src/prana/ai/chat.py`, `llm.py`, `web/js/chat.js`).
- Restored missing project files so `main` passed CI (10 Nov).

### Updated in round 2
| Area | What changed | Files |
|---|---|---|
| Structure | Twelve menu items became **five places**: Home, Trends and labs, Analytics and outlook, How it works, Account. Old addresses still open the right page. Clearer link names, a back link on every opened page, scroll restore, focus moved to the page heading | `web/js/app.js`, `hubs.js` |
| Home | Rebuilt from the patient's view: headline, ring ("24 of 28 in usual range"), what would help, what is provided by your documents, care at a glance, values history. **Today:** when the AI is unavailable the headline now shows a plain number-based line instead of an error | `homeparts.js`, `hero.js`, `record.js`, `web/css/home.css` |
| Upload and review | Upload flow, and a **review page** where only extracted values can be corrected or set aside, with the line each came from | `review.js` |
| Account | Editable details, export, structured sections | `account.js` |
| Clinical view | Doctor view with the deeper numbers and tables. The statistics page moved into it | `clinical.js`, `analytics.js` |
| How it works | Models and their precision, safeguard rails table, red-team line, and an **Architecture** tab with flow diagrams | `models.js`, `architecture.js` |
| Highlighting | A safe highlighter for values, measures and direction words; same for insight text | `highlight.js` |
| Chat | "Chat with Prana" removed from the top bar; chat applies rails R3 to R5 | `chat.js` |

### Technologies
Plain ES modules (no framework), hash routing, SVG for charts and the ring, CSS custom properties, Playwright (Chromium and Edge), axe-style automated accessibility checks, Streamlit (old checkpoint only).

### Hurdles faced (project record)
- JavaScript bugs: a name shadowed (`hl` in `record.js`) and the analytics page printed a literal "null". Both fixed.
- Chat test race and stale `#/statistics` links after the restructure. Fixed.
- The hosted AI refusing requests (HTTP 429) makes Home show "not available". Mitigated today with a number-based headline.
- Confirm with them: anything else.

### Status now

Everything software, writing or measurement can finish is done (see `TEAM_TASKS.md`). What remains needs someone else: Usability test with real people (needs people); Accessibility by person (needs a person).

### Suggested improvements
Live document preview next to values, a first-run walkthrough, larger-text mode, plain-language reading-level check on every card, English only today, so plan a second language.

---

## 3. Sneha Gunturu: data, database, documentation

### Before
- Wrote the whole **data pipeline** (6 to 7 Oct): column map for the 11-sheet workbook, loader with cleaning and plausibility checks, unified patient timeline, synthetic workbook generator with planted patterns, data profiling, loader tests.
- Wrote accounts, the account-creation script (random passwords), and the first portal API and launcher.
- **Moved the database to PostgreSQL** (9 Nov, merged as pull request 10): COPY loading and JSONB packages, replacing the earlier storage layer.
- Wrote the validation document and owns README, run guide, demo guide, limitations, architecture, plan, team docs, demo scripts, video and slides.
- Her earlier plan (`SNEHA_FUTURE_PLAN.md`) set the data dictionary and ER diagram for 14 Nov, then a `patient_inputs` table for 26 Nov. **That second item was superseded**: uploads now store values as `observations` tied to documents, with a review step.

### Updated in round 2
| Area | What changed | Files |
|---|---|---|
| Knowledge base | 25 approved WHO and MedlinePlus sources with licence and approver recorded, 421 searchable passages, fetch and ingest helpers. Added nih.gov and medlineplus.gov | `config/knowledge_sources.yaml`, `scripts/fetch_medical_sources.py`, `fetch_who_factsheets.py`, `data/knowledge/` |
| Sample documents | **15** made-up reports (PDF, Word, Excel, CSV, a photo, a scan) with README, including the **H1 PCOS hormone panel** (testosterone, LH, FSH) for PC0001's missing labs | `scripts/make_sample_documents.py`, `sample_documents/` |
| Data dictionary | Generated from the code so it cannot drift: every table, the sealed JSON document, 29 parameters (21 for the risk model, 8 extra labs), unit conversions | `scripts/make_data_dictionary.py`, `docs/DATA_DICTIONARY.md` |
| Documents | Site structure, upload and OCR flow, safeguard rails, "what is still lacking", pitch Q and A, team tasks, git guides, pitch deck | `docs/`, `START_HERE.md` |

### Technologies
PostgreSQL 16 (COPY, JSONB), SQLAlchemy 2 Core, pandas and openpyxl (workbook), PyYAML config, Markdown, python-pptx (deck), pgserver, YAML manifests, a keyword retriever over the knowledge base.

### Hurdles faced (project record)
- Four knowledge sources could not be fetched: WHO anaemia, two CDC pages, an NIH vitamin D page.
- The 20-slide deck and 10-minute script still describe the **old** risk estimate and know nothing of uploads, review, clinical view, document store or Architecture.
- `PRESENTATION_TEAM_SPLIT.md` is out of date; `TEAM_TASKS.md` replaces it.
- The extracted copy on another computer started with an **empty database** (no users), so PC0001 sign-in failed. Needs a one-command setup that works on a clean machine.
- Confirm with them: anything else.

### Status now

Everything software, writing or measurement can finish is done (see `TEAM_TASKS.md`). What remains needs someone else: Clinician as approver of the sources (needs a clinician); Real de-identified layouts (needs documents).

### Suggested improvements
ER diagram image in the docs, a seeding script that creates sample users on a fresh install, a short demo video of upload to review to Home, scripted backup and restore (`pg_dump`).

---

## 4. Sindhu Padmaja Dudekula: analytics, clinical AI, validation

### Before
- Built the **analysis layer** (6 Oct): baselines, trend and change point, pattern rules, reference values (`src/prana/analysis/`), scenarios and reference-range configs.
- Wrote the **validation script** against ground truth (16 Oct), the forecast back-test, and the reference and portal API tests with reference docs (27 Oct).
- Owns forecasts, risk, recommendations and outlook (`src/prana/ai/forecast.py`, `risk.py`, `recommend.py`, `outlook.py`), `VALIDATION.md` and `REFERENCE_VALUES.md`.

### Updated in round 2
| Area | What changed | Files |
|---|---|---|
| Risk model | Explainable three-area model (heart, diabetes, blood pressure): LightGBM per area with **TreeSHAP**, direction rules (for example higher LDL can only raise heart risk), 21 parameters, no probabilities shown, only classes with plain reasons | `src/prana/risk/` (`params.py`, `features.py`, `model.py`, `service.py`), `scripts/train_risk_model.py` |
| Reading documents | Pattern reader (unit conversion, ranges not mistaken for results, decimal commas, PDF table stitching), **OCR** for photos and scans (RapidOCR, pypdfium2), optional **Nemotron second reader** that only adds values provable on a real line, identity removed first | `extract.py`, `ocr.py`, `extract_ai.py`, `review.py` |
| Extra labs | Testosterone, LH, FSH, LH/FSH ratio, TSH, vitamin D, eGFR, fasting insulin are read and shown and clear "what is missing". They do **not** change the risk classes. **Fixed today:** the "25" in "Vitamin D (25-OH)" was read as the result | `params.py` (`EXTRA`), `extract.py`, `tests/test_extra_labs.py` |
| Medical insights | MedGemma insights with plain-language prompt, knowledge retrieval, insight cache keyed by facts, model and knowledge hash | `src/prana/ai/analytics_ai.py`, `medical_explain.py`, `medgemma.py` |
| Safeguard rails | R0 to R12: numbers come from facts, banned phrases, no diagnosis, no medicine advice, no false reassurance, no probabilities, no forecasts, no fear or certainty, no links or contacts, hijack, plus document-injection cleaning and identity removal. Red-team script | `src/prana/ai/guardrails.py`, `scripts/redteam_ai.py`, `docs/SAFEGUARD_RAILS.md` |
| Fine-tuning | 2,082 training and 224 validation examples built from our own data, scorer, evaluation, LoRA recipe, Colab notebook, and worked examples behind `PRANA_AI_SHOTS` (default off). **Nothing has been trained** | `finetune/`, `src/prana/ai/shots.py` |
| Measurement | Extraction evaluation: pattern reader on easy layouts 100% recall, unusual layouts 48%, with Nemotron 100% (made-up documents, zero invented values) | `scripts/eval_extraction.py` |

### Technologies
LightGBM, SHAP (TreeSHAP), scikit-learn, pandas, NumPy, RapidOCR (ONNX), pypdfium2, Ollama running MedGemma 1.5 4B on CPU, OpenRouter (Nemotron, free tier), PyTorch, PEFT/LoRA recipe (not run), Google Colab notebook, pytest.

### Hurdles faced (project record)
- **No NVIDIA GPU** (AMD iGPU, CPU-only torch, 16 GB RAM), so fine-tuning cannot run here. A Colab notebook is provided instead.
- MedGemma on CPU takes **minutes per patient** (PC0002 took 219 s, PC0003 362 s), so insights are pre-generated.
- The hosted Nemotron free tier hit HTTP 429. The account has used its **50 free requests per day** (shared across all free models), resetting 00:00 UTC. Live red-team and prompting evaluations are incomplete: 17 of 17 testable attacks held, 12 untested.
- Red-team scoring errors (429 counted as failures; a refusal flagged as diagnosis). Fixed and re-scored.
- Regex and code bugs: a `\b` turned into a backspace in the dataset builder, a shadowed `text` broke BMI. Fixed.
- MedGemma ignored the `**` highlight-mark instruction. Auto-highlighting covers it.
- Confirm with them: anything else.

### Status now

Everything software, writing or measurement can finish is done (see `TEAM_TASKS.md`). What remains needs someone else: Clinical review itself (needs a clinician); Run the fine-tuning (needs a GPU); Score the insights (needs an expert).

### Suggested improvements
Confidence intervals on the validation figures, calibration plots, embedding-based retrieval instead of keywords, a small human-rated test set for the insights, tracking model and knowledge-base versions in each stored insight.

---

## Together
- **Order:** Uday's key, security and privacy decisions, and Sindhu's clinical review come first, because they decide whether this could ever be shown to real patients.
- **Before the client demo:** Sneha updates the slides and script, Tanusree runs the user test, and the team does one full run-through (upload, review, Home, Outlook, clinical view, Architecture).
- **Definition of done:** a test or written check, a green suite, and a named reviewer for anything touching patient data.
- **Housekeeping:** revoke or rotate any keys and tokens pasted into earlier chats (Hugging Face, OpenRouter, Gemini), and the local PostgreSQL password that appeared once in command output.
