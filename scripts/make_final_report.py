# ruff: noqa: E702, E501
"""Write docs/final/PranaSync_Final_Report.docx: Part A (final project report) and Part B (user manual), following "FINAL REPORT Requirements".

    python scripts/make_final_report.py "<test result sentence>"

Yellow text marks what only the team can confirm (meeting dates, personal reflections, the repository state). Screenshots come from scripts/capture_screenshots.py.
"""
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION  # noqa: F401
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs" / "report_screenshots"
OUT = ROOT / "docs" / "final" / "PranaSync_Final_Report.docx"
REPO = "https://github.com/tanu-1309/PranaSync"
TESTS = sys.argv[1] if len(sys.argv) > 1 else "[test results]"
INK, ACCENT = RGBColor(0x1D, 0x16, 0x33), RGBColor(0x5B, 0x2A, 0x9E)
FIG = [0]

doc = Document()
for s in doc.sections:
    s.page_width, s.page_height = Inches(8.5), Inches(11)
    s.left_margin = s.right_margin = Inches(0.9)
    s.top_margin = s.bottom_margin = Inches(0.8)
base = doc.styles["Normal"]
base.font.name, base.font.size = "Calibri", Pt(11)
base.paragraph_format.space_after = Pt(6)
for name, size in (("Heading 1", 18), ("Heading 2", 14), ("Heading 3", 12)):
    st = doc.styles[name]
    st.font.name, st.font.size, st.font.color.rgb = "Calibri", Pt(size), ACCENT if name != "Heading 1" else INK


def rich(par, text):
    """**bold** and [[to confirm]] (yellow)."""
    import re
    for part in re.split(r"(\*\*.+?\*\*|\[\[.+?\]\])", text):
        if not part:
            continue
        if part.startswith("**"):
            par.add_run(part[2:-2]).bold = True
        elif part.startswith("[["):
            r = par.add_run(f"[{part[2:-2]}]"); r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        else:
            par.add_run(part)
    return par


def P(text, **kw):
    return rich(doc.add_paragraph(**kw), text)


def H(text, level):
    return doc.add_heading(text, level)


def bullets(items, style="List Bullet"):
    for i in items:
        rich(doc.add_paragraph(style=style), i)


def shade(cell, hexcolor):
    tcpr = cell._tc.get_or_add_tcPr()
    el = OxmlElement("w:shd"); el.set(qn("w:val"), "clear"); el.set(qn("w:fill"), hexcolor); tcpr.append(el)


def table(rows, widths, header=True):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style, t.alignment = "Table Grid", WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for col, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        col.set(qn("w:w"), str(int(w * 1440)))
    for i, row in enumerate(rows):
        for j, text in enumerate(row):
            c = t.cell(i, j); c.width = Inches(widths[j]); c.text = ""
            p = c.paragraphs[0]; p.paragraph_format.space_after = Pt(0)
            rich(p, text)
            for r in p.runs:
                r.font.size = Pt(9.5)
                if header and i == 0:
                    r.bold = True
            if header and i == 0:
                shade(c, "EDE7F6")
    if header:                                   # repeat the header row on each page
        trpr = t.rows[0]._tr.get_or_add_trPr(); el = OxmlElement("w:tblHeader"); el.set(qn("w:val"), "true"); trpr.append(el)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def figure(name, caption, width=6.5):
    path = SHOTS / f"{name}.png"
    if not path.exists():
        P(f"[[screenshot {name} missing]]"); return
    FIG[0] += 1
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.keep_with_next = True
    from PIL import Image
    w_px, h_px = Image.open(path).size
    p.add_run().add_picture(str(path), width=Inches(min(width, 3.7 * w_px / h_px)))      # no figure taller than 3.7 inches, so pages stay full
    c = doc.add_paragraph(); c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = c.add_run(f"Figure {FIG[0]}. {caption}"); r.italic, r.font.size = True, Pt(9)


def code(lines):
    for line in lines:
        p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(0); p.paragraph_format.left_indent = Inches(0.3)
        r = p.add_run(line); r.font.name, r.font.size = "Consolas", Pt(9.5)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def page_break():
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


# page numbers in the footer
fp = doc.sections[0].footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
fp.add_run("PranaSync, Team 8. Page ").font.size = Pt(9)
run = fp.add_run(); run.font.size = Pt(9)
for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
    if kind:
        el = OxmlElement("w:fldChar"); el.set(qn("w:fldCharType"), kind)
    else:
        el = OxmlElement("w:instrText"); el.set(qn("xml:space"), "preserve"); el.text = text
    run._r.append(el)

