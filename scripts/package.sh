#!/bin/bash
# Package the staged app and validate a fresh extraction like a downloaded zip.
set -euo pipefail
cd "$(dirname "$0")/.."
app="$(cat build/bundle-path.txt)"
tool="$app/Contents/MacOS/Sidefold"
version=$("$tool" --version)
[ "$version" = "$(plutil -extract CFBundleShortVersionString raw -o - "$app/Contents/Info.plist")" ]
codesign --verify --strict --deep "$app"
for binary in "$tool" "$app/Contents/Resources/engine/sidefold" "$app"/Contents/Resources/bin/{FinderFavorites,bridge,VolumeMount,FolderPicker.app/Contents/MacOS/FolderPicker}; do
    lipo "$binary" -verify_arch arm64 x86_64
done
mkdir -p dist
filename="Sidefold-$version-universal.zip"
zip="$PWD/dist/$filename"
ditto -c -k --keepParent --norsrc --noextattr "$app" "$zip"
(cd dist && shasum -a 256 "$filename" > SHA256SUMS.txt && shasum -a 256 -c SHA256SUMS.txt)
stage=$(mktemp -d "$PWD/build/验收 Sidefold XXXXXXXX")
ditto -x -k "$zip" "$stage"
testapp="$stage/Sidefold.app"
codesign --verify --deep --strict "$testapp"
export SIDEFOLD_TEST_BINARY="$testapp/Contents/MacOS/Sidefold"
[ "$("$SIDEFOLD_TEST_BINARY" --version)" = "$version" ]
printf '%s\n' "$testapp" > build/test-app-path.txt
export PYTHONPATH="$PWD/src"
"${PYTHON:-python3}" -m unittest discover -s tests -p 'test_service.py' -v
printf 'Release candidate is ready in %s\n' "$zip"
