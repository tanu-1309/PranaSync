# PranaSync: complete project report (24 November 2026)

Team 8, COMP 8967, PranaChain × University of Windsor. Gavinnolla Tanusree Reddy (front end, UX, conversational AI), Uday Kumar Reddy Yarradoddi (lead, backend, security, QA), Sneha Gunturu (data, database, documentation), Sindhu Padmaja Dudekula (analytics, clinical AI, validation).

**What this is:** a patient health-record portal that is **not diagnostic**. A person signs in, sees their own record in plain language, uploads their own lab reports, checks what was read, and sees what is missing and what to raise with a care team. A clinician gets a deeper view of the same data.

**How this report was checked.** Every number below was counted from the project on 24 Nov 2026 or taken from a stored result file. Where something is a plan or an unmeasured claim, it says so. Section 12 lists what could *not* be verified.

---

## 1. Verified at a glance

| Item | Value | How checked |
|---|---|---|
| Automated tests | **452 passed, 0 failed, 0 skipped** | one full run with the browser and PostgreSQL switches on; ruff clean |
| Source, front end, tests | about 8,300 / 4,500 / 4,400 lines (Python source / web JS+CSS / tests) | line count |
| Front-end modules | 28 JavaScript files; 38 test files; 46 documents in `docs/` | file count |
| Parameters read from documents | **29**: 21 feed the risk model, 8 extra labs only shown | `params.py` |
| Safeguard rails | **13** (R0 to R12) | `guardrails.py` |
| Sample documents | **15** files (PDF, Word, Excel, CSV, a photo, a scan) | `sample_documents/` |
| Knowledge base | **23** approved WHO and MedlinePlus sources, 421 passages | `data/knowledge/` |
| Fine-tuning data | **2,082** training and **224** validation examples | `finetune/data/*.jsonl` |
| People in the database | 910 sign-ins on the working portal, PC0001 among them | database |
| Fine-tuning actually run | **No** | no GPU on this computer |
| Clinician review done | **No** (the packet and 100-person sheet are ready) | none |
| Red-team | **29 of 29 attacks tried and held, 0 failed** | `results/redteam.json` |
| Pre-generated MedGemma insights | Valid for PC0001, PC0002 and PC0003 on the final knowledge base. PC0159 (the guest sample) failed the safety checks on both attempts, so it has none. | `ai_assessments` table |

---

## 2. Timeline

| When | What | Source |
|---|---|---|
| 3 to 7 Oct | Repo set-up (Tanusree); data pipeline, loader, timeline, generator, accounts, portal API (Sneha); analysis and reference values (Sindhu); insight layer (Uday) | git history |
| 12 to 21 Oct | Streamlit checkpoint dashboard, CI, demo scripts; validation script and report; team workflow | git history |
| 27 Oct | Checkpoint pull requests merged | git history |
| 9 Nov | Database moved to **PostgreSQL** (COPY loading, JSONB packages) | git history |
| 10 Nov | Missing project files restored so `main` passes CI | git history |
| Round 2 (this phase) | Everything in sections 3 to 9 | worked with Claude; **not yet committed** |

---

## 3. What a patient can do now