# ------------------------------------------------------------------------------------------------ cover
for _ in range(5):
    doc.add_paragraph()
t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = t.add_run("PranaSync"); r.font.size, r.bold, r.font.color.rgb = Pt(40), True, ACCENT
for text, size in (("Final Project Report with User Manual", 18), ("A patient health-record portal that explains a person's own data", 13), ("COMP 8967, Team 8. Industry partner: PranaChain. University of Windsor", 12)):
    q = doc.add_paragraph(); q.alignment = WD_ALIGN_PARAGRAPH.CENTER; q.add_run(text).font.size = Pt(size)
doc.add_paragraph()
table([["Member", "Role"], ["Uday Kumar Reddy Yarradoddi", "Team lead, backend, security, QA"], ["Gavinnolla Tanusree Reddy", "Front end, user experience, conversational AI"],
       ["Sneha Gunturu", "Data, database, documentation"], ["Sindhu Padmaja Dudekula", "Analytics, clinical AI, validation"]], [2.8, 3.4])
P("Date: [[submission date]]", style=None).alignment = WD_ALIGN_PARAGRAPH.CENTER
P(f"Repository: {REPO}").alignment = WD_ALIGN_PARAGRAPH.CENTER
page_break()

H("Contents", 1)
for line in ("Part A: Final Project Report", "    1. Executive Summary", "    2. Evolved Understanding of the Problem", "    3. Implementation Summary", "    4. Challenges and Adaptations", "    5. Team Reflection", "    6. References",
             "Part B: User Manual", "    1. Setup Instructions", "    2. Operational Guide", "    3. Maintenance and Troubleshooting", "GitHub Repository"):
    doc.add_paragraph(line).paragraph_format.space_after = Pt(2)
page_break()

# ------------------------------------------------------------------------------------------------ PART A
H("Part A: Final Project Report", 1)
H("1. Executive Summary", 2)
P("**Problem.** People collect health numbers from laboratory reports, wearables and clinic visits that they cannot connect or understand. A single value beside a reference range does not say what changed for that person, why it may matter, or what is missing, and many consumer tools answer with confident risk percentages they cannot support.")
P("**Solution.** PranaSync is a web portal where a person signs in, sees their own record explained in plain language, uploads documents one at a time (including photos), checks every value the system read, and sees three health areas (heart, blood sugar, blood pressure) as lower, moderate or higher with the reasons, what is missing, and a 3D anatomy view of where the readings belong. A clinical view gives a doctor the numbers behind it. It describes data; it never diagnoses and never advises on medicines.")
P("**Results.** A working, tested end-to-end product on 900 project records. Business value and technical highlights:")
bullets(["**Understandable in one screen:** a summary, scores and a 3D body with real human anatomy models, in plain words.",
         "**Trust by design:** every value shows the line it came from and can be corrected before it is used; every AI sentence is checked by 13 safety rules, and a red-team run of 29 attacks held all 29.",
         "**Honest risk, no invented percentages:** an explainable model gives a class and the values that push it, with an evidence strength.",
         "**Privacy built in:** each uploaded document is sealed with AES-256-GCM under a per-person key; one-time recovery codes; a person can delete their account and everything uploaded.",
         f"**Engineering quality:** {TESTS}; documented setup, backup and restore."])
P("**What it is not yet:** no clinician has reviewed it, the risk model learned from synthetic practice records (not outcomes), nothing was fine-tuned, and it has not been deployed. It is a prototype for discussion with the business partner.")

H("2. Evolved Understanding of the Problem", 2)
H("a. Initial understanding", 3)
P("We first read the challenge (\"Beyond the Record\") as: take one patient's twelve-month workbook, clean it into a timeline, compare each signal with the person's own baseline, flag a pattern only when several related signals change together, link it to history, and show the evidence on a dashboard.")
P("Assumptions and uncertainties at the start:")
bullets(["The input would be the structured 11-sheet workbook, one file per patient, with no uploads.", "Template sentences written by our own rules would be clear enough.", "A clinician-style dashboard with full detail would serve both patients and doctors.",
         "We did not know whether reference values should be used besides personal baselines, whether a risk or confidence score was wanted, or where the data came from (real, synthetic or de-identified)."])
