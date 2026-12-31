#!/bin/bash
# Check the exact release asset in a user-specified directory, then run demo tests.
set -euo pipefail
folder="$(cd "${1:?Pass a directory with the zip and SHA256SUMS.txt}" && pwd -P)"
cd "$(dirname "$0")/.."
mkdir -p build
stage=$(mktemp -d "$PWD/build/Sidefold verify XXXXXXXX")
version=$(./scripts/sidefold --version)
file="Sidefold-$version-universal.zip"
expected=$(awk -v f="$file" '$2 == f {print $1}' "$folder/SHA256SUMS.txt")
[[ "$expected" =~ ^[a-f0-9]{64}$ ]]
(cd "$folder" && printf '%s  %s\n' "$expected" "$file" | shasum -a 256 -c -)
ditto -x -k "$folder/$file" "$stage"
app="$stage/Sidefold.app"
codesign --verify --strict --deep "$app"
export SIDEFOLD_TEST_BINARY="$app/Contents/MacOS/Sidefold"
lipo "$SIDEFOLD_TEST_BINARY" -verify_arch arm64 x86_64
test "$("$SIDEFOLD_TEST_BINARY" --version)" = "$version"
export PYTHONPATH="$PWD/src"
"${PYTHON:-python3}" -m unittest discover -s tests -p test_service.py -v
printf '%s\n' "$app" > build/verified-app.txt
