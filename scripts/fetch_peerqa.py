"""Build the app's data folder from the official PeerQA v1.0 release (run during the Render
build, and the same on my Mac). Nothing from PeerQA is stored in the repository.

Steps, each stopping with a clear error when something is wrong:
  1. download peerqa-data-v1.0.zip from TUdatalib (the source given in PeerQA's README);
  2. check that its papers.jsonl has exactly the SHA-256 of the file my v1 evaluation used;
  3. keep only the lines of my 23 selected papers, unchanged, and check the subset's SHA-256;
  4. copy my approved article-only filter (stored in config/) after checking its v1
     fingerprint; the filter itself is applied by the unchanged rag_core.load_paper;
  5. write the paper list, a data manifest and the PeerQA attribution and licence.

PeerQA: Baumgärtner, T., Briscoe, T., & Gurevych, I. (2025). PeerQA: A scientific question
answering dataset from peer reviews. https://arxiv.org/abs/2502.13668 — data and questions
CC BY-NC-SA 4.0 (the selected EGU paper's text is CC BY 4.0).

Usage:
  python scripts/fetch_peerqa.py                      (download; used on Render)
  python scripts/fetch_peerqa.py --zip path/to.zip    (use a zip already downloaded)
"""

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = json.loads((ROOT / "config" / "v1_reference.json").read_text(encoding="utf-8"))
OUT = Path(os.environ.get("PAPERLENS_DATA_DIR", ROOT / "backend" / "data"))
URL = ("https://tudatalib.ulb.tu-darmstadt.de/bitstream/handle/tudatalib/4467/"
       "peerqa-data-v1.0.zip?sequence=1&isAllowed=y")
ATTRIBUTION = """PeerQA v1.0 (selected papers only)

Source: https://tudatalib.ulb.tu-darmstadt.de/handle/tudatalib/4467 (code: https://github.com/UKPLab/peerqa)
Authors: Tim Baumgärtner, Ted Briscoe, Iryna Gurevych
Paper: PeerQA: A Scientific Question Answering Dataset from Peer Reviews (2025), https://arxiv.org/abs/2502.13668
Licence: CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/
(The EGU Earth Surface Dynamics paper's text is published under CC BY 4.0.)

Changes: only the lines of the selected papers are kept, unchanged. For two F1000 papers,
review reports and author replies are left out when the app reads them (article-only
filter, applied in code; the data lines themselves are unchanged).
"""


class FetchError(SystemExit):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def download():
    print(f"Downloading PeerQA v1.0 from {URL}")
    try:
        with urllib.request.urlopen(URL, timeout=120) as r:
            if r.status != 200:
                raise FetchError(f"PeerQA download failed: HTTP {r.status}")
            return r.read()
    except OSError as e:
        raise FetchError(f"PeerQA download failed: {e}")


# TUdatalib now puts a bot check (Anubis) in front of downloads, so a build server may get an
# HTML page instead of the zip. Then the selected papers' lines can be supplied as a Render secret
# file (never in GitHub): gzip + base64 of exactly the subset this script writes. It is accepted
# only if its SHA-256 equals the subset fingerprint checked against my evaluation (v1_reference.json).
SUBSET_SECRET = Path(os.environ.get("PAPERLENS_PEERQA_SUBSET", "/etc/secrets/peerqa_subset.jsonl.gz.b64"))