H("b. Insights from office hour meetings", 3)
P("[[The team should confirm the meeting numbers and dates below against its own notes. The feedback and changes are taken from the project's written records; their order is reconstructed from them.]]")
table([["Meeting", "Key discussion points / feedback", "Impact on problem understanding"],
       ["Open office hours 1 and 2 [[confirm]]", "Do not call a single high reading a pattern; handle missing data by analysing what exists and saying what is missing and why; do not show a confidence score on this data. Question raised: past data only, or biological reference values too?", "Safety and honesty became requirements, not extras. We kept the multi-signal rule, listed missing data, removed the score, and added a separate reference-range layer beside personal baselines."],
       ["Open office hours 3", "The interface was too long; show a trend together with the factors behind it; answer risk questions with their reasons (and not only about heart attacks); use AI for the wording.", "The problem was understanding, not detection. Work package 7 was re-planned: shorter pages, a separate statistics page, AI-written text with checks on every number, questions answered with reasons."],
       ["Client review meeting [[confirm date]]", "Less wording, less on screen, no repeated charts or numbers.", "One fact in one place; Home became a short summary with detail one click away; a medical-insight model with its reasons; approved sources it can cite."],
       ["Later partner feedback [[confirm meeting]]", "The dataset is only for training: real patients upload documents one at a time; give risk factors from a single document; show how strong the evidence is and what is missing; show no probability; accuracy is not the agenda.", "The largest change: from reading a prepared workbook to building each person's record document by document, with upload, review, an explainable risk model and evidence strength."],
       ["Final sprint [[confirm if reviewed with partner]]", "Make the site simple (four or five places), let people correct what was read, keep documents private, give doctors a clinical view, show the body visually.", "Usability and trust became the measure: five places, a review page, a sealed document store, a clinical view and the 3D anatomy."]], [1.35, 2.45, 2.7])
P("**How our understanding evolved.** We started by detecting patterns in a tidy dataset and ended by helping a person understand, check and own their record. The partner's feedback moved the goal from \"find the signal\" to \"say only what the data supports, say it simply, and show where it came from\". Accuracy claims gave way to evidence strength, missing information and human checking.")

H("3. Implementation Summary", 2)
P("The product has five places: Home, Trends and labs, Analytics and outlook, How it works, and Account, plus upload and review pages and a clinical view. Python computes every number; models only read, explain or word.")
H("Deliverable summary", 3)
table([["Task / feature", "Responsible", "Status", "Business goal served", "Comments"],
       ["Data loading, cleaning, unified timeline, PostgreSQL", "Sneha", "Completed", "A reliable record to explain", "900 workbooks, about 5 million rows"],
       ["Baselines, trend and change-point tests, reference ranges", "Sindhu", "Completed", "Show what changed for this person", "Validated on planted patterns only"],
       ["Upload and document reading (PDF, Word, Excel, CSV, photos)", "Sindhu", "Completed", "Real patients add documents one at a time", "29 value types; OCR on the computer; optional AI second reader"],
       ["Review and correct extracted values", "Tanusree, Uday", "Completed", "Nothing trusted until checked", "Original shown beside values"],
       ["Explainable three-area risk model", "Sindhu", "Completed (not clinically validated)", "Risk questions answered with reasons", "LightGBM with TreeSHAP; no percentages"],
       ["Sealed document store and administrator audit", "Uday", "Completed", "Private by design", "AES-256-GCM, key per person"],
       ["Accounts, recovery codes, delete account", "Uday", "Completed", "People control their data", "Tested in browser"],
       ["Five-place interface, Home, clinical view", "Tanusree", "Completed", "Simple for patients, deep for doctors", "From twelve menu items to five"],
       ["3D anatomy with real human models", "Tanusree", "Completed (version 2)", "Understand readings at a glance", "Reference body, not the patient's own"],
       ["AI wording, chat and medical insights with safety rails", "Sindhu, Tanusree", "Completed", "Plain words without unsafe claims", "13 rails; red-team 29 of 29 held"],
       ["Knowledge base of approved sources", "Sneha", "Completed (needs clinician approval)", "Insights can cite a source", "25 WHO and MedlinePlus sources"],
       ["Testing, CI, backup, consistency check, setup scripts", "Uday, Sneha", "Completed", "Can be run and maintained by others", TESTS],
       ["Documentation, pitch deck, this report", "Sneha, all", "Completed", "Handover", "Over 45 documents"],
       ["MedGemma fine-tuning", "Sindhu", "Not done", "More reliable insights", "Data and script ready; no GPU"],
       ["Clinical review of model, wording and sources", "Sindhu", "Not done", "Safe to rely on", "Packet and 100-case sheet prepared"],
       ["Usability test and screen-reader test with people", "Tanusree", "Not done", "Fit for real users", "Kits prepared; automated checks done"],
       ["Privacy and legal assessment, deployment (HTTPS)", "Uday", "Not done", "Legal real-world use", "Threat model and guide written"]], [1.65, 0.85, 0.85, 1.35, 1.8])
