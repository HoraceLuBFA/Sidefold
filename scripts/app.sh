#!/bin/bash
# Stage a new bundle. The work tree must not supply runtime settings or credentials.
set -euo pipefail
cd "$(dirname "$0")/.."
app="$(mktemp -d "$PWD/build/bundle-XXXXXXXX")/Sidefold.app"
res="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$res/Licenses"
cp native/Info.plist "$app/Contents/"
cp LICENSE licenses/*.txt "$res/Licenses/"
"${PYTHON:-python3}" - "$res/Licenses" <<'PY'
from importlib.metadata import distribution
from pathlib import Path
import shutil,sys,sysconfig
dest=Path(sys.argv[1])
shutil.copyfile(Path(sysconfig.get_path("stdlib"))/"LICENSE.txt",dest/"Python.txt")
dist=distribution("pyinstaller")
copying=next(p for p in dist.files if p.name=="COPYING.txt")
shutil.copyfile(dist.locate_file(copying),dest/"PyInstaller.txt")
PY
./scripts/build-native.sh "$res/bin"
ditto --noextattr --noqtn build/freeze/out/sidefold "$res/engine"
clang -Os -Wall -Werror -fobjc-arc -arch arm64 -arch x86_64 -mmacosx-version-min=14.0 \
    -framework Foundation -framework AppKit native/Menu.m -o "$app/Contents/MacOS/Sidefold"
icons="${app%/*}/Sidefold.iconset"; mkdir "$icons"
sips -s format png -z 1024 1024 src/sidefold/web/icon.svg --out "${app%/*}/icon.png" >/dev/null
for s in 16 32 128 256 512; do
  for scale in 1 2; do
    d=$((s*scale))
    postfix=""; if [ "$scale" -eq 2 ]; then postfix="@2x"; fi
    sips -z "$d" "$d" "${app%/*}/icon.png" --out "$icons/icon_${s}x${s}${postfix}.png" >/dev/null
  done
done
iconutil -c icns "$icons" -o "$res/Sidefold.icns"
codesign --force -s "${SIGN_IDENTITY:--}" --options runtime "$app"
codesign --verify --strict --deep --verbose=1 "$app"
"$app/Contents/MacOS/Sidefold" --version
printf '%s\n' "$app" > build/bundle-path.txt
printf 'Created %s\n' "$app"