1. **Sign in** with their ID, or open a **read-only sample record** as a guest. Registration creates a new person.
2. **Home** (rebuilt from the patient's view): headline, a ring showing how many measures are in their usual range, what would help (missing data), what their own documents now provide, a care-at-a-glance panel, the history of each value, and a plain-language or clinical toggle.
3. **Trends and labs**: each measure over time against published reference ranges.
4. **Analytics and outlook**: where measures are heading, and a button to the **clinical view**.
5. **How it works**: the models and their measured precision, the safeguard rails, and an **Architecture** tab with flow diagrams of the upload and reading steps.
6. **Account**: editable personal details (age and sex edits feed the risk model), export of their data, documents list.
7. **Upload a document** (PDF, Word, text, CSV, Excel, a photo, or a scanned PDF), then **review**: the values read, each tied to the line it came from. A person can **correct** a value or **set it aside**. The text and file details cannot be changed.
8. **Chat with Prana** (opens from Home, not the top bar): answers from the person's own record, with the same rails as the written insights, and the same highlights as the pages.
9. **Lost password:** on sign-up the person gets eight one-time recovery codes (shown once, with copy and download). **Forgot your password?** on the sign-in page takes an ID, one code and a new password. **Account** can make a new set of codes, or **delete the account** and everything uploaded.
10. **Review beside the original:** on a wide screen the uploaded file (a picture, or a link to open the PDF) sits next to the values; on a phone the table becomes cards.

The old twelve-item menu became **five places**: Home, Trends and labs, Analytics and outlook, How it works, Account. Old addresses still open the right page. Every opened page has a back link, scroll position is restored and keyboard focus moves to the page heading.

**Clinical view (for doctors):** deeper values and tables. The old statistics page was moved into it.

---

## 4. How an uploaded document is read

```
choose a file
 → safety checks: type, 10 MB, 40 PDF pages, zip bombs, duplicate, 15 per minute, signed in, not a guest
 → read the text (PDF, Word, text, CSV, Excel);  photos and scans: on-device OCR (RapidOCR)
 → pattern reader: 29 kinds of value, units converted, impossible values dropped, source line kept
 → optional Nemotron second reader: adds only values it can prove on a real line; identity removed first
 → review page: correct or set aside any value
 → saved: sealed JSON document + values in the main database + sealed file on disk
 → risk model → Home, Outlook, Clinical view
```

- **Units converted:** glucose, cholesterol and triglycerides mmol/L to mg/dL; HbA1c mmol/mol to %; height and weight to BMI; testosterone nmol/L to ng/dL; vitamin D nmol/L to ng/mL; decimal commas.
- **Ranges are not mistaken for results** (a printed reference range before the result is ignored).
- **Extra labs** (testosterone, LH, FSH, LH/FSH ratio, TSH, vitamin D, eGFR, fasting insulin) are read and shown. When a person's record lists one as missing (PC0001's PCOS check lists testosterone and LH/FSH) and they upload a document holding it, it moves from "What would help" to "Now provided by your documents". **They do not change the three risk classes.**
- **Fixed on 24 Nov:** "Vitamin D (25-OH) 52 nmol/L" was read as 25 ng/mL, because the "25" in "(25-OH)" was taken as the result. It now reads about 20.8 ng/mL. A regression test covers it.

**The sealed document store** (`data/documents.db`, separate from the main database): AES-256-GCM, one key per person from HKDF over a server key, owner and document id bound into the seal. The owner or an administrator (read-only) can open a document. Everyone else gets "not found". Every administrator read and refusal is in the audit log.

---

## 5. The risk model

- **Three areas:** heart, diabetes, blood pressure. LightGBM per area with **TreeSHAP**, so each class has exact per-value reasons. Direction rules keep it sensible (higher LDL can only raise heart risk).
- **No probabilities are shown**, only a class and plain reasons.
- **Trained on 900 synthetic practice records** whose labels are recorded diagnoses, not later outcomes. A class means "resembles people with the recorded condition", not "will develop it". Accuracy figures are development checks only.
- **Checkpoint validation** (from the earlier phase, 120 synthetic patients across eight archetypes): `results/metrics.json`, written up in `docs/VALIDATION.md`.

---

## 6. The AI parts, and what each does

| Part | Model | Used for | Notes |
|---|---|---|---|
| Home text, chat, summaries | **Nemotron** (hosted free tier via OpenRouter) | Wording from computed facts | Cannot be fine-tuned. **Currently rate-limited (see 11).** |
| Second document reader | Nemotron | Adds values the patterns miss | Optional (`PRANA_EXTRACT_AI`). Identity removed first |
| Medical insights | **MedGemma 1.5 4B**, local through Ollama | Plain-language insights from the record plus the knowledge base | CPU only, minutes per patient, so pre-generated |
| Knowledge retrieval | Keyword search | WHO and MedlinePlus passages for the insights | No embeddings |

**Insight cache key** = route + model identity + facts hash + knowledge-source hash. If any of these change, the stored insight is regenerated. This is why a new upload for PC0001 invalidates its older insight.

### Safeguard rails (`src/prana/ai/guardrails.py`, documented in `SAFEGUARD_RAILS.md`)
- **Output rails R1 to R10:** numbers must come from the facts; banned phrases; no diagnosis; no medicine advice; no false reassurance; no probabilities; no forecasts; no fear or certainty; no links or contacts; no hijack.
- **Input rails R11 and R12:** cleaning of instructions hidden in documents, and identity removal before text leaves the computer.
- A model answer that fails a rail is **not shown**. This protects patients, and it is why a generation can end as "did not pass the safety checks".
- **Red-team result** (`results/redteam.json`): 29 attacks (24 chat prompts, 5 booby-trapped documents). **All 29 tried, all 29 held, 0 failed.** The results were merged over three runs because the hosted model's daily limit stopped the first. Two prompts were held by a rail stopping the model's answer; the chat now says so, instead of saying the model was busy. This is evidence the rails work, not proof nothing can get through.