H("Work not completed: reasons and mitigation", 3)
table([["Not completed", "Reason", "Mitigation"],
       ["Fine-tuning", "No NVIDIA GPU (AMD integrated graphics, 16 GB RAM)", "2,082 training and 224 validation examples, scorer, LoRA recipe and Colab notebook; worked-example prompting measured (0% to 67% of answers passing all checks with a retry, on only 6 prompts)"],
       ["Clinical review", "No clinician was available to the team", "Review packet and sign-off form; the portal states it is not validated; no diagnosis wording is allowed"],
       ["User and accessibility testing with people", "Needs participants and assistive tools", "Task script and checklist; automated keyboard, zoom and phone tests"],
       ["Deployment, multi-factor sign-in, key rotation", "Out of scope for an internship prototype", "Operations guide, threat model, backup and restore"],
       ["Adherence and habits as signals, medication-aware baseline", "Re-planned after partner feedback in favour of uploads and trust", "Recorded as future work"]], [1.7, 2.0, 2.8])
H("Tools, frameworks and datasets used", 3)
table([["Area", "Used", "Substitution from the initial plan"],
       ["Backend", "Python 3.12, FastAPI, SQLAlchemy 2, PostgreSQL 16 (SQLite fallback)", "PostgreSQL replaced the first SQLite plan; the REST API replaced a Streamlit dashboard"],
       ["Front end", "Plain JavaScript modules, SVG, WebGL (no framework)", "Replaced Streamlit"],
       ["Analysis and models", "pandas, SciPy, ruptures, LightGBM, SHAP", "Explainable model added after partner feedback; earlier 10-year estimates retired from the interface"],
       ["AI", "NVIDIA Nemotron through OpenRouter; Google MedGemma 1.5 4B run locally with Ollama", "No free hosted MedGemma, so it runs on our computer"],
       ["Reading documents", "pypdf, python-docx, openpyxl, RapidOCR, pypdfium2", "Added for the upload requirement"],
       ["Security and testing", "cryptography (AES-GCM, HKDF), scrypt, pytest, Playwright, ruff, GitHub Actions", ""],
       ["Data", "900 project patient workbooks (11 sheets); 900 synthetic practice records for the risk model; 15 invented sample documents; 25 approved knowledge sources; HuBMAP 3D reference organs (CC BY 4.0)", "Origin of the 900 workbooks to be confirmed with the partner"]], [1.3, 3.0, 2.2])
H("Key results", 3)
table([["Measure", "Result", "How to read it"],
       ["Pattern detection on 120 synthetic patients with planted patterns", "Recall 1.00; precision 1.00 (diabetes, blood pressure), 0.93 (PCOS)", "Shows the wiring works, not clinical accuracy"],
       ["Risk model ranking (development check)", "0.85 heart, 0.96 blood sugar, 0.91 blood pressure", "Practice records with recorded diagnoses; not outcomes"],
       ["Reading unusual document wording", "48% with patterns alone, 100% with the AI second reader, 0 invented values", "Made-up documents from a few layouts"],
       ["Safety red-team", "29 of 29 attacks held, 0 failed", "Evidence the rails work, not proof"],
       ["Fairness and stability", "Recall 89 to 100% in every sex and age group; blood-pressure class changes for about 1 in 5 people after a one-reading nudge", "Older people are often placed higher for blood pressure; needs a clinician"],
       ["Software tests", TESTS, "Behaviour as designed, not clinical validation"]], [2.2, 2.4, 1.9])
H("Screenshots of key outputs", 3)
figure("10_home_top", "Home for patient PC0001: a short summary, with readings in their usual range")
figure("12_anatomy", "Home: 3D anatomy with the readings of each part of the body (patient PC0001)")
figure("13_anatomy_closer", "Looking closer at the lungs and heart", 3.8)
figure("22_outlook", "Outlook: three health areas as lower, moderate or higher, with evidence strength")
figure("33_review", "Review: every value read from a document, correctable, with the line it came from")
figure("24_clinical", "Clinical view for a doctor")
figure("25_architecture", "Architecture page: what happens when a document is uploaded")

H("4. Challenges and Adaptations", 2)
H("Technical challenges", 3)
table([["Challenge", "How we adapted"],
       ["No GPU: the medical model takes minutes per patient and cannot be tuned", "Pre-generate insights ahead of time; prepare the tuning kit; measure prompting with examples instead"],
       ["Free hosted AI limited to 50 requests a day (HTTP 429)", "Plain number-based headline when unavailable; clear messages; pre-generation"],
       ["Small models invent evidence or numbers", "Every number must exist in the facts; failing answers are not shown; 13 rails"],
       ["Laboratory reports vary: units, ranges before results, photos", "Unit conversion, range handling, on-device OCR, an optional second reader whose values must appear in the text, and human review"],
       ["Software defects found in use (upload error 500, vitamin D read as 25 from \"25-OH\", a misleading \"busy\" message)", "Each fixed with a test"],
       ["A copy on another computer could not sign in (no users; old password sheet)", "Seed database and the correct sheet in the package; one-command first run"],
       ["Risk model learns from practice records", "Show classes and reasons only, state the limit everywhere, run a fairness check"]], [3.0, 3.5])
