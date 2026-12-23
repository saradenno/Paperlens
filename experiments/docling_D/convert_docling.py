"""Candidate D (Docling): local conversion with setup record and resource measurement.

Upload extension, development experiment. Runs on my Mac in a SEPARATE virtual environment
(~/docling_env), so the app's dependencies are not touched. The app stays on B; nothing here
is imported by the app. No Groq calls, no remote parsing, no paid services.

Steps (one command does all three):
  1. setup record: Python, Docling and dependency versions and licences, machine, venv size;
  2. model download (only the layout and TableFormer models, into a dedicated folder),
     timed and sized separately; model repositories, revisions and licences recorded;
  3. one worker process per PDF, offline (HF_HUB_OFFLINE=1): model loading timed separately
     from two conversions of the same PDF; peak resident memory of the worker recorded.
     The DoclingDocument (structured JSON) and a Markdown view are saved for each PDF.

Fixed settings (no extra models are added during the comparison):
  OCR off (text PDFs); table structure on (TableFormer, Docling's default 'accurate' mode);
  formula and code enrichment off; picture classification, picture description and chart
  extraction off (no generated captions; the paper's own captions are kept); no page,
  picture or table images; remote services and external plugins off; CPU only, 4 threads
  (closer to a server than the Mac's GPU).

Usage (from the paperlens folder):
  ~/docling_env/bin/python experiments/docling_D/convert_docling.py "../../Data/Upload test PDFS/d5ra09726f.pdf"
  ~/docling_env/bin/python experiments/docling_D/convert_docling.py "../../Data/Upload test PDFS"/*.pdf
On a server (see server_phase1.sh): --threads <cores> --tag oracle
Output: ~/paperlens_runs/docling_D_<time>/ (outside OneDrive; copy it into experiments/docling_D/runs/).
"""
import argparse
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
import time
from datetime import datetime
from importlib import metadata
from pathlib import Path

DOCLING_VERSION = "2.159.2"
MODELS_DIR = Path.home() / ".cache" / "docling" / "models_paperlens_D"
PACKAGES = ["docling", "docling-slim", "docling-core", "docling-ibm-models", "docling-parse", "torch", "torchvision",
            "transformers", "huggingface-hub", "numpy", "pypdfium2", "safetensors", "accelerate"]


def maxrss_mb(who):
    r = resource.getrusage(who).ru_maxrss
    return round(r / (1024 * 1024) if sys.platform == "darwin" else r / 1024, 1)  # bytes on macOS, KiB on Linux


def du_mb(path):
    try:
        out = subprocess.run(["du", "-sk", str(path)], capture_output=True, text=True, check=True).stdout
        return round(int(out.split()[0]) / 1024, 1)
    except Exception:
        return None


def sysctl(name):
    try:
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return None


def linux_cpu_ram():
    cpu, ram = None, None
    try:
        for line in open("/proc/cpuinfo"):
            if line.lower().startswith(("model name", "cpu part")):
                cpu = line.split(":", 1)[1].strip(); break
        for line in open("/proc/meminfo"):
            if line.startswith("MemTotal"):
                ram = round(int(line.split()[1]) / 1024 ** 2, 1); break
    except OSError:
        pass
    return cpu, ram


def setup_record():
    pk = {}
    for name in PACKAGES:
        try:
            m = metadata.metadata(name)
            lic = (m.get("License-Expression") or (m.get("License") or "").strip().split("\n")[0][:80] or
                   "; ".join(c for c in m.get_all("Classifier") or [] if c.startswith("License")))
            pk[name] = {"version": metadata.version(name), "licence": lic}
        except metadata.PackageNotFoundError:
            pk[name] = None
    mem = sysctl("hw.memsize") if sys.platform == "darwin" else None
    lcpu, lram = linux_cpu_ram()
    return {"python": sys.version, "executable": sys.executable, "packages": pk,
            "machine": {"platform": platform.platform(), "machine": platform.machine(),
                        "cpu": (sysctl("machdep.cpu.brand_string") if sys.platform == "darwin" else lcpu) or platform.processor(),
                        "cpus": os.cpu_count(), "ram_gb": round(int(mem) / 1024 ** 3, 1) if mem else lram},
            "venv_size_mb": du_mb(sys.prefix)}


def model_record():
    repos = []
    for d in sorted(p for p in MODELS_DIR.iterdir() if p.is_dir()):
        rev = None
        meta = list((d / ".cache" / "huggingface" / "download").rglob("*.metadata"))
        if meta:
            rev = meta[0].read_text().splitlines()[0].strip()     # commit hash written by huggingface_hub
        lic = None
        card = d / "README.md"
        if card.exists():
            for line in card.read_text(errors="ignore").splitlines()[:40]:
                if line.lower().startswith("license:"):
                    lic = line.split(":", 1)[1].strip()
        repos.append({"repo": d.name.replace("--", "/"), "commit": rev, "licence_in_model_card": lic, "size_mb": du_mb(d)})
    return repos


def download():
    from docling.utils.model_downloader import download_models
    t = time.perf_counter()
    download_models(output_dir=MODELS_DIR, progress=True, with_layout=True, with_tableformer=True,
                    with_tableformer_v2=False, with_form_field_classifier=False, with_code_formula=False,
                    with_picture_classifier=False, with_smolvlm=False, with_rapidocr=False, with_easyocr=False)
    return round(time.perf_counter() - t, 1)


