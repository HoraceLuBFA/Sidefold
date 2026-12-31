#!/bin/bash
# Non-destructive checks. All write scenarios use a temporary demo profile.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/src"
python_bin=$(command -v python3)
python_bin="${PYTHON:-$python_bin}"
"$python_bin" -m unittest discover -s tests -v
if command -v node >/dev/null 2>&1; then
  for js in src/sidefold/web/*.js; do node --check "$js"; done
  node tests/group_editor.js
fi
if [ "$(uname -s)" = Darwin ]; then
  ./scripts/build-native.sh
  /usr/bin/clang -DVALIDATE_ONLY -Wall -Werror -fobjc-arc -mmacosx-version-min=14.0 \
    -framework Foundation -framework NetFS native/VolumeMount.m -o build/validate-volume
  "$python_bin" tests/native_validation.py
  /usr/bin/clang -fsyntax-only -Wall -Werror -fobjc-arc -mmacosx-version-min=14.0 native/Menu.m
fi
