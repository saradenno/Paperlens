"""Count prompt tokens for the D2 and D-M prompts of Upload experiment 8 (no model calls).

Uses tiktoken's o200k_base encoding (gpt-oss's text encoding). The first run downloads the encoding
file, so run it in your own Mac Terminal, not in a sandbox without internet.

Groq's reported prompt_tokens also include the chat template. The overhead is measured on the
seven control prompts that are identical to Upload experiment 7's D prompts (same text, Groq counts
known), and added to every count so the numbers are comparable with Groq's.

Usage: python3 experiments/docling_D/count_prompt_tokens.py [dm_prompts.json] [exp7 responses.jsonl]
(without arguments it uses the experiment 8 and experiment 7 run folders)
"""
import json
import statistics
import sys
from pathlib import Path

import tiktoken

RUNS = Path(__file__).resolve().parent / "runs"
PROMPTS = sys.argv[1] if len(sys.argv) > 1 else str(RUNS / "dm_DM_20261225" / "dm_prompts.json")
EXP7 = sys.argv[2] if len(sys.argv) > 2 else str(RUNS / "answer_validation_calls_20261225-105554" / "responses.jsonl")

enc = tiktoken.get_encoding("o200k_base")
prompts = json.load(open(PROMPTS))
groq = {}
for line in open(EXP7):
    r = json.loads(line)
    if r["version"] == "D":
        groq[r["body"]["messages"][0]["content"]] = r["usage"]["prompt_tokens"]
over = [groq[p] - len(enc.encode(p)) for p in prompts.values() if p in groq]
overhead = statistics.median(over)
print(f"template overhead from {len(over)} identical prompts: median {overhead}, range {min(over)}-{max(over)}")
rows = {}
for key, p in prompts.items():
    q, arm = key.split("|")
    n = len(enc.encode(p))
    rows.setdefault(q, {})[arm] = {"o200k": n, "groq_equivalent": n + overhead, "groq_measured": groq.get(p)}
for q, r in rows.items():
    a, b = r["D2"], r["D-M"]
    print(f"{q:4s} D2 {a['groq_equivalent']:5d} (measured {a['groq_measured']})  D-M {b['groq_equivalent']:5d}  "
          f"change {100 * (b['groq_equivalent'] - a['groq_equivalent']) / a['groq_equivalent']:+.0f}%")
json.dump({"overhead": overhead, "rows": rows}, open(PROMPTS.replace("dm_prompts.json", "dm_tokens.json"), "w"), indent=1)
