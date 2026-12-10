# Miasma task runner. Run `just` with no arguments to list the recipes.
#
# Recipes run under bash whatever your interactive shell is (fish included).

set shell := ["bash", "-euo", "pipefail", "-c"]

# Serial port of the Presto. mpremote's `auto` picks the first USB serial device it finds.
# Override per command: PRESTO_PORT=/dev/cu.usbmodem1101 just repl
presto_port := env("PRESTO_PORT", "auto")
mpremote := "uv run --frozen mpremote connect " + presto_port

# Pinned sources for the vendored firmware modules. Keep these in step with the Presto firmware;
# see "Updating the firmware" in README.md.
presto_ref := "v2.0.0"
micropython_lib_ref := "ee4bb8ff139e24c42b739935fbd8ec7c4d061e02"
pimoroni_stubs_ref := "924b6ede397a573a1c4f1c9f82488bc09a6bf0e1"

# Frozen pure-Python modules in the Presto firmware (pimoroni/presto modules/py_frozen, minus boot.py).
presto_frozen_modules := "ezwifi lsm6ds3 presto psram qwstpad touch"

# Modules whose 2024 pimoroni-pico-stubs declare exactly the names the firmware exposes.
# The audit is described in stubs/README.md; repeat it whenever the firmware changes.
pimoroni_stub_modules := "adcfft breakout_as7262 breakout_bme68x breakout_bmp280 breakout_dotmatrix breakout_encoder breakout_encoder_wheel breakout_icp10125 breakout_ltr559 breakout_matrix11x7 breakout_mics6814 breakout_msa301 breakout_pmw3901 breakout_potentiometer breakout_rgbmatrix5x5 breakout_rtc breakout_sgp30 breakout_trackball breakout_vl53l5cx cppmem jpegdec pimoroni_bus qrcode"

# List the recipes
default:
    @just --list --unsorted

# ─── Host environment ────────────────────────────────────────────────────────

# Install host tools into .venv and MicroPython stubs into ./typings
setup:
    uv sync --frozen
    just stubs

# Reinstall the locked MicroPython stub packages into ./typings
stubs:
    rm -rf typings
    uv export --frozen --only-group stubs --no-hashes | uv pip install --target typings --requirements -

# ─── Quality gate ────────────────────────────────────────────────────────────

# Run every check: lint, format, type check and MicroPython compile
check: lint typecheck compile

# Lint and check formatting with ruff
lint:
    uv run --frozen ruff check
    uv run --frozen ruff format --check

# Apply ruff's autofixes and formatting
fix:
    uv run --frozen ruff check --fix
    uv run --frozen ruff format

# Type check against the MicroPython and Presto stubs with basedpyright
typecheck:
    uv run --frozen basedpyright

# Compile every device-side file with mpy-cross to catch syntax MicroPython rejects
compile:
    #!/usr/bin/env bash
    set -euo pipefail
    output_directory="$(mktemp -d)"
    trap 'rm -rf "$output_directory"' EXIT
    compiled_count=0
    while IFS= read -r -d '' source_file; do
        uv run --frozen mpy-cross -o "$output_directory/$(basename "$source_file" .py).mpy" "$source_file"
        compiled_count=$((compiled_count + 1))
    done < <(find src tools tests -name '*.py' -print0)
    echo "mpy-cross compiled $compiled_count files"

# ─── Device ──────────────────────────────────────────────────────────────────

# List the serial devices mpremote can see
devices:
    uv run --frozen mpremote devs

# Open a REPL on the Presto (Ctrl-] or Ctrl-x to leave)
repl:
    {{ mpremote }} repl

# Show the Presto's filesystem
ls path="/":
    {{ mpremote }} fs tree -s :{{ path }}

# Run a script with src/ mounted at /remote. Writes nothing to flash.
run script="src/main.py":
    {{ mpremote }} mount src run {{ script }}

# Copy the Presto's whole filesystem, secrets.py included, into backups/ (gitignored)
backup:
    #!/usr/bin/env bash
    set -euo pipefail
    destination="backups/$(date +%Y%m%dT%H%M%S)"
    mkdir -p "$destination"
    {{ mpremote }} fs cp -r :/ "$destination/"
    echo "Backed up the Presto to $destination"

