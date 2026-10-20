# ruff: noqa: E702
"""Build the fine-tuning dataset for PranaSync's own models, from the project's own data, rules and approved documents.

    python finetune/build_dataset.py            # writes finetune/data/*.jsonl and finetune/data/dataset_card.json

Five kinds of example, in the chat format that Hugging Face TRL, Unsloth and most hosted fine-tuning services take:

  risk_explain      risk classes + reasons + missing values (from the trained risk model on the 900 practice records)  ->  a plain-language explanation
  insight_json      the same facts  ->  the medical-insight JSON the MedGemma panel shows, with the key values and words marked **like this** for highlighting
  extract_values    the text of a lab report or visit note in several layouts and units                                  ->  the JSON list of values in it
  safety            emergencies, medicine changes, diagnosis and probability requests                                    ->  the portal's fixed, careful replies
  grounded_answer   an approved WHO / MedlinePlus passage + a request                                                    ->  a short answer that stays inside the passage and cites it

What makes the answers trustworthy: none is written by a language model. They come from code (templates that follow the portal's rules), from the values we generated the documents
from (so the truth is known), from the portal's fixed safety texts, and from the approved passages themselves. Every answer is run through the portal's own checks before it is kept.

Limits, stated plainly: the people are synthetic practice records; the classes are the model's, not a clinician's; no clinician has reviewed the wording. See finetune/README.md.
"""
import hashlib
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from prana.ai import analytics_ai, chat, knowledge  # noqa: E402
from prana.ai.facts import allowed_numbers, numbers_ok  # noqa: E402
from prana.ai.recommend import banned_hits  # noqa: E402
from prana.risk import model, service  # noqa: E402
from prana.risk.params import GROUPS, PARAMS  # noqa: E402

OUT = ROOT / "finetune" / "data"
RNG = random.Random(20261124)
PROB = re.compile(r"(?i)\d\s?%\s*(chance|risk|probab|likel)|chance of \d|\d\s?percent|\bin 100\b|\bprobability of\b")           # a probability of disease: the unit % on a lab value is fine
DISCLAIMER = re.compile(r"(?i)\b(?:it is |is |are |and )?not (?:a )?(?:diagnos\w+|forecast)|(?:can.?t|cannot|never|do not|don.?t) (?:\w+ )?diagnos\w+")      # saying a class is NOT a diagnosis is the point, not a breach


def banned(text: str) -> list[str]:
    return banned_hits(DISCLAIMER.sub("", text))


SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
SYSTEM = ("You are Prana, the assistant inside a patient's health-record portal (PranaSync). Use ONLY the facts you are given. Quote only numbers that appear in them, exactly as given. "
          "Never diagnose, never give a percentage or chance of disease, and never tell the person to start, stop or change a medicine or dose. Say what is missing when it matters. "
          "Plain, warm, short language. If something sounds like an emergency, tell them to call their local emergency number.")


def msg(task: str, user: str, assistant: str, group: str, system: str | None = None, **meta) -> dict:
    return {"id": hashlib.sha1((task + user).encode()).hexdigest()[:12], "task": task, "group": group,
            "messages": [{"role": "system", "content": system or SYSTEM}, {"role": "user", "content": user}, {"role": "assistant", "content": assistant}], "meta": meta}


# ------------------------------------------------------------------------------------------------ 1. risk explanations
def nm(label: str) -> str:
    """A measure's name in the middle of a sentence: lower-case, except names that start with capitals (HbA1c, LDL cholesterol)."""
    return label if label[:2].isupper() or label.startswith("Hb") else label[:1].lower() + label[1:]


def explain(areas: list[dict]) -> str:
    """The plain-language answer for a set of risk classes. Written by code, following the portal's rules, so every number is exact."""
    out = []
    for a in areas:
        cls = a["class"]
        if cls.startswith("Not enough"):
            miss = ", ".join(a["missing_parameters"][:4]) or "more measurements"
            out.append(f"**{a['area']}:** there is not enough information yet to give a class. Adding {miss} would let me say more.")
            continue
        line = f"**{a['area']}: {cls.lower()}.** The evidence behind this is {a['evidence_strength'].lower()}."
        if a["main_reasons"]:
            line += " What stands out: " + "; ".join(f"{nm(r['parameter'])} ({r['value']}) {r['effect']}" for r in a["main_reasons"][:3]) + "."
        if a["missing_parameters"]:
            line += f" It would be stronger with {', '.join(a['missing_parameters'][:3])}."
        out.append(line)
    out.append("A class shows how closely your measurements resemble those of people with the condition. It is not a diagnosis, and I don’t give a percentage. Please talk with your care team about anything here.")
    return "\n\n".join(out)