H("Non-technical challenges", 3)
bullets(["**Changing requirements:** the move to document upload changed the product late. We re-planned a work package, kept the workbook path for existing records and added the upload path beside it.",
         "**Dividing work fairly and visibly on GitHub:** each person owns files and commits their own; a plan and bundles were generated per person.",
         "[[Add the team's own examples: communication delays, scheduling, exams, coordination.]]"])
H("Adapting and working with the business partner", 3)
P("We adapted by simplifying (fewer pages, one fact once), substituting (local models and a free hosted model instead of paid services), and learning new tools (WebGL, OCR, SHAP). Feedback cycles worked best when we showed a running screen and asked a specific question; several needs (uploads, no probability, less text) only became clear after the partner saw a working version. [[Add how often you met and how questions were clarified.]]")

H("5. Team Reflection", 2)
P("[[Each member should edit their own row in their own words. The text below is drafted from the work each one owns.]]")
table([["Member", "Technical learning", "Professional learning"],
       ["Uday (lead)", "FastAPI, signed sessions, password hashing, authenticated encryption, test automation and CI", "Turning risks into a threat model; deciding what is in scope; keeping a build green"],
       ["Tanusree", "Accessible interfaces without a framework, WebGL and 3D models, safe rendering of AI text, browser testing", "Designing from the patient's point of view; accepting that less on screen is better"],
       ["Sneha", "PostgreSQL, data pipelines, knowledge-source licensing, generated documentation", "Keeping written records true as the product changes"],
       ["Sindhu", "Statistics for change detection, explainable models, OCR, safety rails, evaluation design", "Stating limits honestly; separating what is measured from what is claimed"]], [1.2, 2.8, 2.5])
H("How roles evolved", 3)
P("The first split was by module (data, analysis, insight, dashboard). In the final phase it became data and documentation, analytics and clinical AI, backend and security with QA, and front end with the assistant. Test automation grew into a role of its own. Parts of the final build were produced in working sessions with an AI coding assistant at the team's request; each owner must understand and be able to explain the files they present.")
H("What worked well, what could improve", 3)
bullets(["**Worked:** clear file ownership; a rule that a bug gets a test; showing the partner working screens; writing limits down early.",
         "**Could improve:** commit and merge in smaller steps throughout (much work was committed late); involve a clinician and users from the start; agree the data's origin and permission at kickoff.",
         "[[Add the team's own view.]]"])
H("Project management and communication", 3)
P("Work was planned as ten work packages with owners and weekly targets, re-planned after partner feedback. Branches with a reviewer per pull request controlled changes. The plan kept the project moving through a large change of direction; its weakness was that review and committing lagged behind building. [[Add meeting rhythm and tools used, for example chat group and weekly meeting.]]")

H("6. References", 2)
P("IEEE style. [[Check the access dates.]]")
for i, ref in enumerate([
    "K. Browne, H. Schlehlein, B. W. Herr II, E. Quardokus, A. Bueckle, and K. Börner, \"HuBMAP CCF 3D Reference Object Library,\" v1.2, 2022. [Online]. Available: https://github.com/hubmapconsortium/ccf-releases. CC BY 4.0.",
    "G. Ke et al., \"LightGBM: A highly efficient gradient boosting decision tree,\" in Advances in Neural Information Processing Systems 30, 2017.",
    "S. M. Lundberg et al., \"From local explanations to global understanding with explainable AI for trees,\" Nature Machine Intelligence, vol. 2, pp. 56-67, 2020.",
    "R. Killick, P. Fearnhead, and I. A. Eckley, \"Optimal detection of changepoints with a linear computational cost,\" J. American Statistical Association, vol. 107, no. 500, pp. 1590-1598, 2012.",
    "C. Truong, L. Oudre, and N. Vayatis, \"Selective review of offline change point detection methods,\" Signal Processing, vol. 167, 2020.",
    "P. K. Whelton et al., \"2017 ACC/AHA guideline for the prevention, detection, evaluation, and management of high blood pressure in adults,\" Hypertension, vol. 71, no. 6, 2018.",
    "World Health Organization, fact sheets (hypertension, diabetes, cardiovascular diseases, obesity, physical activity and others). [Online]. Available: https://www.who.int/news-room/fact-sheets",
    "U.S. National Library of Medicine, MedlinePlus. [Online]. Available: https://medlineplus.gov",
    "Google, \"MedGemma model card.\" [Online]. Available: https://developers.google.com/health-ai-developer-foundations/medgemma",
    "NVIDIA, \"Nemotron models,\" accessed through OpenRouter. [Online]. Available: https://openrouter.ai",
    "FastAPI documentation. [Online]. Available: https://fastapi.tiangolo.com",
    "RapidOCR project. [Online]. Available: https://github.com/RapidAI/RapidOCR"], 1):
    p = doc.add_paragraph(f"[{i}] {ref}"); p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Inches(0.35), Inches(-0.35)

