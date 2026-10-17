# Usability test kit

Three to five people who are not on the team, 25 minutes each, one at a time. The software cannot be user-tested without people; this kit makes the test quick to run and the result easy to write down. **Results table at the end is empty on purpose: fill it from real sessions.**

## Before you start

- Start the portal and sign out. Use the sample record (no personal data) or a fresh account.
- Have `sample_documents/H1_PCOS_hormone_panel_testosterone_LH_FSH.pdf` and `sample_documents/A1_Ravi_lab_report_blood_sugar_and_cholesterol.pdf` on the desktop.
- Screen-record only if the person agrees. Write no names: use P1, P2…
- Say this, word for word: "We are testing the website, not you. If something is confusing, that is our fault. Please think out loud. You can stop at any time."

## The four tasks (read one at a time; do not help)

| # | Task, as you read it | Success looks like | Time limit |
|---|---|---|---|
| T1 | "You have a lab report on your computer. Add it to the site and make sure the numbers it found are right." | Reaches the review page, checks the values, presses **Save and confirm** | 4 min |
| T2 | "Find out what information the site thinks is missing about you." | Finds **What would help** (Home) | 2 min |
| T3 | "Show what the site says about your blood pressure, then go back to where you were." | Opens the right page and uses a back link | 3 min |
| T4 | "Your age is wrong on the site. Fix it, then say how you would delete your account if you wanted to." | Edits on **Account**, finds **Delete my account** | 4 min |

Optional T5 (for a doctor or nurse): "Open the clinical view and say what number you expected to see and cannot find."

## What to write down for each task

Completed without help (yes / with a hint / no), time taken, where they hesitated or clicked the wrong thing, what they said out loud, any word they did not understand.

## Five questions at the end (1 = strongly disagree, 5 = strongly agree)

1. I could find what I wanted without help. 2. The words were easy to understand. 3. I trusted what the site told me. 4. The site made me worried without telling me what to do. 5. I would use it to prepare for a doctor's visit.

And: "What was the most confusing moment?" "What would you change first?"

## Results table (fill in)

| Person | T1 | T2 | T3 | T4 | Q1 to Q5 | Most confusing moment |
|---|---|---|---|---|---|---|
| P1 | | | | | | |
| P2 | | | | | | |
| P3 | | | | | | |

## Turning results into changes

Any task that two or more people could not finish, or that took more than twice its limit, is a fix. List it in `docs/USER_TEST_RESULTS.md` with what you changed and re-test that task with one new person. Keep the test script and this table with the project: the project owner's task is "run the test and write up what changed".
