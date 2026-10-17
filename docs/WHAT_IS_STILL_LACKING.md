# Status after the final build (24 November 2026)

Every task that software, writing or measurement can finish is finished and tested. What is left needs **a person with a qualification, a device or a decision that a program cannot supply**. Each of those has a ready-made kit so the work can start the day someone is found. Nothing below is claimed as done unless it says Done.

## Done in this build

| Item | State | Where |
|---|---|---|
| Password recovery (eight one-time codes, hashed, rate-limited), "Forgot your password?" screen | Done, tested (API and browser) | `account_routes.py`, `web/js/codes.js`, `tests/test_recovery_and_delete.py` |
| Delete my account (removes sign-in, details, files, sealed copies, values) | Done, tested | same |
| Key backup, restore and verify from the zip alone | Done, tested | `scripts/backup_restore.py`, `tests/test_backup_restore.py`, `docs/OPERATIONS.md` |
| Database, document store and files agree; old uploads moved into the store | Done: found 12 mismatches on the working database, fixed, now 0 | `scripts/check_consistency.py`, `tests/test_consistency.py` |
| One-command set-up on a clean computer, and a seed database in the zip so PC0001 to PC0900 can sign in | Done, tested on an extracted copy | `scripts/first_run.py`, `scripts/export_seed_db.py`, `scripts/make_final_zip.py` |
| Threat model; decision on encrypting values; privacy position for the hosted AI | Done (the privacy position is recorded for the team lead to confirm) | `docs/THREAT_MODEL.md`, `docs/PRIVACY_DECISION.md` |
| Skipped tests explained and switched on | Done: with the switches on nothing is skipped; CI runs them all (browser and PostgreSQL) | `docs/OPERATIONS.md`, `.github/workflows/tests.yml` |
| Review page: original file beside the values, cards on a phone | Done, tested | `risk_routes.py` (file route), `review.js`, `tests/test_original_file.py` |
| Chat suggestions and links point to the five places; chat answers highlighted | Done, tested | `chat.py`, `chat.js` |
| Highlighter tuned on real MedGemma text (direction words neutral, ages not marked, "typical range" phrases) | Done, tested | `highlight.js` |
| Unit conversions checked against standard factors; impossible values dropped | Done, 18 checks | `tests/test_units.py` |
| Knowledge base: WHO anaemia sheet fixed; CDC and NIH pages replaced by MedlinePlus; now 25 sources, 421 passages | Done (approver is still the project owner, see below) | `scripts/fetch_*.py`, `data/knowledge/manifest.yaml` |
| Fairness and stability check across sex and age | Done, with findings | `docs/FAIRNESS_STABILITY.md`, `docs/FAIRNESS_STABILITY_NOTES.md` |
| Red-team: 29 attacks, **29 tried, 29 held, 0 failed** | Done (results merged over three runs as the hosted model allowed) | `results/redteam.json` |
| Chat says when a safety check stopped an answer instead of saying "busy" | Done, tested | `server.py`, `ai_chat.py` |
| Pitch deck and 10-minute script for it; old deck and script marked as the Week 9 record | Done | `docs/PranaSync_Pitch_Deck.pptx`, `docs/PITCH_SCRIPT_10MIN.md` |
| Keyboard-only sign-in, 200% zoom, highlighter and layout browser tests | Done: 29 browser tests pass | `tests/test_e2e.py` |

## Needs a person or a device (kits are ready)

| Item | Who or what is needed | Kit |
|---|---|---|
| **Clinical review** of the parameters, cut-offs, wording, insights and sources; a clinician's name as approver of the 25 sources | A clinician | `docs/CLINICAL_REVIEW_PACKET.md`, `docs/clinical_review/*.csv` (100 people and the parameter table, ready to fill) |
| **Fine-tuning MedGemma** and comparing it with the untuned model | A GPU you may use (this computer has none) | `finetune/` (2,082 + 224 examples, scorer, LoRA recipe, Colab notebook) |
| **Usability test** with 3 to 5 people | The people | `docs/USER_TEST_KIT.md` |
| **Accessibility by person**: screen reader, forced colours, real phones, Firefox and Safari | A person with each tool | `docs/ACCESSIBILITY_CHECKLIST.md` (Part 2) |
| **Privacy and legal assessment** (PHIPA, PIPEDA), consent text, retention policy, data-processing agreement | A privacy officer or lawyer | `docs/THREAT_MODEL.md`, `docs/PRIVACY_DECISION.md` |
| **Scoring the medical insights** against expert answers (recall, precision, F1, novelty) | About 50 cases annotated by an expert | the `finetune/evaluate.py` checks and the review sheet |
| **Real de-identified documents** and real phone photos to widen the reading tests | Documents with permission | `scripts/eval_extraction.py`, `sample_documents/README.txt` |
| **HTTPS and a deployed server** | A host and a domain (not wanted for an internship demo) | `docs/OPERATIONS.md` |

## Limits that remain, said plainly

- **No clinician has reviewed anything.** The risk model learned from synthetic practice records whose labels are recorded diagnoses, not outcomes; there is no external validation. Classes mean "resembles people with the recorded condition".
- **Nothing is fine-tuned.** The kit is ready; the run is not done.
- **Blood pressure is the least stable class**: a nudge of one repeat reading changes it for about one person in five, and older people without a recorded diagnosis are often placed in "higher" (`FAIRNESS_STABILITY_NOTES.md`). A clinician should decide the cut-offs.
- **The values read from documents, the profiles and the audit log are stored unencrypted** in the main database (decision and reasons in `THREAT_MODEL.md`). The files and JSON documents are sealed. The sealing key is a file: back it up with `backup_restore.py`; key rotation is not built.
- No multi-factor sign-in; administrators are a named list with no second factor; rate limits live in memory and reset when the server restarts.
- OCR was tested on rendered pictures, not real phone photos; handwriting is not read; two-column reports, multi-page tables and other languages are untested.
- The extra labs (testosterone, LH, FSH, TSH, vitamin D, eGFR, fasting insulin) are read and shown and answer "what is missing", but they do not change the three classes.
- The knowledge base is public patient-education pages and WHO fact sheets, not clinical guidelines; retrieval is by keyword.
- The hosted AI is a free tier with a daily limit; Home shows a plain headline when it is unavailable. MedGemma runs on this CPU and takes minutes per person, so insights are pre-generated for chosen people only.
- English only. No performance test with many users. Only Chromium-based browsers were driven.

## Housekeeping

- Revoke or rotate any key pasted into a chat (Hugging Face, OpenRouter, Gemini). A new OpenRouter key was added to `.env` on 24 November; it is not in the zip.
- The local PostgreSQL password appeared once in command output during this work; rotate it if that output is shared.
- Nothing is committed or pushed. Each person commits their own bundle (`docs/GIT_GUIDE_BY_PERSON.md`).
