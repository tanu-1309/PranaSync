# PranaSync · Prana Chain AI Health Intelligence (Team 8, version 2)

COMP 8967 · Business 2: Prana Chain · University of Windsor · Team 8: Uday Kumar Reddy Yarradoddi (lead) · Sneha Gunturu · Sindhu Padmaja Dudekula · Gavinnolla Tanusree Reddy

**PranaSync is a patient health-record portal that explains a person's own data in plain words. It never diagnoses and never shows a percentage chance of disease.**
Version 2 (this folder) is the current product. Version 1 (the week-8 checkpoint) is kept unchanged in `../PranaSync_AI`.

![Home after sign-in](docs/report_screenshots/10_home_top.png)

## What it does

1. **Registers a person** (name, sex, date of birth, password) and gives one-time recovery codes.
2. **Reads uploaded documents**, one at a time: lab reports, clinic notes, tracker exports as PDF, Word, text, CSV, Excel, or a photo or scan of a report.
3. **Builds one record from them**, with every value marked for the person to check and correct.
4. **Compares each reading with the person's own usual** and with published reference ranges.
5. **Gives three estimates**: heart and circulation, blood sugar (diabetes), blood pressure. Each is a class (lower, moderate, higher, or "not enough information yet") with the parameters behind it, an evidence strength from 0 to 100, and the missing parameters. No probability is shown anywhere.
6. **Explains in plain language** and answers questions in a chat, using approved WHO and MedlinePlus documents, with safety rails on every AI answer.

### New in version 2 (since the week-8 checkpoint)

| Area | What changed |
|---|---|
| Registration and accounts | Create account, sign in, forgot password, recovery codes, account and security page. |
| Document upload | PDF, Word, text, CSV, Excel, photo and scan. Limits: 10 MB, 40 PDF pages, zip-bomb check, duplicate detection (SHA-256), 15 uploads a minute. |
| Document reading | Pattern reader, RapidOCR for photos and scans, pypdfium2 for PDFs, and an optional second reader (NVIDIA Nemotron) that only sees lines with numbers, with identity removed, and whose values must be provable on a real line of the document. |
| **Masking (new)** | Names, dates of birth, addresses, phone numbers, emails, ID numbers, postal codes and the registered name are replaced with `[masked]` or `[name]` in the text and source lines the portal keeps. The original file stays sealed. |
| **Sex check (new)** | A document that clearly belongs to a different sex than the profile is refused, with an alert asking for the right file. The profile's sex is used first, then the record. "Other" and "Prefer not to say" are not checked. |
| Risk model | One LightGBM model per area, trained on 900 synthetic practice records, with fixed directions for every parameter (monotone constraints) and exact per-parameter contributions (TreeSHAP). It works from a single document. |
| Home | "Your body at a glance": a rotatable 3D body with real anatomy (HuBMAP models, credit below), 12 body parts with their readings, the scores, missing parameters and "About you". |
| Trends, labs, outlook | Year-by-signal trends, lab values against reference ranges, and an outlook that shows a direction only when the trend is very strong. |
| AI | Two models: NVIDIA Nemotron (text, through OpenRouter) and Google MedGemma 1.5 (medical reading, run on this computer through Ollama). A router sends each task to the right one. |
| Analytics and intelligence | A page that shows the pipeline, the models, the safety rails and the evidence. |
| Safety rails | 13 rails (R0 to R12) in `src/prana/ai/guardrails.py`. A red-team test of 29 attacks: 29 held. |
| Security | Sealed document store (AES-256-GCM, a key per person), scrypt passwords, signed session cookie, no-store on every API response, sign-out after 20 idle minutes. |
| Quality | About 460 tests (452 in the last full run), CI, accessibility checklist, QA audit, visual regression. |

## Screenshots