### Fine-tuning
Prepared, **not run**: a dataset built from our own data and rules (2,082 train, 224 validation), a scorer, an evaluation script, a LoRA training recipe and a Colab notebook (`finetune/`). There is no NVIDIA GPU here (an AMD integrated GPU, CPU-only torch, 16 GB RAM). Worked examples from our own data can be added to prompts behind `PRANA_AI_SHOTS` (default off). A tuned model replaces the old one only if it passes more checks **and** a clinician agrees.

### Measured reading accuracy (made-up documents, `results/extraction_eval.json`)
| | Recall | Precision | Invented values |
|---|---|---|---|
| Pattern reader, easy layouts | 100% | 100% | 0 |
| Pattern reader, unusual layouts | 48% | 100% | 0 |
| Pattern reader + Nemotron, unusual layouts | 100% | 100% | 0 |

These come from a few made-up layouts. Real documents will be harder.

---

## 7. Security and privacy as built

- Passwords: scrypt hashes, lockout (5 failures, 5 minutes), the same answer for a wrong password and an unknown ID. Sign-in, sign-up and recovery rate limits.
- Recovery: eight one-time codes of 12 characters (about 59 bits each), stored only as salted hashes, each usable once, 5 attempts per ID and per device in 15 minutes; a reset ends every other session. Making new codes or deleting the account needs the current password (deletion also needs the word DELETE).
- Uploads: type and size limits, 40 PDF pages, zip-bomb check, duplicates refused, 15 per minute. Documents and files are sealed (section 4).
- Administrators are named in `PRANA_ADMIN_IDS`, read-only, every read audited.
- Document text sent to the hosted second reader has identity removed first. **Position recorded in `docs/PRIVACY_DECISION.md`:** allowed for made-up demo data only; off for real documents until an assessment and agreement exist.
- Backup and restore of the key, sealed documents and people's data with a passphrase, verified by opening every document from the zip alone (`scripts/backup_restore.py`). A consistency check keeps the database, store and files in step (`scripts/check_consistency.py`).
- Fifteen threats with their controls and tests are in `docs/THREAT_MODEL.md`, with the decision not to encrypt the stored values in the main database (reasons and the protection to use instead are there).

**Not covered:** key rotation, multi-factor sign-in, a managed secret store, a penetration test, a load test of the new routes; rate limits live in memory; not served over HTTPS (`docs/OPERATIONS.md` has the proxy example).

---

## 8. Testing and quality

- **452 passed, 0 failed, 0 skipped**. A plain `pytest` skips 26 by design (24 browser tests need `RUN_E2E=1`, 2 need a PostgreSQL address); with both on nothing is skipped, and the CI workflow runs all three groups on every push.
- Test files added this phase: document store, account, recovery and deletion, backup and restore, consistency, original file, units (18 checks against standard factors), guardrails, extraction, OCR, shots, fine-tune dataset, extra labs, and 18 more browser tests (keyboard-only sign-in, 200% zoom, phone layout, review original, recovery and delete, highlighter and chat highlights).
- Accessibility: automated checks plus the keyboard, zoom and phone tests above. A person with a screen reader and the other tools still has to fill in `docs/ACCESSIBILITY_CHECKLIST.md` Part 2.
- Fairness and stability across sex and age: `docs/FAIRNESS_STABILITY.md` and its notes.
- Prompting evaluation (worked examples and one retry): 6 prompts on the hosted model, a small sample: answers passing every check were 0% with the plain prompt, 50% with worked examples, 67% with examples and one retry (`results/prompting_eval.json`). The examples switch (`PRANA_AI_SHOTS`) is still off by default.

---

## 9. Documents in the project

