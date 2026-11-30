#!/usr/bin/env bash
# Build pico_wifi_ota (.py -> .mpy) in its own directory and stage the compiled
# binaries into a consuming project's pico/lib/ directory (+ boot.py).
# Usage: ./install.sh /path/to/your-project/pico
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <target-pico-dir>"
  echo "Example: $0 ../spyder-fbv-bt/pico"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"

make -C "$SCRIPT_DIR" stage TARGET="$TARGET"