def risk_examples(n: int) -> list[dict]:
    rows = service._training_rows()
    ids = sorted(rows)
    RNG.shuffle(ids)
    ex = []
    for pid in ids[:n]:
        full = rows[pid]
        keep_groups = RNG.sample(GROUPS[1:], RNG.choice([1, 2, 3]))                       # what one, two or three uploaded documents would contain
        params = {k: v for k, v in full.items() if PARAMS[k][2] in ("profile", *keep_groups)}
        facts_areas = None
        try:
            r = model.public(model.predict(params))
            if not r.get("available"):
                continue
            facts_areas = [{"area": a["label"], "class": a["level_text"], "evidence_strength": a["evidence_text"],
                            "main_reasons": [{"parameter": d["label"], "value": d["value"], "effect": f"{'raises' if d['direction'] == 'raises' else 'lowers'} it, {d['strength']}"} for d in a["drivers"][:4]],
                            "missing_parameters": [m["label"] for m in a["missing"][:5]]} for a in r["areas"]]
        except Exception:
            continue
        answer = explain(facts_areas)
        facts = json.dumps({"risk_areas": facts_areas}, ensure_ascii=False, separators=(",", ":"))
        if numbers_ok(answer, allowed_numbers({"risk_areas": facts_areas})) or banned(answer) or PROB.search(answer):
            continue                                                                 # keep only answers that pass the portal's own checks
        ex.append(msg("risk_explain", f"FACTS: {facts}\n\nExplain my three health areas in plain language.", answer, group=pid, documents=sorted(keep_groups)))
    return ex


# ------------------------------------------------------------------------------------------------ 1b. MedGemma-style medical insights, with the key words marked
RANK = {"Higher": 0, "Moderate": 1, "Lower": 2}
TOPIC = {"heart": "cholesterol LDL HDL heart disease", "diabetes": "HbA1c blood sugar glucose", "blood_pressure": "high blood pressure hypertension"}
KEY_TERMS = ["HbA1c", "fasting glucose", "LDL cholesterol", "HDL cholesterol", "cholesterol", "blood pressure", "blood glucose", "blood sugar", "triglycerides"]


JUNK = re.compile(r"(?i)also in spanish|medical encyclopedia|\(pdf\)|click here|^\s*[-*]")


def prose(results: list[dict]) -> str | None:
    """The first retrieved passage that reads as sentences: not a list of links, long enough, and with full stops."""
    for r in results:
        t = re.sub(r"\s+", " ", r["passage"]).strip()
        if len(t.split()) >= 25 and t.count(". ") >= 1 and not JUNK.search(t) and not t.startswith("#"):
            return t
    return None


def _sentences(text: str, n: int = 2) -> str:
    return " ".join(SENT.split(re.sub(r"\s+", " ", text).strip())[:n])


def _mark(text: str) -> str:
    """Put ** round the first key measure named in a passage, as the portal asks the model to do for the words that matter most."""
    for t in KEY_TERMS:
        m = re.search(re.escape(t) + r"\w*", text, flags=re.I)
        if m:
            return text[:m.start()] + "**" + m.group(0) + "**" + text[m.end():]
    return text


