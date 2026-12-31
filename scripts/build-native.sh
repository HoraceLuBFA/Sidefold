#!/bin/bash
# Native bridge, optional offline visibility helper and folder/mount UI.
set -euo pipefail
cd "$(dirname "$0")/.."
out="${1:-build/native}"
mkdir -p "$out/FolderPicker.app/Contents/MacOS"
common=(-Os -fobjc-arc -Wall -Wextra -Werror -Wno-unused-parameter -Wno-deprecated-declarations -arch arm64 -arch x86_64 -mmacosx-version-min=14.0 -framework Foundation)
for name in bridge FinderFavorites; do
  /usr/bin/clang "${common[@]}" -framework CoreServices -Wl,-sectcreate,__TEXT,__info_plist,native/Helper.plist "native/$name.m" -o "$out/$name"
done
/usr/bin/clang "${common[@]}" -framework NetFS native/VolumeMount.m -o "$out/VolumeMount"
cp native/Picker.plist "$out/FolderPicker.app/Contents/Info.plist"
/usr/bin/clang "${common[@]}" -framework AppKit native/FolderPicker.m -o "$out/FolderPicker.app/Contents/MacOS/FolderPicker"
for name in bridge FinderFavorites VolumeMount FolderPicker.app; do
  /usr/bin/codesign --force -s "${SIGN_IDENTITY:--}" --options runtime --identifier "app.sidefold.$name" "$out/$name"
  /usr/bin/codesign --verify --strict "$out/$name"
done