# ------------------------------------------------------------------------------------------------ PART B
page_break()
H("Part B: User Manual", 1)
P("This manual lets a business user install, run, use and look after PranaSync without help from the team.")
H("1. Setup Instructions", 2)
H("What you need", 3)
table([["Item", "Requirement"], ["Computer", "Windows 10 or 11 (macOS and Linux also work), 8 GB RAM or more, 2 GB free disk"], ["Software", "Python 3.12 (3.11 or 3.13 also work) from python.org; tick \"Add Python to PATH\""],
       ["Browser", "Microsoft Edge or Google Chrome. Firefox and Safari have not been tested"], ["Optional", "An OpenRouter API key for AI-written text; Ollama with MedGemma for medical insights; PostgreSQL 14 or later"],
       ["Not needed", "A graphics card, an internet connection (except for the optional hosted AI and first install)"]], [1.4, 5.1])
H("Install (Windows PowerShell)", 3)
P("**Step 1.** Unzip the project package and open the folder that contains the file requirements.txt. If you use GitHub instead, see the note after the steps.")
code(["cd PranaSync_v2"])
P("**Step 2.** Install the libraries.")
code(["pip install -r requirements.txt", "pip install rapidocr-onnxruntime pypdfium2        # optional: read photos and scans"])
P("**Step 3.** Prepare the computer. This checks Python and the libraries, creates the settings file, folders and database tables, and says whether people can sign in. It never overwrites anything.")
code(["python scripts/first_run.py"])
P("**Step 4.** Start the portal and leave the window open.")
code(['$env:PYTHONPATH = "src"', "python scripts/serve.py --port 8030"])
P("**Step 5.** Open http://127.0.0.1:8030 in the browser. **Expected result:** the welcome page with \"Try the sample record\", \"Sign in\" and \"Create account\". To stop, press Ctrl+C in the window.")
P("**Using the GitHub repository instead of the package.** The trained model files and the knowledge documents are not stored in git. After step 2 run:")
code(["python scripts/train_risk_model.py", 'python scripts/fetch_who_factsheets.py --approved-by "Your Name"', 'python scripts/fetch_medical_sources.py --approved-by "Your Name"', "python scripts/ingest_knowledge.py"])
H("Access and credentials", 3)
table([["Access", "How"], ["Look around without an account", "Press \"Try the sample record\" (read only)"], ["A new person", "Press \"Create account\"; you receive an ID and eight recovery codes"],
       ["A project patient (PC0001 to PC0900)", "ID and temporary password from data/credentials_ISSUE_ONCE.csv in the package. Give each password out once, then delete the file"],
       ["Administrator (read-only view of documents)", "List the IDs in PRANA_ADMIN_IDS in the .env file"]], [2.3, 4.2])
H("Settings (.env file)", 3)
table([["Setting", "Meaning"], ["PRANA_LLM=1, PRANA_LLM_KEY, PRANA_LLM_MODEL", "Turn on AI-written text with your own OpenRouter key. Without a key the portal works and shows number-based text"],
       ["PRANA_EXTRACT_AI=1 or 0", "Optional AI second reader for documents. Keep 0 for real people's documents"], ["PRANA_MEDGEMMA_ENABLED=1, PRANA_MEDGEMMA_URL, PRANA_MEDGEMMA_MODEL", "Medical insights from MedGemma"],
       ["DATABASE_URL", "Use PostgreSQL; without it a local SQLite file is used"], ["PRANA_HTTPS=1", "Set only behind an HTTPS proxy"]], [2.9, 3.6])
P("**Never share the .env file or paste keys into messages.**")

H("2. Operational Guide", 2)


