#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/freeze
export PYTHONHASHSEED=0
"${PYTHON:-python3}" -m PyInstaller --clean --noconfirm --log-level WARN \
  --name sidefold --onedir --target-architecture "${TARGET_ARCH:-universal2}" \
  --specpath build/freeze --workpath build/freeze/work --distpath build/freeze/out \
  --paths "$PWD/src" --add-data "$PWD/src/sidefold/web:sidefold/web" \
  scripts/entry.py
