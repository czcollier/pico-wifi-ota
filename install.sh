#!/usr/bin/env bash
# Copy boot.py and pico_wifi_ota/ into any MicroPython project's Pico sync folder.
# Usage: ./install.sh /path/to/your-project/pico
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <target-pico-dir>"
  echo "Example: $0 ../spyder-fbv-bt/pico"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="$1"

mkdir -p "$TARGET/pico_wifi_ota"
cp "$SCRIPT_DIR/boot.py" "$TARGET/boot.py"
cp "$SCRIPT_DIR/pico_wifi_ota/"*.py "$TARGET/pico_wifi_ota/"

echo "Installed boot.py and pico_wifi_ota/ into: $TARGET"