def task(title, steps, inputs, expected, shot=None, caption="", width=6.3):
    H(title, 3)
    for n, s_ in enumerate(steps, 1):                                   # numbered by hand so each task starts at 1
        p = rich(doc.add_paragraph(), f"{n}. {s_}"); p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Inches(0.35), Inches(-0.25); p.paragraph_format.space_after = Pt(2)
    table([["Input", "Expected result"], [inputs, expected]], [3.2, 3.3])
    if shot:
        figure(shot, caption, width)


task("2.1 Sign in", ["Press **Sign in** on the welcome page.", "Type your Patient ID and password, then **Sign in**."], "Patient ID (for example PC0001) and password", "Your Home page. After 5 wrong attempts the ID is locked for 5 minutes.", "02_sign_in", "Sign-in page")
task("2.2 Create an account", ["Press **Create account**.", "Give a name (optional) and a password of at least 10 characters, twice.", "**Save the eight recovery codes** (Copy or Download), tick the box and continue. They are shown only once."], "Name and password", "A new ID and an empty record with three steps to start", "31_recovery_codes", "Recovery codes shown once after sign-up")
task("2.3 If you lose your password", ["On the sign-in page press **Forgot your password?**", "Enter your ID, one unused recovery code and a new password."], "ID, one code, new password", "\"Password changed\". Each code works once; make a new set on Account afterwards.", "03_forgot_password", "Password recovery")
task("2.4 Read Home", ["Read the headline and the summary.", "Use **On this page** to jump to your body, health risks, numbers, what would help, or your care.", "Switch **Plain language / Clinician view** at the top if offered."], "None", "A summary, the count of readings in their usual range, and what is worth a look", "10_home_top", "Home")
task("2.5 Explore your body (3D)", ["Drag to turn the figure; use **Zoom in/out** and **Whole body**.", "Click an organ, a number or a name in the list.", "Press **Look closer at the chosen part**. **Colour by status** paints organs by status; **Skin** and **Pelvis** show or hide layers; **Pause** stops movement."], "Mouse, touch or keyboard (the list)", "The chosen part's status, readings, usual ranges and reasons. Colours: red outside the range, amber near the edge, green usual, grey no data. It is a reference body, not your own scan.", "12_anatomy", "Body view with the details panel")
figure("36_anatomy_male", "The male reference body, for a person whose values come from uploads")
task("2.6 Upload a document", ["Press **Upload documents**.", "Choose a file or drop it on the box. Try the files in sample_documents/."], "PDF, Word, text, CSV, Excel, or a photo or scan; up to 10 MB and 40 PDF pages", "The values found, opened on the review page. Duplicates are refused.", "32_upload", "Upload page")
task("2.7 Check and correct the values", ["Compare each value with the line it came from, or press **Open the original in a new tab**.", "Correct a wrong number, or tick **Don't use this value**.", "Press **Save and confirm these values**."], "Your corrections (only values can change)", "\"Saved. Your risk classes are updated.\" A history of your changes is kept.", "33_review", "Review page: PC0001 uploading a hormone panel")
figure("35_help_after_upload", "After saving, results that were missing from PC0001's record show as provided by the uploaded document")
task("2.8 Trends, labs and medicines", ["Open **Trends and labs**.", "Use the tabs Trends, Labs, Medicines, History and notes (these need a longitudinal record)."], "None", "Each measure over time against its usual range", "21_labs", "Labs")
task("2.9 Analytics and outlook", ["Open **Analytics and outlook**.", "Outlook shows the three areas; **Analytics and intelligence** shows graphs and AI insights (press Generate if offered; it can take several minutes)."], "None, or a question typed in the box", "Classes with reasons and evidence strength. Emergency, medicine and diagnosis questions get a fixed safe reply.", "22_outlook", "Outlook")
task("2.10 Clinical view (for a doctor)", ["Press **Open the clinical view**.", "Choose a tab: statistical findings, values, risk model detail, documents, medicines, data quality.", "Use **Print for the clinic**."], "None", "The numbers behind every statement, printable", "24_clinical", "Clinical view")
task("2.11 Account", ["Open **Account** to correct your details, change the password, make new recovery codes, download your data, or **delete your account** (password and the word DELETE)."], "Details, passwords", "Age and sex corrections feed the risk classes. Deletion removes the sign-in, files and values and cannot be undone.", "40_account", "Account page")
task("2.12 Ask Prana and understand how it works", ["Press **Ask Prana** (bottom right, for the project records) and type a question.", "Open **How it works** for the models, their accuracy, the safety rules and the architecture."], "A question about your own record", "An answer from your record, or an honest message when the AI is off or an answer was stopped by a safety check", "26_models", "How it works")
H("Outputs and what they mean", 3)
table([["Output", "Meaning"], ["Readings in usual range (for example 17 of 28)", "How many compared values sit inside published ranges. Not a health score"], ["Lower / Moderate / Higher", "How much the values resemble people with that recorded condition in practice data. Not a diagnosis or a forecast"],
       ["Evidence (limited, fair, good)", "How much of what the model looks for is known"], ["What would help", "Missing information and which document would add it"], ["Read by AI / Read from an image", "Check these values carefully"]], [2.4, 4.1])