def subset_from_secret(path):
    import base64
    import gzip
    data = path.read_bytes()
    subset = gzip.decompress(base64.b64decode(b"".join(data.split()))) if path.name.endswith(".b64") else data
    if sha(subset) != REF["subset_sha256"]:
        raise FetchError(f"{path} does not match the subset fingerprint (expected {REF['subset_sha256']}, "
                         f"got {sha(subset)}). Stopping.")
    print(f"Using the selected papers' lines from {path}: matches the v1 subset fingerprint")
    return subset


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", help="use this zip instead of downloading")
    a = ap.parse_args()
    if not a.zip and SUBSET_SECRET.exists():
        write_outputs(subset_from_secret(SUBSET_SECRET), source=f"secret file {SUBSET_SECRET.name}",
                      zip_sha=None, source_sha=REF["papers_jsonl_sha256"] + " (verified when the subset was made)")
        return
    raw = Path(a.zip).read_bytes() if a.zip else download()
    print(f"zip: {len(raw):,} bytes, sha256 {sha(raw)}")
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise FetchError("The download is not a zip file; the PeerQA source may have changed.")
    members = [n for n in z.namelist() if n.endswith("papers.jsonl")]
    if len(members) != 1:
        raise FetchError(f"Expected one papers.jsonl in the zip, found {members}.")
    papers = z.read(members[0])
    got = sha(papers)
    if got != REF["papers_jsonl_sha256"]:
        raise FetchError(f"papers.jsonl differs from the version my evaluation used "
                         f"(expected {REF['papers_jsonl_sha256']}, got {got}). Stopping.")
    print("papers.jsonl matches the v1 fingerprint")

    ids = set(REF["paper_ids"])
    lines = [line for line in papers.decode("utf-8").splitlines(keepends=True) if json.loads(line)["paper_id"] in ids]
    subset = "".join(lines).encode("utf-8")
    if sha(subset) != REF["subset_sha256"]:
        raise FetchError("The selected papers' lines differ from the subset checked against my evaluation.")
    found = {json.loads(line)["paper_id"] for line in lines}
    if found != ids:
        raise FetchError(f"Papers missing from the release: {sorted(ids - found)}")
    write_outputs(subset, source=URL, zip_sha=sha(raw), source_sha=got)


def write_outputs(subset, source, zip_sha, source_sha):
    ids = set(REF["paper_ids"])
    lines = subset.decode("utf-8").splitlines(keepends=True)
    found = {json.loads(line)["paper_id"] for line in lines}
    if found != ids:
        raise FetchError(f"Papers missing from the subset: {sorted(ids - found)}")

    filt = ROOT / "config" / "Article-only filter.csv"
    if sha(filt.read_bytes()) != REF["filter_sha256"]:
        raise FetchError("config/Article-only filter.csv differs from the filter frozen in v1.")

    (OUT / "peerqa-data-v1.0").mkdir(parents=True, exist_ok=True)
    (OUT / "Data").mkdir(parents=True, exist_ok=True)
    (OUT / "peerqa-data-v1.0" / "papers.jsonl").write_bytes(subset)
    shutil.copyfile(filt, OUT / "Data" / "Article-only filter.csv")
    (OUT / "ATTRIBUTION.txt").write_text(ATTRIBUTION, encoding="utf-8")

    # Titles and paragraph counts, read with the unchanged v1 rag_core (filter applied).
    sys.path.insert(0, str(ROOT / "backend" / "pipeline"))
    os.chdir(OUT)
    import rag_core
    listing = []
    for pid in sorted(ids):
        title, paras = rag_core.load_paper(pid)
        listing.append({"paper_id": pid, "title": title, "article_only": pid in rag_core.ARTICLE_ONLY_REQUIRED,
                        "n_paragraphs": sum(1 for p in paras.values() if p["type"] not in rag_core.SKIP_TYPES)})
    listing.sort(key=lambda p: p["title"].lower())
    (OUT / "papers.json").write_text(json.dumps(listing, indent=1, ensure_ascii=False), encoding="utf-8")
    (OUT / "data_manifest.json").write_text(json.dumps({
        "source": source, "zip_sha256": zip_sha, "source_sha256": source_sha, "subset_sha256": sha(subset),
        "subset_lines": len(lines), "papers": len(listing), "filter_sha256": REF["filter_sha256"],
        "licence": "CC BY-NC-SA 4.0 (PeerQA); see ATTRIBUTION.txt"}, indent=1), encoding="utf-8")
    print(f"Wrote {len(lines)} lines for {len(listing)} papers to {OUT}")


if __name__ == "__main__":
    main()
