# Modern task runner for pico-wifi-ota (uses `uv` + `mpy-cross`)

default:
    @just --list

# Compile pico_wifi_ota/*.py -> dist/pico_wifi_ota/*.mpy
build:
    uv run pico-wifi-ota build

# Build and stage compiled .mpy binaries + boot.py into a consuming project's pico/ dir
stage target:
    uv run pico-wifi-ota stage "{{target}}"

# Remove compiled dist/ artifacts
clean:
    rm -rf {{justfile_directory()}}/dist