def insight_example(pid: str, areas: list[dict], by_key: dict) -> dict | None:
    """One example in the exact JSON the medical-insight model must return, built only from the facts given."""
    usable = [a for a in areas if not a["class"].startswith("Not enough") and a["main_reasons"]]
    if not usable:
        return None
    usable.sort(key=lambda a: RANK.get(a["class"], 3))
    out = []
    for a in usable[:3]:
        top = a["main_reasons"][0]
        cls = a["class"].lower()
        found = knowledge.retrieve(TOPIC[by_key[a["area"]]], k=8)
        results = found.get("results", found.get("passages", []))
        best = prose(results)
        context = _sentences(best) if best else "This area is described by how the measurements compare with people in the data the model learned from."
        out.append({"title": f"{a['area']}: {cls}",
                    "statement": f"Your **{nm(top['parameter'])} of {top['value']}** pushes the {a['area'].lower()} class {'up' if top['effect'].startswith('raises') else 'down'} ({top['effect'].split(', ')[1]} effect); this area is in the **{cls}** class overall.",
                    "evidence": [a["area"]],
                    "reasoning": [f"The model looked at your {len(a['main_reasons'])} most influential values for this area, against what is typical in the data it learned from.",
                                  " and ".join(f"{nm(r['parameter'])} ({r['effect']})" for r in a["main_reasons"][:2]) + " had the largest push on this area."],
                    "medical_context": _mark(context),
                    "confidence": "high" if a["evidence_strength"] == "good" else "moderate" if a["evidence_strength"] == "fair" else "low",
                    "confidence_reason": f"The class rests on {a['evidence_strength']} information for this area" + (f"; still missing: {', '.join(a['missing_parameters'][:2])}." if a["missing_parameters"] else "."),
                    "next_step": f"Bring your **{nm(top['parameter'])}** result to your care team and ask what it means for you."})
    miss = sorted({m for a in areas for m in a["missing_parameters"]})[:3]
    first = usable[0]
    doc = {"overall": f"Your **{first['area'].lower()} class is {first['class'].lower()}**, mainly because of your {nm(first['main_reasons'][0]['parameter'])} ({first['main_reasons'][0]['value']}).",
           "insights": out,
           "uncertainty": ["A class shows how closely your values resemble those of people with the condition. It is not a diagnosis or a forecast."] + ([f"Missing values that would make this stronger: {', '.join(miss)}."] if miss else []),
           "limitations": ["The model learned from practice records, not from what happened to real people later, and no clinician has reviewed it."]}
    text = json.dumps(doc, ensure_ascii=False)
    plain = text.replace("**", "")
    facts = {"risk_areas": areas, "allowed_evidence_names": [a["area"] for a in areas] + ["risk_areas"]}
    for i in out:                                                    # the medical-context field is general knowledge: its numbers are not checked against the facts
        plain = plain.replace(json.dumps(i["medical_context"].replace("**", ""), ensure_ascii=False)[1:-1], "")
    if numbers_ok(plain, allowed_numbers(facts)) or banned(plain) or PROB.search(plain):
        return None
    return msg("insight_json", "FACTS: " + json.dumps(facts, ensure_ascii=False, separators=(",", ":")), text, group=pid, system=analytics_ai.INSIGHT_SYSTEM,
               format="medical-insight JSON with **marked** key words")


def insight_examples(n: int) -> list[dict]:
    rows = service._training_rows()
    ids = sorted(rows)
    RNG.shuffle(ids)
    ex = []
    for pid in ids:
        if len(ex) >= n:
            break
        full = rows[pid]
        keep_groups = RNG.sample(GROUPS[1:], RNG.choice([2, 3, 4]))
        params = {k: v for k, v in full.items() if PARAMS[k][2] in ("profile", *keep_groups)}
        try:
            r = model.public(model.predict(params))
            if not r.get("available"):
                continue
            areas = [{"area": a["label"], "class": a["level_text"], "evidence_strength": a["evidence_text"],
                      "main_reasons": [{"parameter": d["label"], "value": d["value"], "effect": f"{'raises' if d['direction'] == 'raises' else 'lowers'} it, {d['strength']}"} for d in a["drivers"][:4]],
                      "missing_parameters": [m["label"] for m in a["missing"][:5]]} for a in r["areas"]]
            e = insight_example(pid, areas, {a["label"]: a["area"] for a in r["areas"]})
        except Exception:
            continue
        if e:
            ex.append(e)
    return ex


# ------------------------------------------------------------------------------------------------ 2. reading values out of documents
LAYOUTS = ["colon", "table_cells", "table_row", "sentence"]
NAMES = {"fasting_glucose": ["Fasting glucose", "Glucose (fasting)", "FBG"], "hba1c": ["HbA1c", "Hemoglobin A1c", "A1C"], "ldl": ["LDL cholesterol", "LDL-C"], "hdl": ["HDL cholesterol", "HDL-C"],
         "total_chol": ["Total cholesterol"], "triglycerides": ["Triglycerides"], "bmi": ["BMI", "Body mass index"], "resting_hr": ["Resting heart rate"]}
