# Modern task runner for pico-wifi-ota (uses `uv` + `mpy-cross`)

default:
    @just --list

# Compile pico_wifi_ota/*.py -> dist/pico_wifi_ota/*.mpy
build:
    uv run --project {{justfile_directory()}} python {{justfile_directory()}}/tools/build.py build

# Build and stage compiled .mpy binaries + boot.py into a consuming project's pico/ dir
stage target:
    uv run --project {{justfile_directory()}} python {{justfile_directory()}}/tools/build.py stage "{{target}}"

# Remove compiled dist/ artifacts
clean:
    rm -rf {{justfile_directory()}}/dist