def worker(pdf, out_dir, threads=4):
    os.environ["HF_HUB_OFFLINE"] = "1"          # no network during conversion: models must already be local
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    rec = {"pdf": pdf.name, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest()}
    t = time.perf_counter()
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    rec["import_s"] = round(time.perf_counter() - t, 2)
    opts = PdfPipelineOptions(
        artifacts_path=str(MODELS_DIR), do_ocr=False, do_table_structure=True, do_formula_enrichment=False,
        do_code_enrichment=False, do_picture_classification=False, do_picture_description=False,
        do_chart_extraction=False, extract_form_fields=False, generate_page_images=False,
        generate_picture_images=False, generate_table_images=False, enable_remote_services=False,
        allow_external_plugins=False, accelerator_options=AcceleratorOptions(device="cpu", num_threads=threads))
    rec["pipeline_options"] = opts.model_dump(mode="json")
    conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    t = time.perf_counter()
    conv.initialize_pipeline(InputFormat.PDF)
    rec["model_loading_s"] = round(time.perf_counter() - t, 2)
    rec["peak_rss_after_loading_mb"] = maxrss_mb(resource.RUSAGE_SELF)
    results = []
    for i in (1, 2):
        t = time.perf_counter()
        res = conv.convert(pdf)
        rec[f"convert_{i}_s"] = round(time.perf_counter() - t, 2)
        rec[f"status_{i}"] = str(res.status)
        rec[f"errors_{i}"] = [str(e) for e in (res.errors or [])]
        results.append(res)
    rec["peak_rss_worker_mb"] = maxrss_mb(resource.RUSAGE_SELF)
    rec["peak_rss_worker_children_mb"] = maxrss_mb(resource.RUSAGE_CHILDREN)
    doc = results[0].document
    stem = pdf.stem
    (out_dir / f"{stem}.docling.json").write_text(json.dumps(doc.export_to_dict(), ensure_ascii=False))
    (out_dir / f"{stem}.docling.md").write_text(doc.export_to_markdown())
    d1, d2 = doc.export_to_dict(), results[1].document.export_to_dict()
    rec["second_conversion_identical"] = json.dumps(d1, sort_keys=True) == json.dumps(d2, sort_keys=True)
    rec["pages"] = len(doc.pages)
    (out_dir / f"{stem}.worker.json").write_text(json.dumps(rec, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="*")
    ap.add_argument("--out", default=str(Path.home() / "paperlens_runs"))
    ap.add_argument("--worker", nargs=2, metavar=("PDF", "OUT_DIR"))
    ap.add_argument("--threads", type=int, default=4, help="CPU threads for Docling (4 on my Mac; the number of cores on a server)")
    ap.add_argument("--tag", default="", help="label in the run folder name, e.g. oracle")
    a = ap.parse_args()
    if a.worker:
        worker(Path(a.worker[0]), Path(a.worker[1]), a.threads)
        return
    assert metadata.version("docling") == DOCLING_VERSION, f"expected docling {DOCLING_VERSION}"
    out = Path(a.out).expanduser() / f"docling_D_{a.tag + '_' if a.tag else ''}{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)
    run = {"started": datetime.now().isoformat(timespec="seconds"), "setup": setup_record(), "threads": a.threads,
           "measurement": ("wall-clock time with time.perf_counter; peak resident set size (ru_maxrss) of each worker "
                           "process, read inside the worker (RUSAGE_SELF, includes its threads) and of any child "
                           "processes it started (RUSAGE_CHILDREN), and by the parent for all workers. Model loading is "
                           "timed separately from two conversions of the same PDF. Shared libraries count towards RSS; "
                           "macOS may compress memory; one run per PDF on one machine.")}
    if MODELS_DIR.exists() and any(MODELS_DIR.iterdir()):
        run["model_download"] = {"skipped": "models already present", "dir": str(MODELS_DIR)}
    else:
        run["model_download"] = {"seconds": download(), "dir": str(MODELS_DIR)}
    run["models"] = model_record()
    run["models_total_mb"] = du_mb(MODELS_DIR)
    (out / "run.json").write_text(json.dumps(run, indent=1))
    workers = []
    for p in a.pdfs:
        pdf = Path(p).resolve()
        t = time.perf_counter()
        r = subprocess.run([sys.executable, __file__, "--worker", str(pdf), str(out), "--threads", str(a.threads)],
                           capture_output=True, text=True)
        wall = round(time.perf_counter() - t, 1)
        (out / f"{pdf.stem}.worker.log").write_text(r.stdout + "\n--- stderr ---\n" + r.stderr)
        rec = json.loads((out / f"{pdf.stem}.worker.json").read_text()) if r.returncode == 0 else {"pdf": pdf.name}
        rec["worker_wall_s"], rec["returncode"] = wall, r.returncode
        workers.append(rec)
        print(f"{pdf.name}: rc {r.returncode}, loading {rec.get('model_loading_s')} s, convert {rec.get('convert_1_s')} s / "
              f"{rec.get('convert_2_s')} s, peak {rec.get('peak_rss_worker_mb')} MB, wall {wall} s")
    run["workers"] = workers
    run["parent_children_peak_rss_mb"] = maxrss_mb(resource.RUSAGE_CHILDREN)
    (out / "run.json").write_text(json.dumps(run, indent=1))
    print("Setup:", json.dumps({k: (v or {}).get("version") if isinstance(v, dict) else v
                                for k, v in run["setup"]["packages"].items()}))
    print("Models:", json.dumps(run["models"]), "total", run["models_total_mb"], "MB")
    print("Saved:", out)


if __name__ == "__main__":
    main()