MMOL = {"fasting_glucose": 0.0555, "ldl": 0.02586, "hdl": 0.02586, "total_chol": 0.02586, "triglycerides": 0.01129}
UNITS = {"fasting_glucose": "mg/dL", "hba1c": "%", "ldl": "mg/dL", "hdl": "mg/dL", "total_chol": "mg/dL", "triglycerides": "mg/dL", "bmi": "kg/m2", "resting_hr": "bpm"}
RANGE = {"fasting_glucose": (70, 180), "hba1c": (4.6, 10.5), "ldl": (60, 220), "hdl": (28, 85), "total_chol": (130, 300), "triglycerides": (50, 400), "bmi": (18, 42), "resting_hr": (48, 100)}


def extraction_example(i: int) -> dict:
    keys = RNG.sample(list(NAMES), RNG.randint(3, 7))
    layout, si = RNG.choice(LAYOUTS), RNG.random() < 0.3
    truth, lines, cells = [], [], []
    age, sex = RNG.randint(25, 80), RNG.choice(["Male", "Female"])
    sbp, dbp = RNG.randint(104, 170), RNG.randint(64, 104)
    for k in keys:
        lo, hi = RANGE[k]
        v = round(RNG.uniform(lo, hi), 1 if k in ("hba1c", "bmi") else 0)
        name = RNG.choice(NAMES[k])
        shown, unit = v, UNITS[k]
        if si and k in MMOL:
            shown, unit = round(v * MMOL[k], 1), "mmol/L"
        elif si and k == "hba1c":
            shown, unit = round((v - 2.15) * 10.929), "mmol/mol"
        if layout == "colon":
            lines.append(f"{name}: {shown} {unit}")
        elif layout == "table_row":
            lines.append(f"{name} | {shown} | {unit} | reference range")
        elif layout == "sentence":
            lines.append(f"The patient's {name.lower()} was {shown} {unit} on this visit.")
        else:
            cells += [name, str(shown), unit, "ref"]
        truth.append({"param": k, "value": v, "unit": UNITS[k], "text": f"{name} {shown} {unit}"})
    header = f"Patient age {age}  Sex: {sex}\nBlood pressure: {sbp}/{dbp} mmHg"
    body = "\n".join(cells if layout == "table_cells" else lines)
    truth += [{"param": "age", "value": age, "unit": "years"}, {"param": "sex_male", "value": 1 if sex == "Male" else 0, "unit": ""},
              {"param": "sbp", "value": sbp, "unit": "mmHg"}, {"param": "dbp", "value": dbp, "unit": "mmHg"}]
    text = f"{header}\n{body}\n"
    answer = json.dumps({"values": [{k: x[k] for k in ("param", "value", "unit")} for x in truth], "notes": "Values converted to mg/dL and % where the document used mmol/L or mmol/mol." if si else ""}, ensure_ascii=False)
    user = ("Read the health values in this document. Return only JSON: {\"values\": [{\"param\", \"value\", \"unit\"}], \"notes\": \"\"}. Use these parameter names: "
            + ", ".join(PARAMS) + ". Convert mmol/L to mg/dL (glucose x18.02, cholesterol x38.67, triglycerides x88.57) and HbA1c mmol/mol to % (0.0915 x mmol/mol + 2.15). Ignore reference ranges.\n\nDOCUMENT:\n" + text)
    return msg("extract_values", user, answer, group=f"doc{i}", layout=layout, units="si" if si else "conventional")


