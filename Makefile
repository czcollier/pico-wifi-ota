# Build system for pico-wifi-ota:
# Compiles pico_wifi_ota/*.py -> dist/pico_wifi_ota/*.mpy (MicroPython v6.3 bytecode)
# and stages compiled binaries into any consuming project's pico/lib/ directory.

VENV_DIR  := .venv
MPY_CROSS := $(shell command -v mpy-cross 2>/dev/null || echo $(VENV_DIR)/bin/mpy-cross)
PKG_NAME  := pico_wifi_ota
DIST_DIR  := dist
SRC_FILES := $(wildcard $(PKG_NAME)/*.py)
MPY_FILES := $(patsubst $(PKG_NAME)/%.py,$(DIST_DIR)/$(PKG_NAME)/%.mpy,$(SRC_FILES))

.PHONY: all build stage clean ensure-mpy-cross

all: build

ensure-mpy-cross:
	@if [ ! -x "$(MPY_CROSS)" ]; then \
		echo "Bootstrapping local mpy-cross in $(VENV_DIR)..."; \
		python3 -m venv "$(VENV_DIR)"; \
		"$(VENV_DIR)/bin/pip" install -q mpy-cross; \
	fi

$(DIST_DIR)/$(PKG_NAME)/%.mpy: $(PKG_NAME)/%.py | ensure-mpy-cross
	@mkdir -p $(DIST_DIR)/$(PKG_NAME)
	"$(MPY_CROSS)" -O2 -o $@ $<

$(DIST_DIR)/boot.py: boot.py
	@mkdir -p $(DIST_DIR)
	cp $< $@

build: ensure-mpy-cross $(MPY_FILES) $(DIST_DIR)/boot.py
	@echo "Built $(words $(MPY_FILES)) .mpy modules in $(DIST_DIR)/$(PKG_NAME)/"

# Stage compiled binaries into a consuming project's pico/ directory:
#   make stage TARGET=/path/to/project/pico
stage: build
	@if [ -z "$(TARGET)" ]; then \
		echo "Error: TARGET is required (e.g. make stage TARGET=../spyder-fbv-bt/pico)"; \
		exit 1; \
	fi
	@mkdir -p "$(TARGET)/lib/$(PKG_NAME)"
	@rm -f "$(TARGET)/lib/$(PKG_NAME)"/*.mpy "$(TARGET)/lib/$(PKG_NAME)"/*.py
	cp $(DIST_DIR)/$(PKG_NAME)/*.mpy "$(TARGET)/lib/$(PKG_NAME)/"
	cp $(DIST_DIR)/boot.py "$(TARGET)/boot.py"
	@echo "Staged compiled $(PKG_NAME) (.mpy) + boot.py -> $(TARGET)/"

clean:
	rm -rf $(DIST_DIR)
