"""Build the app's data folder from my Skills folder: only the papers of my selected
questions (from Config/v1/manifest.json), with their lines copied unchanged from PeerQA's
papers.jsonl, and the approved article-only filter copied unchanged.

PeerQA is CC BY-NC-SA 4.0 (Baumgärtner, Briscoe and Gurevych, 2025); the subset keeps that
licence and its credit. Where the hosted app gets this folder from is still open.

Run from my 02_Skills folder:
  python3 App/paperlens/scripts/build_paper_subset.py
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

SKILLS = Path.cwd()
OUT = Path(__file__).resolve().parent.parent / "backend" / "data"
MANIFEST = SKILLS / "Config/v1/manifest.json"
PAPERS = SKILLS / "peerqa-data-v1.0/papers.jsonl"
FILTER = SKILLS / "Data/Article-only filter.csv"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if sha(PAPERS) != manifest["sha256"]["peerqa-data-v1.0/papers.jsonl"]:
        sys.exit("papers.jsonl differs from the file frozen in v1.")
    if sha(FILTER) != manifest["sha256"]["Data/Article-only filter.csv"]:
        sys.exit("The article-only filter differs from the file frozen in v1.")
    ids = set(manifest["papers"]["paper_ids"])
    (OUT / "peerqa-data-v1.0").mkdir(parents=True, exist_ok=True)
    (OUT / "Data").mkdir(parents=True, exist_ok=True)
    kept = 0
    with open(PAPERS, encoding="utf-8") as src, open(OUT / "peerqa-data-v1.0/papers.jsonl", "w", encoding="utf-8") as dst:
        for line in src:
            if json.loads(line)["paper_id"] in ids:
                dst.write(line)
                kept += 1
    shutil.copyfile(FILTER, OUT / "Data/Article-only filter.csv")

    sys.path.insert(0, str(SKILLS / "Config/v1/files/Code"))
    import rag_core  # the frozen copy; reads the full papers.jsonl from my Skills folder
    papers = []
    for pid in sorted(ids):
        title, paras = rag_core.load_paper(pid)
        n = sum(1 for p in paras.values() if p["type"] not in rag_core.SKIP_TYPES)
        papers.append({"paper_id": pid, "title": title, "article_only": pid in rag_core.ARTICLE_ONLY_REQUIRED,
                       "n_paragraphs": n})
    papers.sort(key=lambda p: p["title"].lower())
    (OUT / "papers.json").write_text(json.dumps(papers, indent=1, ensure_ascii=False), encoding="utf-8")
    (OUT / "data_manifest.json").write_text(json.dumps({
        "source": "PeerQA v1.0 papers.jsonl (CC BY-NC-SA 4.0), lines for my selected papers copied unchanged",
        "source_sha256": manifest["sha256"]["peerqa-data-v1.0/papers.jsonl"],
        "subset_sha256": sha(OUT / "peerqa-data-v1.0/papers.jsonl"), "subset_lines": kept, "papers": len(papers),
        "filter_sha256": sha(OUT / "Data/Article-only filter.csv"), "v1_manifest_sha256": sha(MANIFEST)},
        indent=1), encoding="utf-8")
    print(f"Wrote {kept} lines for {len(papers)} papers to {OUT}")


if __name__ == "__main__":
    main()