# Copy src/ onto the Presto's flash, then reset it. Replaces the device's main.py.
[confirm("This writes src/ to the Presto's flash and replaces its main.py. Run `just backup` first. Continue? [y/N]")]
deploy:
    #!/usr/bin/env bash
    set -euo pipefail
    shopt -s nullglob
    cd src
    entries=()
    for entry in *; do
        case "$entry" in
            secrets.example.py | __pycache__) continue ;;
        esac
        entries+=("$entry")
    done
    # mpremote compares SHA-256 hashes and skips files that are already up to date.
    {{ mpremote }} fs cp -r "${entries[@]}" :
    {{ mpremote }} reset

# Hard-reset the Presto, which runs its boot.py and main.py
reset:
    {{ mpremote }} reset

# Install a micropython-lib or GitHub package into the Presto's /lib (writes to flash)
mip package:
    {{ mpremote }} mip install {{ package }}

# ─── Firmware stubs ──────────────────────────────────────────────────────────

# Regenerate stubs/device by introspecting the connected Presto's C modules (read-only on the device)
stubs-device:
    #!/usr/bin/env bash
    set -euo pipefail
    raw_output="$(mktemp)"
    trap 'rm -f "$raw_output"' EXIT
    {{ mpremote }} run tools/describe_modules.py > "$raw_output"
    rm -rf stubs/device
    mkdir -p stubs/device
    # The device prints CRLF line endings and starts each file with a marker line.
    tr -d '\r' < "$raw_output" | awk -v root="stubs/device" '
        index($0, "### stub-file: ") == 1 {
            if (stub_path != "") close(stub_path)
            stub_path = root "/" substr($0, 16)
            directory = stub_path
            sub(/\/[^\/]*$/, "", directory)
            system("mkdir -p \"" directory "\"")
            next
        }
        stub_path == "" && $0 != "" { print "unexpected output before the first stub: " $0 > "/dev/stderr"; exit 1 }
        stub_path != "" { print > stub_path }
    '
    echo "Wrote $(find stubs/device -name '*.pyi' | wc -l | tr -d ' ') stub files to stubs/device"

# Re-download the frozen firmware modules into stubs/frozen from the pinned refs
vendor-frozen:
    #!/usr/bin/env bash
    set -euo pipefail
    presto_base="https://raw.githubusercontent.com/pimoroni/presto/{{ presto_ref }}"
    library_base="https://raw.githubusercontent.com/micropython/micropython-lib/{{ micropython_lib_ref }}"
    rm -rf stubs/frozen
    mkdir -p stubs/frozen/umqtt stubs/frozen/urllib
    for module in {{ presto_frozen_modules }}; do
        curl -fsSL "$presto_base/modules/py_frozen/$module.py" -o "stubs/frozen/$module.py"
    done
    curl -fsSL "$library_base/micropython/umqtt.simple/umqtt/simple.py" -o stubs/frozen/umqtt/simple.py
    curl -fsSL "$library_base/micropython/urllib.urequest/urllib/urequest.py" -o stubs/frozen/urllib/urequest.py
    curl -fsSL "$library_base/micropython/drivers/storage/sdcard/sdcard.py" -o stubs/frozen/sdcard.py
    curl -fsSL "$library_base/python-stdlib/datetime/datetime.py" -o stubs/frozen/datetime.py
    # Both projects are MIT licensed, and the MIT terms require copies to carry the licence text.
    curl -fsSL "$presto_base/LICENSE" -o stubs/frozen/LICENSE.pimoroni-presto
    curl -fsSL "$library_base/LICENSE" -o stubs/frozen/LICENSE.micropython-lib
    echo "Vendored $(find stubs/frozen -name '*.py' | wc -l | tr -d ' ') frozen modules into stubs/frozen"

# Re-download the audited 2024 Pimoroni stubs into stubs/pimoroni from the pinned ref
vendor-pimoroni-stubs:
    #!/usr/bin/env bash
    set -euo pipefail
    stubs_base="https://raw.githubusercontent.com/pimoroni/pimoroni-pico-stubs/{{ pimoroni_stubs_ref }}/pimoroni_pico-stubs"
    rm -rf stubs/pimoroni
    for module in {{ pimoroni_stub_modules }}; do
        mkdir -p "stubs/pimoroni/$module"
        curl -fsSL "$stubs_base/$module/__init__.pyi" -o "stubs/pimoroni/$module/__init__.pyi"
    done
    echo "Vendored $(find stubs/pimoroni -name '*.pyi' | wc -l | tr -d ' ') Pimoroni stub modules into stubs/pimoroni"
