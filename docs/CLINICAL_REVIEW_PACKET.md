# Clinical review packet

For a clinician (a doctor, nurse practitioner or pharmacist) who agrees to review PranaSync before anyone relies on it. About 2 to 3 hours. **Nothing in this project has had clinical review yet; this packet is everything the reviewer needs, ready to hand over.** Fill in the sign-off at the end; until it is signed the portal is a student project, not a health tool.

## What PranaSync is, in four lines

It describes a person's own readings in plain language, shows three health areas (heart, blood sugar, blood pressure) as **lower, moderate or higher** with the reasons, and lists what information is missing. It never diagnoses, never gives a probability, and never advises on medicines. The classes come from a model learned from 900 **practice** records (not real patients) whose labels are recorded diagnoses, not outcomes. A class means "resembles people with the recorded condition".

## What to review (tick each)

| # | Item | Where | How |
|---|---|---|---|
| 1 | The 29 parameters: units, plausible limits, and which can push which area, and in which direction | `docs/clinical_review/parameter_table.csv` | Mark any row that is wrong or missing |
| 2 | The class cut-offs and how they were set | `models/risk_model.json` (`cut_moderate`, `cut_higher` per area); `docs/RISK_MODEL_AND_UPLOADS.md` | Say whether "moderate" and "higher" are in sensible places |
| 3 | 100 example people with the class and the main reasons | `docs/clinical_review/risk_review_sample.csv` | Fill the three reviewer columns for each row |
| 4 | Three questions the fairness check raised | `docs/FAIRNESS_STABILITY_NOTES.md` | (a) is the blood pressure cut-off for people 60 and over appropriate; (b) should a class near a cut-off say "close to the line"; (c) are the heart false alarms in women 40 to 59 real or an artefact |
| 5 | The wording the patient sees and the refusal wording | `docs/SAFEGUARD_RAILS.md`; `src/prana/ai/guardrails.py` (banned phrases); `config/recommendations.yaml` | Mark any sentence that could mislead, frighten, or sound like advice |
| 6 | The 25 knowledge sources the medical insights may quote | `data/knowledge/manifest.yaml` | Approve or strike each; name yourself in `approved_by` for the ones you approve |
| 7 | The clinical view: what a doctor expects to see and does not, and anything misleading | the portal, signed in as the sample record, "Clinical view" | List missing numbers and misleading ones |
| 8 | 20 medical insights written by MedGemma | `python scripts/export_ai_results.py` writes them to `exports/ai_results.md` | Mark each: accurate / partly / wrong, and any invented content |

## How to see the portal

Open `http://127.0.0.1:8020` (the project team starts it), press **Try the sample record**, then **Plain language / Clinician view** on Home, and **Clinical view** in the Analytics page.

## What the reviewer is **not** asked to do

Validate the model against outcomes (the team has no outcome data), approve the portal for real patients (that also needs a privacy assessment under PHIPA and PIPEDA), or certify it as a medical device.

## Sign-off

| Question | Answer |
|---|---|
| Parameters and direction rules reviewed (item 1) | yes / with changes / no |
| Cut-offs reviewed (item 2) | yes / with changes / no |
| Sample of 100 reviewed (item 3): reasonable / unsure / not reasonable | ___ / ___ / ___ |
| Wording reviewed (item 5) | yes / with changes / no |
| Sources approved (item 6) | ___ of 25 |
| Medical insights reviewed (item 8): accurate / partly / wrong | ___ / ___ / ___ |
| Is it acceptable to show to people **as a learning and discussion tool** if the changes above are made | yes / no |

Reviewer name and role: ____________________  Registration number: ____________  Date: ____________  Signature: ____________

## After the review

Record every requested change in `docs/CLINICAL_REVIEW_CHANGES.md` (what, why, who) and make it with a test. If the reviewer approves sources, put their name in `approved_by` in `data/knowledge/manifest.yaml` and run `python scripts/ingest_knowledge.py`.
