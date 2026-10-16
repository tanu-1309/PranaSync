# Fairness and stability: findings (24 November 2026)

Read `docs/FAIRNESS_STABILITY.md` (generated, with the tables) first. All of this is a **development check on the 900 practice records the model learned from**, with recorded diagnoses as labels. It is not external validation, and the numbers are not claims about new people.

## What the check shows

1. **Recall is high in every group**: of people with the recorded diagnosis, 89% to 100% are placed in moderate or higher. The lowest are male 60 and over for heart (90%) and male under 40 for diabetes (89%, but only 9 people, so it means little).
2. **Blood pressure over-places older people in "higher".** Among people **without** the recorded label, 32% of women and 34% of men aged 60 and over are placed in higher (8% and 15% at 40 to 59). Blood pressure rises with age and many of these people may simply be undiagnosed, but a patient told "higher" without a diagnosis will read it as a warning. **Action:** the portal wording already says a class describes the person's own values and is not a diagnosis. A clinician should decide whether the cut-off for older adults is right (Sindhu's review task).
3. **Heart false alarms are uneven**: 16% for women aged 40 to 59 against 7% for women 60 and over, and 14% for men 60 and over. The small numbers of labelled people in the younger bands make this unstable; it is flagged, not explained.
4. **Some groups cannot be judged**: no one under 40 carries the blood pressure label (so the model is never tested there), and only 2 women aged 40 to 59 carry the diabetes label.
5. **Stability is uneven.** After nudging each measurement by about one repeat reading, the class stayed the same for 94% of people for diabetes, 89% for heart and **80% for blood pressure**. A jump all the way from lower to higher or back is rare (0.2% for heart and diabetes, 2.3% for blood pressure). Blood pressure sits close to its cut-offs for many people, so a single reading can move the class one step.

## What was changed because of it

Nothing in the model: changing cut-offs without a clinician would be guessing. The findings are recorded here and in the tables, and they go to the clinical review as questions:

- Is the blood pressure cut-off for people aged 60 and over appropriate?
- Should a class near a cut-off be shown as "close to the line" (blood pressure moves a step with a 2 mmHg difference)?
- Are the heart false alarms in women aged 40 to 59 a real pattern or an artefact of few labels?

## How to repeat it

```powershell
$env:PYTHONPATH = "src"; python scripts/fairness_check.py
```

It rewrites `results/fairness_check.json` and `docs/FAIRNESS_STABILITY.md`. Run it again after any retraining.
