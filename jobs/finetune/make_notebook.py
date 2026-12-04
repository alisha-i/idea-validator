"""Generates kaggle_qlora.ipynb (kept as code so the notebook is reviewable in a PR diff).

python jobs/finetune/make_notebook.py
"""

from __future__ import annotations

import json
from pathlib import Path

CELLS: list[tuple[str, str]] = [
    (
        "markdown",
        """# M10t — QLoRA fine-tuning of the scoring model (Kaggle, free T4 GPU)

**What this notebook does** (Guide §6.1–6.3):
1. loads the chat-format data built by `jobs/finetune` (`train.jsonl`, `val.jsonl`, `test.jsonl`),
2. scores the **hand-checked test set with the base model** (no fine-tuning) → `pred_base.jsonl`,
3. trains a **QLoRA adapter** on `Qwen2.5-1.5B-Instruct` (4-bit, LoRA r=16) and records every setting + the loss curve,
4. scores the test set again with the **fine-tuned model** → `pred_finetuned.jsonl`,
5. merges the adapter and exports **GGUF q4_k_m** for the llama.cpp container (CPU).

**Before you run:** Settings → Accelerator **GPU T4 x2** (or P100) · Internet **On** (phone-verified account) ·
Add Data → your dataset `scd-scorer-sft` (the three files from `jobs/finetune/data/sft/`).
Then **Run all** (~25–35 min). Download everything in `/kaggle/working/` from the Output tab.

The weights are NOT committed to git (Guide §6.2) — attach the `.gguf` to a GitHub Release.""",
    ),
    (
        "code",
        """%%capture
# Pinned on 28 Nov 2026 (latest on PyPI). unsloth pulls matching torch/transformers/trl/peft/bitsandbytes.
!pip install -q "unsloth==2026.11.12"
""",
    ),
    (
        "code",
        """import glob, json, os, platform, time, inspect
import torch

SEED = 3407
BASE_MODEL = "unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit"   # 1.5B params, pre-quantised 4-bit (QLoRA)
MAX_LEN = 2048          # our prompts are ~1.5k tokens (rubric + 10 evidence quotes)
HP = dict(lora_r=16, lora_alpha=16, lora_dropout=0.0, lr=2e-4, epochs=3, batch_size=2, grad_accum=4,
          warmup_steps=5, weight_decay=0.01, scheduler="linear", optimizer="adamw_8bit", max_len=MAX_LEN, seed=SEED)
OUT = "/kaggle/working"

def find(name):
    hits = glob.glob(f"/kaggle/input/**/{name}", recursive=True)
    assert hits, f"{name} not found — add your dataset with train/val/test.jsonl"
    return hits[0]

def load(name):
    with open(find(name), encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]

train, val, test = load("train.jsonl"), load("val.jsonl"), load("test.jsonl")
print(len(train), "train ·", len(val), "val ·", len(test), "test ·", torch.cuda.get_device_name(0))
assert not ({r["idea_id"] for r in train} & {r["idea_id"] for r in test}), "split leak"
""",
    ),
    (
        "code",
        """from unsloth import FastLanguageModel

model, tokenizer = FastLanguageModel.from_pretrained(model_name=BASE_MODEL, max_seq_length=MAX_LEN,
                                                     load_in_4bit=True, dtype=None)

def generate(model, rows, tag):
    \"\"\"Greedy decoding with the scorer's exact system+user turns; writes pred_<tag>.jsonl for finetune.evaluate.\"\"\"
    FastLanguageModel.for_inference(model)
    out = []
    for i, r in enumerate(rows):
        prompt = tokenizer.apply_chat_template(r["messages"][:2], tokenize=False, add_generation_prompt=True)
        ids = tokenizer(prompt, return_tensors="pt").to("cuda")
        t0 = time.perf_counter()
        with torch.no_grad():
            gen = model.generate(**ids, max_new_tokens=220, do_sample=False, temperature=None, top_p=None,
                                 pad_token_id=tokenizer.eos_token_id)
        text = tokenizer.decode(gen[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
        out.append({"example_id": r["example_id"], "text": text, "latency_ms": (time.perf_counter() - t0) * 1000})
        if i < 2: print(r["example_id"], "→", text[:200])
    with open(f"{OUT}/pred_{tag}.jsonl", "w", encoding="utf-8") as fh:
        for o in out: fh.write(json.dumps(o, ensure_ascii=False) + "\\n")
    return out

base_preds = generate(model, test, "base")
print("base model predictions:", len(base_preds))
""",
    ),
    (
        "code",
        """from datasets import Dataset
from trl import SFTTrainer, SFTConfig

model = FastLanguageModel.get_peft_model(
    model, r=HP["lora_r"], lora_alpha=HP["lora_alpha"], lora_dropout=HP["lora_dropout"], bias="none",
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    use_gradient_checkpointing="unsloth", random_state=SEED)

def to_text(rows):
    return Dataset.from_list([{"text": tokenizer.apply_chat_template(r["messages"], tokenize=False)} for r in rows])

ds_train, ds_val = to_text(train), to_text(val)
lens = [len(tokenizer(x)["input_ids"]) for x in ds_train["text"]]
print("tokens per example: max", max(lens), "mean", sum(lens) // len(lens))

# SFTConfig renamed max_seq_length -> max_length in newer trl; pass whichever this version has.
cfg_args = dict(output_dir=f"{OUT}/runs", per_device_train_batch_size=HP["batch_size"],
                gradient_accumulation_steps=HP["grad_accum"], num_train_epochs=HP["epochs"], learning_rate=HP["lr"],
                warmup_steps=HP["warmup_steps"], weight_decay=HP["weight_decay"], lr_scheduler_type=HP["scheduler"],
                optim=HP["optimizer"], logging_steps=5, eval_strategy="epoch", save_strategy="no", seed=SEED,
                report_to="none", dataset_text_field="text", fp16=not torch.cuda.is_bf16_supported(),
                bf16=torch.cuda.is_bf16_supported())
params = inspect.signature(SFTConfig.__init__).parameters
cfg_args["max_length" if "max_length" in params else "max_seq_length"] = MAX_LEN
if "eval_strategy" not in params: cfg_args["evaluation_strategy"] = cfg_args.pop("eval_strategy")
trainer = SFTTrainer(model=model, processing_class=tokenizer, train_dataset=ds_train, eval_dataset=ds_val,
                     args=SFTConfig(**cfg_args))
try:  # learn only the assistant's JSON, not the long rubric prompt
    from unsloth.chat_templates import train_on_responses_only
    trainer = train_on_responses_only(trainer, instruction_part="<|im_start|>user\\n",
                                      response_part="<|im_start|>assistant\\n")
    HP["train_on_responses_only"] = True
except Exception as e:
    print("train_on_responses_only unavailable:", e); HP["train_on_responses_only"] = False

t0 = time.time()
stats = trainer.train()
train_minutes = round((time.time() - t0) / 60, 1)
history = trainer.state.log_history
print(stats, "·", train_minutes, "min")
""",
    ),
    (
        "code",
        """ft_preds = generate(model, test, "finetuned")

import unsloth, trl, transformers, peft
log = {"base_model": BASE_MODEL, "hyperparameters": HP, "train_examples": len(train), "val_examples": len(val),
       "test_examples": len(test), "train_minutes": train_minutes, "gpu": torch.cuda.get_device_name(0),
       "final_train_loss": stats.training_loss,
       "val_loss_by_epoch": [h["eval_loss"] for h in history if "eval_loss" in h],
       "train_loss_curve": [{"step": h["step"], "loss": h["loss"]} for h in history if "loss" in h],
       "versions": {"unsloth": unsloth.__version__, "trl": trl.__version__, "transformers": transformers.__version__,
                    "peft": peft.__version__, "torch": torch.__version__, "python": platform.python_version()}}
with open(f"{OUT}/training_log.json", "w") as fh: json.dump(log, fh, indent=2)
print(json.dumps({k: log[k] for k in ("final_train_loss", "val_loss_by_epoch", "train_minutes")}, indent=2))
""",
    ),
    (
        "code",
        """# quick sanity check (the real table is computed in the repo by finetune.evaluate against YOUR labels)
import re
def ok(t, r):
    m = re.search(r"\\{.*\\}", t, re.S)
    try: o = json.loads(m.group()) if m else None
    except Exception: return False
    valid = {e for e in re.findall(r"\\[(card_[A-Za-z0-9]+#c\\d+)\\]", r["messages"][1]["content"])}
    return isinstance(o, dict) and (o.get("abstained") or (o.get("evidence_ids") and set(o["evidence_ids"]) <= valid))
for tag, preds in (("base", base_preds), ("finetuned", ft_preds)):
    print(tag, "valid JSON with real evidence ids:", sum(ok(p["text"], r) for p, r in zip(preds, test)), "/", len(test))
""",
    ),
    (
        "code",
        """model.save_pretrained(f"{OUT}/adapter"); tokenizer.save_pretrained(f"{OUT}/adapter")   # small LoRA adapter (~70 MB)
try:
    model.save_pretrained_gguf(f"{OUT}/gguf", tokenizer, quantization_method="q4_k_m")
except Exception as e:
    print("GGUF export via unsloth failed:", e, "— falling back to merged 16-bit + llama.cpp convert")
    model.save_pretrained_merged(f"{OUT}/merged", tokenizer, save_method="merged_16bit")
    !git clone -q --depth 1 https://github.com/ggml-org/llama.cpp /tmp/llama.cpp
    !pip install -q -r /tmp/llama.cpp/requirements/requirements-convert_hf_to_gguf.txt
    !python /tmp/llama.cpp/convert_hf_to_gguf.py {OUT}/merged --outtype q8_0 --outfile {OUT}/gguf/scorer-q8_0.gguf
!ls -la {OUT} {OUT}/gguf
""",
    ),
    (
        "markdown",
        """## After the run
Download from the **Output** tab: `pred_base.jsonl`, `pred_finetuned.jsonl`, `training_log.json` and the `.gguf` file.
Then in the repo (see `jobs/finetune/README.md` §4):
```
copy pred_*.jsonl training_log.json  eval\\results\\finetune\\
copy *.gguf  models\\scorer-q4_k_m.gguf          (models/ is git-ignored)
python -m finetune.evaluate predictions --name base      --file eval/results/finetune/pred_base.jsonl
python -m finetune.evaluate predictions --name finetuned --file eval/results/finetune/pred_finetuned.jsonl
python -m finetune.evaluate table
```""",
    ),
]


def build() -> dict:
    cells = []
    for kind, src in CELLS:
        cell: dict = {"cell_type": kind, "metadata": {}, "source": src.strip("\n").splitlines(keepends=True)}
        if kind == "code":
            cell |= {"execution_count": None, "outputs": []}
        cells.append(cell)
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
            "kaggle": {"accelerator": "gpu", "isInternetEnabled": True},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


if __name__ == "__main__":
    path = Path(__file__).resolve().parent / "kaggle_qlora.ipynb"
    path.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", path)
