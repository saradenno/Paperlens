"""Check that the app builds exactly what my frozen v1 pipeline built, without model calls.

For each record of my final development run (20261219-104355: #30, #0, #1, RAG and
baseline) the app's service.build_job must give the same title, the same retrieved
paragraph IDs, ranks, BM25 scores and text, and the same request body (prompt text,
model and generation settings). It also checks that the app's paper file holds the
same lines as PeerQA's papers.jsonl for every selected paper, that the pipeline files
match the v1 fingerprints, and how "What's missing" is read for display.

Generated wording is not compared: the model samples at temperature 1.0.

Run from my 02_Skills folder (after build_paper_subset.py):
  python3 App/paperlens/scripts/check_equivalence.py
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

SKILLS = Path.cwd()
APP = Path(__file__).resolve().parent.parent
DEV_RUN = SKILLS / "Outputs/step3_dev_runs/20261219-104355/responses.jsonl"
FULL_PAPERS = SKILLS / "peerqa-data-v1.0/papers.jsonl"
MANIFEST = SKILLS / "Config/v1/manifest.json"
OUT = APP / "checks"

os.environ["PAPERLENS_DATA_DIR"] = str(APP / "backend" / "data")
sys.path.insert(0, str(APP / "backend"))
import service  # noqa: E402  (changes the working directory to the data folder)

results = []


def check(name, ok, detail=""):
    results.append({"check": name, "passed": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""))


# 1. Pipeline files and filter match v1.
v = service.VERIFICATION
check("pipeline files and filter match the v1 fingerprints", v["verified"],
      {k: c["match"] for k, c in v["files"].items()})

# 2. The app's paper file holds the same lines as PeerQA's file for every selected paper.
ids = set(json.loads(MANIFEST.read_text(encoding="utf-8"))["papers"]["paper_ids"])
with open(FULL_PAPERS, encoding="utf-8") as f:
    full = [line for line in f if json.loads(line)["paper_id"] in ids]
subset = (APP / "backend/data/peerqa-data-v1.0/papers.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
check(f"paper text identical to PeerQA for all {len(ids)} selected papers ({len(full)} lines)", full == subset)
check("paper list has one entry per selected paper", {p["paper_id"] for p in service.paper_list()} == ids)

# 3. Development examples: retrieval and the exact request body.
records = [json.loads(line) for line in open(DEV_RUN, encoding="utf-8")]
for r in records:
    job = service.build_job(r["paper_id"], r["question"], r["mode"])
    tag = f"{r['question_nr']} {r['mode']}"
    check(f"{tag}: same title", job["title"] == r["title"], f"{job['title']!r} vs {r['title']!r}")
    got = [(p["pid"], p["text"]) for p in job["retrieved"]]
    want = [(p["pid"], p["text"]) for p in r["retrieved"]]
    check(f"{tag}: same paragraph IDs, order and text", got == want,
          f"app {[g[0] for g in got]} vs v1 {[w[0] for w in want]}")
    check(f"{tag}: same BM25 scores", all(abs(a["score"] - b["score"]) < 1e-9 for a, b in zip(job["retrieved"], r["retrieved"])))
    check(f"{tag}: same request body (prompt, model and settings)", job["request_body"] == r["request_body"])

# 4. Reading "What's missing" for display (the raw answer stays unchanged).
cases = [
    ("explicit nothing", "Answer: X [P74]\nWhat's missing: Nothing - the passages answer the question.", "nothing"),
    ("names missing information", "Answer: The passages do not say.\n\nWhat's missing: The average word count per text.", "stated"),
    ("line omitted", "Answer: AES means smiling faces are judged older. [P7]", "omitted"),
    ("curly apostrophe and bold", "**Answer:** X [P1]\n**What’s missing:** Nothing.", "nothing"),
]
for name, text, expected in cases:
    got = service.read_rag_answer(text)["missing_status"]
    check(f"What's missing read as '{expected}' ({name})", got == expected, got)
dev_rag = {r["question_nr"]: r for r in records if r["mode"] == "rag"}
for nr, expected in (("#30", "nothing"), ("#0", "nothing"), ("#1", "stated")):
    got = service.read_rag_answer(dev_rag[nr]["answer"])["missing_status"]
    check(f"{nr} development answer read as '{expected}'", got == expected, got)

OUT.mkdir(exist_ok=True)
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
passed = sum(r["passed"] for r in results)
(OUT / f"equivalence_{stamp}.json").write_text(json.dumps(
    {"saved": stamp, "dev_run": str(DEV_RUN.relative_to(SKILLS)), "passed": passed, "total": len(results),
     "results": results}, indent=1, ensure_ascii=False), encoding="utf-8")
print(f"{passed} of {len(results)} checks passed. Report: checks/equivalence_{stamp}.json")
sys.exit(0 if passed == len(results) else 1)