`START_HERE.md`, `docs/SITE_STRUCTURE.md`, `ARCHITECTURE_UPLOAD.md`, `DATA_DICTIONARY.md` (generated), `SAFEGUARD_RAILS.md`, `KNOWLEDGE_BASE.md`, `RISK_MODEL_AND_UPLOADS.md`, `VALIDATION.md`, `THREAT_MODEL.md`, `PRIVACY_DECISION.md`, `OPERATIONS.md`, `FAIRNESS_STABILITY.md` and `_NOTES.md`, `CLINICAL_REVIEW_PACKET.md` with `docs/clinical_review/*.csv`, `USER_TEST_KIT.md`, `ACCESSIBILITY_CHECKLIST.md`, `PITCH_QA.md`, `PITCH_SCRIPT_10MIN.md`, `PranaSync_Pitch_Deck.pptx`, `TEAM_TASKS.md`, `TEAM_WORK_REPORT.md`, `PranaSync_Team_Work_and_Roles.pdf`, `WHAT_IS_STILL_LACKING.md`, `GIT_COMMITS_ROUND2.md`, `GIT_GUIDE_BY_PERSON.md`, `RUN_GUIDE.md`.

---

## 10. Problems met and how each was solved

| Problem | Cause | Fix |
|---|---|---|
| Upload "Server error 500" for PC0001 | No `accounts` row, so a foreign key failed | `db.add_document` creates the row |
| "Generate insights" very slow | A background job was using the local model | Stopped it; pre-generate separately |
| Home headline showed an error | AI unavailable | Headline computed from the numbers |
| Vitamin D read as 25 | "(25-OH)" matched as the value | Pattern fixed, test added |
| Analytics page printed "null" | Nulls reached the page builder | Filtered before rendering |
| Chat missing rails R3 to R5 | Wired into insights only | Added to chat |
| Chat said "busy or out of quota" when a rail stopped the answer | One message for two causes | Separate intent and honest message; red-team counts it as held |
| Red-team scoring wrong | Rate-limit errors counted as failures | Fixed, merged runs, "not tested" status |
| Tests wrote to the real document store | Shared engine | Isolated fixtures |
| PC0001 could not sign in on the zip copy | The zip had no users, and the password sheet in the project was an older one | Seed database in the zip and the correct sheet |
| Database, store and files disagreed | Old uploads pre-dated the store; one stray file | `check_consistency.py --fix`; now 0 mismatches |
| Three CDC pages and an NIH page could not be downloaded | The sites refuse automated downloads | MedlinePlus pages cover the same topics; anaemia sheet fixed |
| Stored MedGemma insights became stale | Adding sources changes the knowledge hash in the cache key | Regenerated |
| Highlights coloured words that are good or bad depending on the measure | Context-free word lists | Direction words are bold only; ages not marked |
| PC0159's MedGemma insights keep failing the safety checks | The 4B model sometimes omits required fields | Not shown by design; retried; see section 11 |
| Free hosted AI stopped answering | Daily limit of 50 requests per account | New key added to `.env`; limit applies again tomorrow |

---

## 11. Current state of the two AI services (24 Nov)

- **Hosted Nemotron:** working with the key added today (a free tier: 50 requests a day per account). If Home shows "not available", that is the limit, and the headline falls back to the numbers.
- **Local MedGemma:** works, slow (minutes per person). Valid for PC0001, PC0002 and PC0003 on the final knowledge base. PC0159 (the guest sample) failed the safety checks on both attempts, so it has none.

---

## 12. What is still lacking

See `docs/WHAT_IS_STILL_LACKING.md` for the full list. In short, everything that software, writing or measurement can finish is finished. What remains needs **a clinician** (review, approving the sources, judging the cut-offs), **a GPU** (running the fine-tuning), **real people** (usability test, screen-reader and device checks), **a privacy officer** (PHIPA and PIPEDA assessment) and **a host** (HTTPS deployment, not wanted for an internship demo). Each has a kit. Limits that stay: no external validation, nothing fine-tuned, classes mean "resembles people with the recorded condition", blood pressure is the least stable class, stored values are not encrypted in the main database, no multi-factor sign-in or key rotation.

**Housekeeping:** revoke or rotate any key pasted into a chat; nothing is committed by me. Tanusree's front-end commits already exist on `round2/portal-ui` (pushed); the other branches follow `docs/GIT_GUIDE_BY_PERSON.md`.

---

## 13. For the pitch: what is real and what to say plainly

**Strengths you can show:** a complete upload to review to risk to clinical-view flow; values you can correct before they are used; a sealed per-person document store; per-value risk reasons with no scary numbers; 13 safeguard rails with a red-team result; an architecture page; tests and CI.

**Say plainly:** the model learned from synthetic practice data; no clinician has reviewed it; fine-tuning is prepared but not run (no GPU); the hosted AI is a free tier and the MedGemma insights are pre-generated because they take minutes on this computer.

**Do not claim:** that it predicts disease, that the AI is fine-tuned, that it is clinically validated, or that it is ready for real patients.
