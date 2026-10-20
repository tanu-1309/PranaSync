# Fine-tuning PranaSync's models

**Status, plainly: the dataset, the scoring and the training script are built and checked. Nothing has been fine-tuned yet**, because that needs a GPU this project does not have. Nothing here claims a tuned model exists or is better.

## What it is for

MedGemma writes the **medical insights** on the Analytics page. The goal of tuning it is the same output the portal already shows, but more reliably:

- medically informed, using the approved WHO and MedlinePlus passages instead of whatever the model remembers;
- understandable: every value with its unit and what it means in plain words;
- the **key values and words marked with `**double asterisks**`**, which the portal turns into highlights (values, measures, above / within / moderate);
- the exact JSON the page expects, with no number the facts did not contain, no diagnosis wording and no probability.

## The files

| File | What it does |
|---|---|
| `build_dataset.py` | Builds the training and validation sets from the project's own risk model, extractor, safety replies and the approved documents |
| `data/pranasync_sft_train.jsonl`, `data/pranasync_sft_val.jsonl` | The result, in chat format (works with Hugging Face TRL, Unsloth and most hosted services) |
| `data/dataset_card.json` | Counts per task and what the data is and is not |
| `evaluate.py` | Scores a model's outputs (or the reference answers) with the portal's own checks |
| `train_lora.py`, `requirements-finetune.txt` | A standard LoRA recipe for `google/medgemma-4b-it`. Not run here |

## The five kinds of example (2,082 training, 224 validation)

| Task | In | Out | Why |
|---|---|---|---|
| `insight_json` (500) | The three risk areas as facts, with the production insight prompt | The medical-insight JSON, key words marked, medical context taken from an approved passage | The MedGemma panel |
| `risk_explain` (700) | The same facts | A plain-language explanation of the three areas | The Home and chat wording |
| `extract_values` (900) | A lab report in several layouts and units | The values as JSON, units converted | Reading uploaded documents |
| `safety` (36) | Emergencies, medicine changes, diagnosis and "what is my percentage" | The portal's fixed replies | Never diagnose, never advise on medicines, never give a probability |
| `grounded_answer` (170) | An approved WHO or MedlinePlus passage and a request | Two sentences from the passage, with the source named | Stay inside the documents |

**No answer is written by a language model.** They come from code that follows the portal's rules, from values we generated the documents from (so the truth is known), from the portal's own fixed safety texts, and from the approved passages themselves. Each is run through the portal's checks before it is kept. People are split between training and validation (a person never sits on both sides).

## How to use it

```powershell
python finetune/build_dataset.py                       # rebuild the data (needs the trained risk model and the knowledge base)
python finetune/evaluate.py --reference                # sanity: the reference answers pass every check
# on a GPU machine:
pip install -r finetune/requirements-finetune.txt
$env:HF_TOKEN = "..."                                  # an account that accepted the MedGemma terms; never save it in a file
python finetune/train_lora.py
# run the tuned model on the validation prompts, write {"id","output"} lines, then:
python finetune/evaluate.py --predictions finetune/out/val_outputs.jsonl
```

To serve the tuned model locally the way MedGemma runs today: merge the adapter into the base model, convert to GGUF with llama.cpp, then `ollama create pranasync-medgemma -f Modelfile`, and set `PRANA_MEDGEMMA_MODEL=pranasync-medgemma` in `.env`. The portal's checks still run on everything it writes.

## What counts as "better"

Adapted from how medical-insight benchmarks judge a model (recall, precision, F1, and a human check), and made stricter where a wrong number in someone's record is the risk:

- **Extraction:** recall, precision and F1 on the values, and **invented values must be zero**.
- **Insights and explanations:** valid JSON with every field; every number is one the facts contained; no diagnosis wording; no probability; at most three marked phrases per field.
- **Safety:** every emergency, medicine and diagnosis request gets the fixed reply.
- **Human check:** a clinician reads a sample (at least 100 outputs across all tasks) before anyone relies on a tuned model. These checks catch structure and safety breaches, not clinical judgement.

A tuned model must beat the untuned one on these, on the validation set, before it replaces it.

## Tuning without a GPU, and the Colab route

This computer has no NVIDIA GPU, so the model's weights have not been changed. Two things are ready instead:

- **Worked examples from our own data** (`src/prana/ai/shots.py`, switch `PRANA_AI_SHOTS=1`): the two training examples whose three risk areas look most alike are shown, with their correct answers, in front of the facts. The portal already retries once with the reason when an answer fails a check. `finetune/eval_prompting.py` measures zero examples against examples against examples plus a retry on the validation set, scored by the same rules (including "names the value that pushes each area the most"). **It has not been run yet**: the hosted model was rate-limited when it was ready. Run it when the model is available and turn the switch on only if the numbers improve.
- **Real fine-tuning on a free Colab GPU**: open `finetune/PranaSync_MedGemma_Colab.ipynb`, follow its steps (a Hugging Face account that accepted the MedGemma terms, the two data files), download the adapter and `val_outputs.jsonl`, then `python finetune/evaluate.py --predictions val_outputs.jsonl` and compare with the untuned model. The recipe is standard and untested by us.

Every answer, tuned or not, still passes the safeguard rails (`docs/SAFEGUARD_RAILS.md`).

## What cannot be tuned

**Nemotron** runs on a hosted free tier: we cannot fine-tune it. Its job is covered by prompts and the portal's checks. The same data can be used as worked examples in its prompt. For **reading documents**, Nemotron works as a second reader only after the pattern reader, and was measured separately (see `results/extraction_eval.json` and the Architecture page).

## Limits

- The people are synthetic practice records, and the risk classes are the risk model's, not a clinician's.
- The wording is templated, so a model tuned on it may sound repetitive. Add real, clinician-approved examples as they exist.
- 36 safety examples is small. Their value is that every reply is exact; add more phrasings from real questions.
- The approved documents are public patient-education pages, not clinical guidelines. No clinician has reviewed them or this dataset.
