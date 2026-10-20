# ruff: noqa: E702
"""Fine-tune MedGemma on the PranaSync dataset with LoRA. NOT run in this project's environment: it needs a GPU (about 16 GB of video memory with 4-bit loading).

    pip install -r finetune/requirements-finetune.txt
    set HF_TOKEN=...            # a Hugging Face token whose account accepted the MedGemma terms (never put it in a file)
    python finetune/build_dataset.py
    python finetune/train_lora.py --out finetune/out/pranasync-medgemma-lora
    python finetune/evaluate.py --predictions finetune/out/val_outputs.jsonl      # after running the tuned model on the validation prompts

LoRA trains a few million extra weights and leaves the base model unchanged, so it is cheap and the result can be thrown away. The recipe is a standard one and has not been tested here:
check the library versions in requirements-finetune.txt against the model card before a long run, and watch the validation loss: if it starts rising, stop (the dataset is small and templated, so overfitting is the main risk).
"""
import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "finetune" / "data"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="google/medgemma-4b-it", help="the base model on Hugging Face")
    ap.add_argument("--out", default=str(ROOT / "finetune" / "out" / "pranasync-medgemma-lora"))
    ap.add_argument("--epochs", type=float, default=2.0)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--max-len", type=int, default=3072)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--tasks", default="insight_json,risk_explain,safety,grounded_answer,extract_values", help="comma list: which kinds of example to train on")
    a = ap.parse_args()
    if not os.getenv("HF_TOKEN"):
        print("Set HF_TOKEN first (an account that accepted the MedGemma terms)."); return 2

    import torch  # imported late so the file can be read and linted without the heavy libraries
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    keep = set(a.tasks.split(","))
    ds = load_dataset("json", data_files={"train": str(DATA / "pranasync_sft_train.jsonl"), "validation": str(DATA / "pranasync_sft_val.jsonl")})
    ds = ds.filter(lambda r: r["task"] in keep).map(lambda r: {"messages": r["messages"]}, remove_columns=["id", "task", "group", "meta"])
    tok = AutoTokenizer.from_pretrained(a.base, token=os.environ["HF_TOKEN"])
    model = AutoModelForCausalLM.from_pretrained(
        a.base, token=os.environ["HF_TOKEN"], torch_dtype=torch.bfloat16, device_map="auto",
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16))
    lora = LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, task_type="CAUSAL_LM", target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    cfg = SFTConfig(output_dir=a.out, num_train_epochs=a.epochs, learning_rate=a.lr, per_device_train_batch_size=1, gradient_accumulation_steps=16, max_length=a.max_len,
                    lr_scheduler_type="cosine", warmup_ratio=0.05, logging_steps=10, eval_strategy="steps", eval_steps=100, save_steps=100, save_total_limit=2, bf16=True, report_to="none")
    SFTTrainer(model=model, args=cfg, train_dataset=ds["train"], eval_dataset=ds["validation"], peft_config=lora, processing_class=tok).train()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    print(f"LoRA adapter saved in {a.out}. Next: run it on the validation prompts and score it with finetune/evaluate.py before using it anywhere.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