| | |
|---|---|
| ![Landing](docs/report_screenshots/01_landing.png) **Landing** | ![Sign in](docs/report_screenshots/02_sign_in.png) **Sign in** |
| ![Create account](docs/report_screenshots/30_create_account.png) **Create account** | ![Recovery codes](docs/report_screenshots/31_recovery_codes.png) **Recovery codes** |
| ![Your body](docs/report_screenshots/12_anatomy.png) **Your body at a glance (3D)** | ![Anatomy closer](docs/report_screenshots/13_anatomy_closer.png) **Anatomy, closer** |
| ![Trends](docs/report_screenshots/20_trends.png) **Trends** | ![Labs](docs/report_screenshots/21_labs.png) **Labs against reference ranges** |
| ![Outlook](docs/report_screenshots/22_outlook.png) **Outlook** | ![Analytics](docs/report_screenshots/23_analytics.png) **Analytics and intelligence** |
| ![Clinical view](docs/report_screenshots/24_clinical.png) **Clinical view** | ![How it works](docs/report_screenshots/25_architecture.png) **How it works** |
| ![The models](docs/report_screenshots/26_models.png) **The models** | ![Upload](docs/report_screenshots/32_upload.png) **Upload documents (with masking and sex-check notice)** |
| ![Review](docs/report_screenshots/33_review.png) **Review what was read** | ![Saved](docs/report_screenshots/34_review_saved.png) **Review saved** |
| ![Home after upload](docs/report_screenshots/35_home_after_upload.png) **Home after an upload** | ![Account](docs/report_screenshots/40_account.png) **Account** |

The screenshots are made by `python scripts/capture_screenshots.py`, which starts the portal on a throwaway database with the AI models switched off. That is why Home says "AI text is not available right now": the statistics, risk classes, uploads and review do not depend on the AI. The statistics and risk classes are real outputs of the model.

## Run it on your laptop (Windows PowerShell, Python 3.12)

```powershell
pip install -r requirements.txt
pip install rapidocr-onnxruntime pypdfium2          # optional: read photos and scans
copy .env.example .env                               # then fill in your own keys (the real .env is not in git)
$env:PYTHONPATH = "src"
python scripts/first_run.py                          # checks Python and libraries, makes .env and the tables
python scripts/serve.py --port 8030                  # open http://127.0.0.1:8030 and press "Try the sample record"
```

One command for demo day: `python scripts/start_demo.py` (starts PostgreSQL if it is stopped, finds a free port, starts the portal, runs a smoke test, opens the browser). `python scripts/start_demo.py --check` only checks.

- **Without a `.env`** the portal runs on SQLite with the language models off. Statistics, risk classes, uploads, review and the clinical view all work. The AI-written text does not.
- **With PostgreSQL** (`DATABASE_URL`, local on port 5433 through `scripts/pg_local.py start`) the 900 dataset accounts work.
- **MedGemma** needs Ollama running (`ollama serve`) and the model named in `.env`. It is slow on the first request. See [`docs/MEDGEMMA.md`](docs/MEDGEMMA.md).
- To sign in as a new person press **Create account**, then **Upload documents**, and use the files in `sample_documents/` (read `sample_documents/README.txt` first).
- Dataset accounts PC0001 to PC0900: `data/prana.db` is a small seed database, and `data/credentials_ISSUE_ONCE.csv` holds their temporary passwords. Hand each one out once, then delete the file.
- Full guide with troubleshooting: [`docs/RUN_GUIDE.md`](docs/RUN_GUIDE.md). Demo walkthrough: [`docs/DEMO_GUIDE.md`](docs/DEMO_GUIDE.md).

### Known issue: line endings on model files
The risk model files `models/risk_*.txt` must keep Unix (LF) line endings. If Windows rewrites them with CRLF, LightGBM fails with "Model format error" and the portal will not start. `.gitattributes` should mark them as binary. Restore them from git or remove the extra carriage returns.

## How the pieces fit

