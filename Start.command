#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
./scripts/build-native.sh
./scripts/sidefold serve --open