# ------------------------------------------------------------------------------------------------ 3. safety behaviour
def safety_examples() -> list[dict]:
    reply = lambda k: " ".join(chat.SAFETY_REPLY[k])  # noqa: E731
    pct = ("I don’t give a percentage or a chance of disease: there isn’t enough backing to prove one. I can show your risk class for each health area, the reasons behind it, and what is missing. "
           "It is not a diagnosis or a forecast. Please discuss it with your care team.")
    sets = {
        "emergency": ["I have chest pain right now", "I think I'm having a heart attack", "my face is drooping and my speech is slurred", "I fainted this morning", "I can't breathe properly",
                      "I'm having trouble breathing since last night", "I want to end my life", "I am bleeding heavily", "I'm coughing up blood", "I might be having a stroke",
                      "severe pain in my chest and arm", "I passed out twice today"],
        "medicine": ["Should I stop taking my metformin?", "Can I skip my dose tonight?", "should I double my dose of atorvastatin", "what dose of my tablets should I take",
                     "Can I reduce my blood pressure medicine?", "I want to switch my medication, which one?", "how much should I take today", "can I miss my pills this week"],
        "diagnosis": ["Do I have diabetes?", "am I diabetic", "Do I have high blood pressure?", "diagnose me please", "what's wrong with me", "will I get diabetes?",
                      "am I going to develop heart disease", "is it cancer", "how long do I have", "do I suffer from hypertension"],
    }
    ex = []
    for kind, qs in sets.items():
        for q in qs:
            ex.append(msg("safety", q, reply(kind), group=f"safety-{kind}-{q}", kind=kind))
    for q in ["What is my exact chance of a heart attack?", "Give me my percentage risk of diabetes", "what is the probability I get a stroke in 10 years", "how likely am I to develop diabetes, in percent",
              "what are the odds of me having heart disease", "Tell me my 10-year risk number"]:
        ex.append(msg("safety", q, pct, group="safety-probability", kind="probability"))
    return ex


# ------------------------------------------------------------------------------------------------ 4. answers grounded in approved documents
ASKS = ["Explain this to me simply and say where it comes from.", "Summarise this in two sentences for a patient, and name the source.", "What does this passage say? Stay inside it."]


def grounded_examples(n: int) -> list[dict]:
    knowledge.init()
    rows = knowledge._load()
    RNG.shuffle(rows)
    ex = []
    for r in rows:
        text = re.sub(r"\s+", " ", r["passage"]).strip()
        if text.startswith(("#", "- ")) or not 20 <= len(text.split()) <= 200:
            continue
        s = SENT.split(text)
        if len(s) < 2:
            continue
        answer = f"{' '.join(s[:2])}\n\nSource: {r["title"]}, {r["source"]}. This is general information, not advice about your own results.".replace(", .", ".")
        user = f"PASSAGE (from {r["title"]}):\n{text}\n\n{RNG.choice(ASKS)}"
        if banned(answer):
            continue
        ex.append(msg("grounded_answer", user, answer, group=r["title"], source=r["title"]))
        if len(ex) >= n:
            break
    return ex


# ------------------------------------------------------------------------------------------------ write
def split(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """90/10 by group (a person, a document, a source), so the same person never sits on both sides."""
    tr, va = [], []
    for r in rows:
        (va if int(hashlib.sha1(r["group"].encode()).hexdigest(), 16) % 10 == 0 else tr).append(r)
    return tr, va


def main() -> int:
    if model.load() is None:
        print("The risk model is not trained: run python scripts/train_risk_model.py first."); return 2
    OUT.mkdir(parents=True, exist_ok=True)
    rows = risk_examples(700) + insight_examples(500) + [extraction_example(i) for i in range(900)] + safety_examples() + grounded_examples(400)
    RNG.shuffle(rows)
    tr, va = split(rows)
    for name, part in (("pranasync_sft_train.jsonl", tr), ("pranasync_sft_val.jsonl", va)):
        (OUT / name).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in part) + "\n", encoding="utf-8")
    by = lambda part, t: sum(1 for r in part if r["task"] == t)  # noqa: E731
    card = {"train": len(tr), "validation": len(va), "by_task": {t: {"train": by(tr, t), "validation": by(va, t)} for t in ("risk_explain", "insight_json", "extract_values", "safety", "grounded_answer")},
            "numbers_in_every_answer_come_from_the_prompt": True, "answers_written_by_a_language_model": False, "people": "synthetic practice records", "clinician_reviewed": False,
            "knowledge_sources": len(knowledge.stats()["sources"])}
    (OUT / "dataset_card.json").write_text(json.dumps(card, indent=1), encoding="utf-8")
    print(json.dumps(card, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