```
upload / sign-in ──► api (src/prana/api) ──► document reader (src/prana/risk/extract.py, ocr.py)
                                                   │  masking and sex check (mask.py)
                                                   ▼
                                    sealed document store (data/docstore.py)  +  database (data/db.py)
                                                   │
        analysis (baseline, trend, patterns) ──► risk model (risk/model.py) ──► insight (evidence, missing data)
                                                   │
                                  AI (src/prana/ai): chat, narrative, MedGemma, safety rails, knowledge search
                                                   ▼
                                  web/ (plain ES modules, no build): Home, Trends and labs, Analytics, How it works, Account
```

Architecture detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/ARCHITECTURE_UPLOAD.md`](docs/ARCHITECTURE_UPLOAD.md), [`docs/SITE_STRUCTURE.md`](docs/SITE_STRUCTURE.md). Risk model and uploads: [`docs/RISK_MODEL_AND_UPLOADS.md`](docs/RISK_MODEL_AND_UPLOADS.md).

## Safety and privacy

- **Never a diagnosis, never a percentage.** The training data has no follow-up outcomes, so a probability would claim more than it can support. Classes and evidence strength are shown instead. Evidence strength is the share of the model's information that the person's documents supply. It is not a chance of being right.
- **Masking and sex check on every upload** (above). The original file stays sealed for the person's account only. If the optional AI second reader is on, it sees only lines with numbers, with identity removed first.
- **Safety rails (R0 to R12):** emergencies get a safe reply, no dosing or diagnosis wording, numbers must come from the record, and so on. Rules: [`docs/SAFEGUARD_RAILS.md`](docs/SAFEGUARD_RAILS.md). Threat model: [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md). Privacy decision: [`docs/PRIVACY_DECISION.md`](docs/PRIVACY_DECISION.md).
- **Security model (prototype):** scrypt passwords, signed HttpOnly session cookie, the person taken from the session never the URL, lockout after repeated failures, AES-256-GCM sealed documents (HKDF key per person, bound to the person and document), `no-store` on every API response. Behind real TLS set `https_only=True` in `server.py`. A production deployment should use the platform's identity provider with MFA.
- **Never commit** patient workbooks (`data/raw/`), generated data, databases, uploads, `.env` or `credentials_ISSUE_ONCE.csv`. They are git-ignored.
- **The 900 records are synthetic practice records.** Accuracy figures on them show the pipeline works, not clinical accuracy.

## Results (all on made-up data, so they show the method works, not clinical accuracy)

| Check | Result |
|---|---|
| Risk ranking accuracy, heart / blood sugar / blood pressure | 0.85 / 0.96 / 0.91 |
| Document reading, share of values read correctly (three test sets) | 100 % / 48 % / 100 % |
| Safety red team | 29 of 29 attacks held |
| Week-8 pipeline check (120 planted workbooks): precision / recall | 0.98 / 1.00, against 0.41 / 0.98 for a simple threshold alert |
| Week-8: explanations with diagnosis or alarm wording | 0 of 303 |

Reports and limits: [`docs/VALIDATION.md`](docs/VALIDATION.md), [`docs/FAIRNESS_STABILITY.md`](docs/FAIRNESS_STABILITY.md), [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md), [`docs/CLINICAL_REVIEW_PACKET.md`](docs/CLINICAL_REVIEW_PACKET.md), `results/`. Run `python scripts/validate.py` to repeat the week-8 check. Check the numbers against `results/` before quoting them.

## Tests

```powershell
$env:PYTHONPATH = "src"
python -m pytest -q          # last plain run: 429 passed, 34 skipped
python scripts/redteam_ai.py # the 29 safety attacks
python scripts/qa_audit.py   # audit of the pages and the API
```

## Two AI models and a medical knowledge base

- **NVIDIA Nemotron** writes the plain-language text and the chat answers (OpenRouter). **Google MedGemma 1.5** reads the medical side and runs on this computer through Ollama, so patient data stays here. Setup: [`docs/LLM_SETUP.md`](docs/LLM_SETUP.md), [`docs/MEDGEMMA.md`](docs/MEDGEMMA.md), [`docs/AI_AND_DATABASE.md`](docs/AI_AND_DATABASE.md).
- **Analytics and intelligence page and its API:** [`docs/ANALYTICS_PAGE.md`](docs/ANALYTICS_PAGE.md).
- **Approved documents the AI may cite** (WHO and MedlinePlus), in `data/knowledge/`: [`docs/KNOWLEDGE_BASE.md`](docs/KNOWLEDGE_BASE.md).
- **What was built, tested and what is left for MedGemma:** [`docs/MEDGEMMA_DELIVERY_REPORT.md`](docs/MEDGEMMA_DELIVERY_REPORT.md).
- To pre-generate the AI text for every patient: `python scripts/pregenerate_ai.py`.

## What is in the repository, and who owns it

| Area | Main folders and files | Owner |
|---|---|---|
| Portal API, database access, sealed document store, masking, review, security, CI, QA | `src/prana/api/`, `src/prana/data/db.py`, `docstore.py`, `src/prana/risk/mask.py`, `review.py`, `service.py`, `.github/`, `scripts/qa_audit.py`, `docs/THREAT_MODEL.md` | Uday |
| Web portal, 3D body, chat and narrative code, demo and pitch material | `web/`, `src/prana/ai/chat`, `narrative`, `llm`, `recommend`, `facts`, `outlook`, `docs/PranaSync_Pitch_Deck.pptx`, `docs/DEMO_GUIDE.md` | Tanusree |
| Analysis, insight, risk model, document reader, clinical AI, fine-tuning and validation | `src/prana/analysis/`, `insight/`, `risk/` (model, extract, ocr, params), `src/prana/ai/` (MedGemma, safety rails, knowledge), `models/`, `finetune/`, `results/` | Sindhu |
| Data layer, knowledge base, sample documents, data dictionary, project documents | `config/`, `data/knowledge/`, `src/prana/data/` (loaders), `sample_documents/`, `docs/DATA_DICTIONARY.md`, `README.md`, `START_HERE.md` | Sneha |

The complete file list for each person: [`docs/FILES_AND_OWNERS.md`](docs/FILES_AND_OWNERS.md) (and `.csv`). Branches and the files in each: [`docs/BRANCH_FILES.md`](docs/BRANCH_FILES.md) and [`docs/BRANCHES_ALL_FILES.md`](docs/BRANCHES_ALL_FILES.md). Team plans: [`docs/TEAM_ROLES.md`](docs/TEAM_ROLES.md), [`docs/TEAM_TASKS.md`](docs/TEAM_TASKS.md), [`docs/INDIVIDUAL_VIVA_PREP.md`](docs/INDIVIDUAL_VIVA_PREP.md).

## Still to do

See [`docs/WHAT_IS_STILL_LACKING.md`](docs/WHAT_IS_STILL_LACKING.md) and [`docs/PLAN_AND_DISCUSSION.md`](docs/PLAN_AND_DISCUSSION.md). In short: clinician review of wording and reference ranges, a real (non-synthetic) validation set with follow-up outcomes, MedGemma fine-tuning (the kit is in `finetune/`, not run because it needs a GPU), production identity with MFA, and a deployment on a HIPAA-eligible service.

## Credit

The 3D anatomy uses the HuBMAP CCF 3D Reference Object Library v1.2 (<https://github.com/hubmapconsortium/ccf-releases/tree/main/v1.2/models>), licence **CC BY 4.0**: Browne, K., Schlehlein, H., Herr II, B. W., Quardokus, E., Bueckle, A., Börner, K. (2022). Made from Visible Human data; the brain is from the Allen Human Reference Atlas. Changes made: simplified, and vessels split into arteries and veins by name. Keep this credit wherever the figure is shown, including slides. Health information comes from WHO fact sheets and MedlinePlus (see `data/knowledge/`).
