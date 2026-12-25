"""Exact prompt-token counts for the increasing-k prompts (no model calls).

Counts each prompt with tiktoken's o200k_base encoding, then adds Groq's chat-template overhead,
measured on the 19 k = 10 prompts, which are identical to my frozen main run's prompts (whose
Groq prompt_tokens are known). Run in your own Mac Terminal (the first run downloads the encoding):

  python3 experiments/increasing_k/count_tokens.py
"""
import json
import statistics
from pathlib import Path

import tiktoken

HERE = Path(__file__).resolve().parent
RUN = sorted((HERE / "runs").glob("offline_*"))[-1]
enc = tiktoken.get_encoding("o200k_base")
data = json.loads((RUN / "offline_check.json").read_text())
prompts = json.loads((RUN / "prompts.json").read_text())
measured = {r["question"]: r["frozen_prompt_tokens_measured"] for r in data["rows"] if r["k"] == 10}
over = [measured[q] - len(enc.encode(prompts[f"{q}|k10"])) for q in measured]
overhead = statistics.median(over)
print(f"{RUN.name}: template overhead from {len(over)} identical k = 10 prompts: median {overhead}, range {min(over)}-{max(over)}")
out = {}
for key, p in prompts.items():
    out[key] = len(enc.encode(p)) + overhead
for q in measured:
    print(f"{q:12s} k10 {out[q + '|k10']:5d}  k20 {out[q + '|k20']:5d}  k30 {out[q + '|k30']:5d}")
for k in (10, 20, 30):
    vals = [v for kk, v in out.items() if kk.endswith(f"|k{k}")]
    print(f"k = {k}: total {sum(vals)}, largest {max(vals)}")
(RUN / "tokens_exact.json").write_text(json.dumps({"overhead": overhead, "tokens": out}, indent=1))