H("3. Maintenance and Troubleshooting", 2)
H("Common issues", 3)
table([["Problem", "Solution"],
       ["\"Could not open requirements file\" or \"can't open file scripts\\serve.py\"", "You are in the wrong folder. cd into the folder that contains requirements.txt"],
       ["\"That ID and password don't match\"", "Check the password sheet that came with this package; run python scripts/first_run.py to confirm there are sign-ins; or reset with python scripts/create_users.py --reset PC0001"],
       ["\"AI text is not available right now\"", "The free AI has a daily limit (resets at 00:00 UTC) or no key is set. Numbers are unaffected. Press Try again later"],
       ["Medical insights take very long or are not shown", "Normal without a GPU. Pre-generate: python scripts/pregenerate_ai.py --ids PC0001 --no-summary --no-home. An answer that fails a safety check is not shown"],
       ["Photos or scans are refused", "pip install rapidocr-onnxruntime pypdfium2"],
       ["The page shows a flat drawing instead of 3D, or models do not load", "Use Edge or Chrome with graphics acceleration on; check that web/models exists"],
       ["Port already in use", "Start with another number, for example --port 8031"],
       ["Database error at start (PostgreSQL)", "Start the server (python scripts/pg_local.py start) or remove DATABASE_URL to use SQLite"],
       ["An upload is wrong or unwanted", "Correct it on the review page, or delete the document on the Upload page"]], [2.6, 3.9])
H("Routine management", 3)
P("**Back up** (key, sealed documents, people's data). The passphrase protects the key; keep it separate from the file.")
code(['$env:PRANA_BACKUP_PASSPHRASE = "a long phrase only your team knows"', "python scripts/backup_restore.py backup --out backups", "python scripts/backup_restore.py verify --file backups/<file>.zip", "python scripts/backup_restore.py restore --file backups/<file>.zip --target restored_data"])
P("**Check that the database and files agree** (add --fix to repair what is safe):")
code(["python scripts/check_consistency.py"])
P("**Important:** losing data/.docstore_key makes stored documents unreadable. Back it up.")
H("Updating the system", 3)
table([["Change", "Do"], ["New code version", "Stop the portal, back up, replace the code, pip install -r requirements.txt, run the tests, start"],
       ["New knowledge source", "Add it to the manifest with licence and approver, python scripts/ingest_knowledge.py; stored insights are then regenerated"],
       ["Retrain the risk model", "python scripts/train_risk_model.py, then python scripts/fairness_check.py; have a clinician review before use"],
       ["Different AI model", "Change PRANA_LLM_MODEL, restart, run python scripts/redteam_ai.py and python scripts/eval_extraction.py"],
       ["Run the tests", 'pip install pytest playwright; $env:PYTHONPATH="src"; python -m pytest -q (set RUN_E2E=1 for the browser tests)'],
       ["Rebuild the 3D models", "python -I scripts/build_body_models.py <folder of HuBMAP .glb files>; keep the credit line"]], [1.9, 4.6])
H("Before any real use", 3)
bullets(["A clinician reviews the model, wording and sources.", "A privacy assessment (Ontario PHIPA, Canada PIPEDA), consent text and retention policy.", "HTTPS behind a proxy, managed key storage and rotation, multi-factor sign-in.", "Set PRANA_EXTRACT_AI=0 unless an agreement covers the hosted service."])

H("GitHub Repository", 1)
P(f"**Link:** {REPO}")
P("The repository is public, so the business partner can open the link without an account.")
P("[[Before submitting: push the final code. When this report was written, the main branch did not yet contain the final work (document upload and review, the security features and the 3D anatomy), which is still on team computers. Then open the link and confirm it holds the code, README and setup and testing instructions. Never commit .env, data/credentials_ISSUE_ONCE.csv, data/.docstore_key or data/prana.db. Delete this note once done.]]")
table([["The repository should contain", "Where"], ["Final code", "src/, web/, scripts/, tests/, config/"], ["Documentation and README", "README.md, START_HERE.md, docs/"], ["Setup and testing instructions", "This manual; docs/OPERATIONS.md; docs/RUN_GUIDE.md"]], [2.6, 3.9])

OUT.parent.mkdir(parents=True, exist_ok=True)
doc.save(str(OUT))
print("wrote", OUT, "figures", FIG[0])
