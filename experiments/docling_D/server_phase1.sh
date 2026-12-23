#!/usr/bin/env bash
# Phase 1 hosting feasibility test for candidate D (Docling) on a Linux server.
# Development measurement only: it installs Docling in its own environment, downloads the same two
# models, and converts the five upload PDFs exactly as on my Mac. It does NOT install the app, open
# web ports, use the Groq key or change any deployment. Works on Ubuntu for ARM (Oracle Ampere A1)
# and for x86 (for example a Google Cloud trial server).
#
# Expects in the home folder: convert_docling.py, this script, and ~/pdfs/ with the five PDFs.
# Run:  bash server_phase1.sh
set -euo pipefail

DOCLING_VERSION="2.159.2"
TORCH_VERSION="2.16.0"
TORCHVISION_VERSION="0.29.2"
CORES="$(nproc)"
TAG="${TAG:-$(hostname -s)}"

echo "== Machine"
uname -a
lscpu | grep -E "Architecture|Model name|^CPU\(s\)" || true
free -m
df -h ~ | tail -1

echo "== System packages (Python venv support only)"
sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip

echo "== Separate environment ~/docling_env"
python3 -m venv ~/docling_env
~/docling_env/bin/pip install --upgrade pip
# CPU-only PyTorch from PyTorch's own CPU index: the default Linux packages on PyPI also pull in the
# NVIDIA CUDA libraries (several GB), which a server without a GPU does not use.
if ! ~/docling_env/bin/pip install "torch==${TORCH_VERSION}" "torchvision==${TORCHVISION_VERSION}" \
        --index-url https://download.pytorch.org/whl/cpu; then
    echo "!! CPU build ${TORCH_VERSION} not found on the CPU index; stopping so nothing is installed silently."
    echo "!! Tell Claude which versions https://download.pytorch.org/whl/cpu offers for this machine."
    exit 1
fi
~/docling_env/bin/pip install "docling==${DOCLING_VERSION}"
~/docling_env/bin/pip freeze > ~/docling_env_freeze.txt
du -sh ~/docling_env

echo "== Conversion of the five PDFs (models downloaded on the first run; timed separately)"
ls -l ~/pdfs/*.pdf
~/docling_env/bin/python ~/convert_docling.py ~/pdfs/*.pdf --threads "${CORES}" --tag "${TAG}"
cp ~/docling_env_freeze.txt "$(ls -d ~/paperlens_runs/docling_D_${TAG}_* | tail -1)/"
echo "== Done. Copy ~/paperlens_runs/docling_D_${TAG}_* back to my Mac (see the instructions)."
