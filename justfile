# Miasma task runner. Run `just` with no arguments to list the recipes.
#
# Recipes run under bash whatever your interactive shell is (fish included).

set shell := ["bash", "-euo", "pipefail", "-c"]

# Every recipe that talks to a Presto over USB takes which one as its first argument, before any of its own, as in
# `just cycle mog`. It can be a name, which scripts/presto_names.py looks up under `devices` in config/config.json, an
# identifier or a port. Without one it is `auto`, the only Presto that is plugged in, and with two the recipe stops and
# lists them. host/presto_port.py decides, for mpremote too.
presto_tool := "uv run --frozen python host/presto_port.py"

# Runs another recipe of this file, from inside a recipe.
just := quote(just_executable()) + " --justfile " + quote(justfile()) + " --working-directory ."

# Pinned sources for the vendored firmware modules. Keep these in step with the Presto firmware;
# see "Update the firmware" in docs/The-Presto.md.
presto_ref := "v2.0.0"
micropython_lib_ref := "ee4bb8ff139e24c42b739935fbd8ec7c4d061e02"
pimoroni_stubs_ref := "924b6ede397a573a1c4f1c9f82488bc09a6bf0e1"

# Pinned sources for the third-party sensor drivers. `just vendor-drivers` copies them into stubs/drivers, for every
# release, the type checker and the logic tests. The lsm6dsox driver comes from micropython_lib_ref, whose
# copy is identical to version 1.1.0 on micropython-lib's master.
dfrobot_as3935_ref := "1d974051b06a0d3930311fc47a98b1fabfb1f35c"
micropython_samples_ref := "6c4b362c0c0eb2ab8424dbe63587283154293ad0"
micropython_lis3mdl_ref := "c4fdb898458c09079972dfd288a51552d6ce23f1"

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

# Run every check: lint, format, type check, MicroPython compile, and the logic tests for the device and the host
check: lint typecheck compile test test-host

# update our local clone
up:
    git fetch --all --prune --tags --prune-tags --recurse-submodules=yes
    git pull --all --prune --rebase
    git submodule update --remote

# Lint and check formatting with ruff
lint:
    uv run --frozen ruff check
    uv run --frozen ruff format --check

# Apply ruff's autofixes and formatting
fix:
    prettier --write .
    uv run --frozen ruff check --fix
    uv run --frozen ruff format

# Type check src/, boot/, tools/ and tests/ against the MicroPython and Presto stubs, and host/ and scripts/ against CPython
typecheck:
    uv run --frozen basedpyright
    uv run --frozen basedpyright --project host

# Compile every device-side file with mpy-cross to catch syntax MicroPython rejects
compile:
    #!/usr/bin/env bash
    set -euo pipefail
    output_directory="$(mktemp -d)"
    trap 'rm -rf "$output_directory"' EXIT
    compiled_count=0
    while IFS= read -r -d '' source_file; do
        uv run --frozen mpy-cross -march=armv7emsp -o "$output_directory/$(basename "$source_file" .py).mpy" "$source_file"
        compiled_count=$((compiled_count + 1))
    done < <(find src boot tools tests -name '*.py' -print0)
    echo "mpy-cross compiled $compiled_count files"

# Run the logic tests in tests/ on the MicroPython 1.29 Unix port (brew install micropython)
test:
    #!/usr/bin/env bash
    set -euo pipefail
    if ! command -v micropython > /dev/null; then
        echo "The tests need the MicroPython 1.29 Unix port. Install it with: brew install micropython" >&2
        exit 1
    fi
    micropython -c "import sys; found = sys.implementation.version[:2]; assert found == (1, 29), 'MicroPython 1.29 expected, found %d.%d' % found"
    # The default heap, 2 MB, left some tests without a free block as large as the card that they fill.
    micropython -X heapsize=4M tests/run_tests.py

# Run the tests for host/ and scripts/, which run on this computer, under the CPython in .venv
test-host:
    uv run --frozen python -m unittest discover --start-directory scripts --top-level-directory scripts
    uv run --frozen python -m unittest discover --start-directory host --top-level-directory host

# ─── Commits and pushes ──────────────────────────────────────────────────────

# Commit every change in the docs/ wiki, then in the code with the wiki's new pointer; runs `just check` if code changed
commit $message $wiki_message="":
    uv run --frozen python host/commit_and_push.py commit --message "$message" --wiki-message "$wiki_message"

# Push the docs/ wiki's master, then this branch, once the wiki holds the commit that the code records
push:
    uv run --frozen python host/commit_and_push.py push

# ─── Updates over the air ────────────────────────────────────────────────────

# Both need .env, a copy of .env.example, and 1Password's `op`, which fills in the secrets that it names. Both put
# config/config.json beside that Presto's releases, where it looks for its config file.
# `bench` builds from a clean checkout. `mog` offers the same pack again, once the bench Presto has said over MQTT that the
# release is confirmed, so there is nothing new to check.
# Offer a Presto a release and the config file: a new release for `bench`, or the one that bench has confirmed for `mog`
release name="bench":
    #!/usr/bin/env bash
    set -euo pipefail
    if [ {{ quote(name) }} = bench ]; then
        {{ just }} check
    fi
    op run --env-file=.env -- uv run --frozen python host/release.py release {{ quote(name) }}

# With a name, only that Presto gets the file, and `mog` only once `bench` has the same one.
# Give both Prestos config/config.json without a release, or only the one that you name
config name="all":
    op run --env-file=.env -- uv run --frozen python host/release.py config {{ quote(name) }}

# ─── Device ──────────────────────────────────────────────────────────────────

# List the serial devices mpremote can see
devices:
    uv run --frozen mpremote devs

# This never opens the port, so Miasma runs on, and two Prestos are listed rather than refused.
# Print the name, the identifier and the port of each connected Presto
id:
    @{{ presto_tool }} list

# Open a REPL on the Presto (Ctrl-] or Ctrl-x to leave)
repl presto="auto":
    {{ presto_tool }} {{ quote(presto) }} mpremote repl

# Show the Presto's filesystem
ls presto="auto" path="/":
    {{ presto_tool }} {{ quote(presto) }} mpremote fs tree -s :{{ path }}

# The credentials are the Presto's own, which the last `just deploy` left at the flash root.
# Run a script with src/ mounted at /remote. Writes nothing to flash.
run presto="auto" script="src/main.py":
    {{ presto_tool }} {{ quote(presto) }} mpremote mount src run {{ script }}

# Set the DS3231 to this computer's clock, in UTC, then reset the Presto. Writes the clock chip, not flash.
set-clock presto="auto":
    #!/usr/bin/env bash
    set -uo pipefail
    identifier="$({{ presto_tool }} {{ quote(presto) }} identify)" || exit 1
    # Reset even when setting the clock failed, so the application runs again, then report the first failure.
    set_status=0
    uv run --frozen python host/set_clock.py --port "$identifier" --source src || set_status=$?
    reset_status=0
    {{ presto_tool }} "$identifier" mpremote reset || reset_status=$?
    if [ "$set_status" -ne 0 ]; then
        exit "$set_status"
    fi
    exit "$reset_status"

# Stopping Miasma for the screenshot means the reset counts one more boot.
# Save a PNG of the Presto's display in screenshots/, or at `output`, then reset it. Writes nothing to the Presto.
screenshot presto="auto" output="":
    #!/usr/bin/env bash
    set -uo pipefail
    identifier="$({{ presto_tool }} {{ quote(presto) }} identify)" || exit 1
    # Taking the screenshot stops Miasma, so reset even when it failed, then report the first failure.
    arguments=(--port "$identifier")
    if [ -n "{{ output }}" ]; then
        arguments+=(--output "{{ output }}")
    fi
    capture_status=0
    uv run --frozen python host/screenshot.py "${arguments[@]}" || capture_status=$?
    reset_status=0
    {{ presto_tool }} "$identifier" mpremote reset || reset_status=$?
    if [ "$capture_status" -ne 0 ]; then
        exit "$capture_status"
    fi
    exit "$reset_status"

# Copy the Presto's whole filesystem, secrets.py included, into backups/, compress, and encrypt
backup presto="auto":
    #!/usr/bin/env bash
    set -euo pipefail
    # A backup holds one Presto's secrets, so its name says which.
    identifier="$({{ presto_tool }} {{ quote(presto) }} identify)"
    date="$(date +%Y%m%dT%H%M%S)"
    destination="backups/miasma-${identifier}-${date}"
    recipient="age1pq10x664vwvg5au2plrxq8tujysx8p3lkrrk5m4j6vgze535scp5f9c7hj6jjz2xelcuycqdvr5k69ka8l9c67xq6f8zay8ncn8fqaxspd42xgu904x75mqf3d5fh6enqc6rfq550kljpyu2c43xggs4fsf2mxk2l3vyjnd2aqnxsenldc397c926yw5rxf54s65stqae5q3untyhl2evvmfzypwvjy45wysezljzyplpll0ke2t43t3dy3gcntdr8rts9ghken9x2uxd7ywc9049dpsgmq6vdum0xtrj0s235xttnj08r9unz626s8kw68gvsrwl7nzqw0l5rh2efxuggnnzh948gjq5qaq4709xzmyfmqgagzd09kjvmxmwv48kz2wy6hkjhvhw2zkc057ftg5nzypc9udr2s03sk6gv98yqtep5twdmmv56xpyzac3ushr9krauc93vq9p7lzm6tca2vvwe8xqarzfp3zfah2kwqstx58745svnue9cn322fwtnrfq5hdvxtwsu65thyn753ds9h5s2u5ygq8k4uwtlhsrppvrurvuc3gz95zt6k5dcnqsxw40lq7gmwpujatyjkjnrzg96kxwh0pg5a3arjmp6qjyj3jx2wj874ldjqgpcswyrhzpdprfx6vds0up36sqgenwr4gapsx78psmsysjta2698hlde6m2xrdfwt3t4xj230xq02aag9qy6z9sxxj93gaa08snnwpdxnx9t3u7vzdp3sq0wkqur7zp2pdqevceayxpwv3ctsqgcymz8f52sntyh3j9phq4xw7sg7f9vx8kn3vcy5l98kxssr65xc3pxc7u9z7kmwkpvk2ajnyeh6h68f00ekxcs2nu630rfd5dzfcq8svsrrxzs5ryxzqrenq9xn3jg7n945n49zmuyjvf3dv5jkwk8keltepfed9apuz6fuxvjwryuk8yhnljzgzg20263mzpj9yyq7e63024hvwepnxv909et0zucn9ehyf70hfzzes2hkzd44gvee5ye4gwsgghwltqvmjwdm6sum7c2fwdgrdagufnkpac3m43vll0g3rgj4fscguarn5d7anqmmk5pw3tl0d2ws3hqxds5yjm43c8ep995gj8d5559ymy8hsdvywe2xajn58wdeyxrf7u3ytt5hdjy27u9xh6mgyv67f4trvnx6kcyxpl69tpdyevg35sqatsfyjjxj6jhjmus7x32095sqay9kd6nknxajzq8pjd5wu4lj2y35acxjqlrgtn4vfwwfdc6hatxlnyfgwjwvvxh2snv5jwddsegpa8hz7d32q9j5zx3d2rt3dn8xmhpwrwa59vdxawz0547lqtx6xlsem8x0qj3ff7z4a3j6knv90d4spqxe97tpj48autn3mvzupns3dnrz0l45pqkaunxkvatag5ee2rrsmppqemz8jzlcmj3p60ndrlwzzk38zx67lywc4jfek5gkeflj6x2xe8jqjv74zggk8v25swnyy4dg3lgpz4nkkt4f4re9uvszyp92n9q7w5qa4esd2vx4275vwxs56j7n8pdf8z2cdhzts60kr9vvq3qaayhfy4uw2uttg9wn0jkqwhzuecsxczrqakuq4rnetj2n3gvlwff8udr30hjk5d2yyes8jau3sjtee3k34vqvhqvk0rzgwrx5gt7f8p8tzfescj7p8ut3gg6uagcl59ex37gk7mlvedekvaupj5hsfas2sa3hcxh0sw94ykakdqdm42qkn8pxtn0v5lgyza9exf5r7tekazqgzy05j7frjhhszsnm0sfvfkspz9eg4052g54frlvhz3t88hgdfpgdxnf9le5rlxwaj27qjvmwwjlhx2m6xnp4278zzjtpncwz7ewc5hslvpdr8m5yv0sfdqxzuv74h0gcdxky2umpvknxgye"
    mkdir -p "${destination}"
    {{ presto_tool }} "${identifier}" mpremote fs cp -r :/ "${destination}/"
    tar -cf "${destination}.tar" "${destination}"
    zstd -9vv "${destination}.tar"
    age --encrypt -r "${recipient}" -o "${destination}.tar.zst.age" "${destination}.tar.zst"
    rm -rf "${destination}"
    rm -rf "${destination}.tar"
    rm -rf "${destination}.tar.zst"
    echo "Backed up the Presto to ${destination}.tar.zst.age"

# The stamp on the factory release clears the boot stage's state, so the release that this writes is the one that runs.
# `just --list` shows the doc attribute below, not this commented-out confirm attribute.
# [confirm("This writes to the Presto's flash and replaces its boot stage. Run `just backup` first. Continue? [y/N]")]
[doc("Write the boot stage and src/, as the factory release, to the Presto's flash, without asking. Run `just backup` first.")]
deploy presto="auto": (_deploy presto)

# Back up the Presto, then deploy to it
cycle presto="auto": (_deploy presto "backup")

# Staging comes first, because it holds every check that can refuse the deploy, and it leaves the Presto alone. The
# backup stops Miasma, and only the reset at the end starts it again.
# Each step names the Presto that was plugged in at the start, so none can reach another one that took its place. That
# one's secrets file is the one that `devices` in config/config.json leads to, and the deploy stops if none does.
# Deploy, running the recipes in `before_writing` between the checks and the first write
_deploy presto *before_writing:
    #!/usr/bin/env bash
    set -euo pipefail
    identifier="$({{ presto_tool }} {{ quote(presto) }} identify)"
    secrets_file="$(uv run --frozen python host/device_secrets.py "$identifier")"
    echo "Presto $identifier gets $secrets_file"
    staged="$(mktemp -d)"
    trap 'rm -rf "$staged"' EXIT
    uv run --frozen python host/release.py stage "$staged" --secrets "$secrets_file"
    for recipe in {{ before_writing }}; do
        {{ just }} "$recipe" "$identifier"
    done
    {{ presto_tool }} "$identifier" mpremote fs cp "$secrets_file" :secrets.py
    # mpremote compares SHA-256 hashes and skips files that are already up to date. It copies in this order, so the
    # entry point comes last.
    {{ presto_tool }} "$identifier" mpremote fs cp -r "$staged/factory" "$staged/boot_stage" "$staged/main.py" :
    {{ presto_tool }} "$identifier" mpremote reset

# Hard-reset the Presto, which runs its boot.py and main.py
reset presto="auto":
    {{ presto_tool }} {{ quote(presto) }} mpremote reset

# Print the boot count in the Presto's RESTARTS.txt, then reset it so Miasma runs again. That reset counts one more boot.
restarts presto="auto":
    #!/usr/bin/env bash
    set -uo pipefail
    identifier="$({{ presto_tool }} {{ quote(presto) }} identify)" || exit 1
    # Reading the file stops main.py, so reset even when the read failed, then report the first failure.
    read_status=0
    {{ presto_tool }} "$identifier" mpremote fs cat :RESTARTS.txt || read_status=$?
    reset_status=0
    {{ presto_tool }} "$identifier" mpremote reset || reset_status=$?
    if [ "$read_status" -ne 0 ]; then
        exit "$read_status"
    fi
    exit "$reset_status"

# The boot after the reset writes 0 and does not count itself. The Presto's own code writes the request, so a Presto
# that cannot read it fails with ImportError.
# Set the boot count in the Presto's RESTARTS.txt to 0, then reset it. Writes to flash.
zero-restarts presto="auto":
    #!/usr/bin/env bash
    echo "Sleeping 10 for the Presto to become available"
    sleep 10
    set -uo pipefail
    identifier="$({{ presto_tool }} {{ quote(presto) }} identify)" || exit 1
    # Writing the request stops main.py, so reset even when the write failed, then report the first failure.
    request_status=0
    {{ presto_tool }} "$identifier" mpremote exec "from boot_stage.boot_count import request_count_reset; request_count_reset()" || request_status=$?
    reset_status=0
    {{ presto_tool }} "$identifier" mpremote reset || reset_status=$?
    if [ "$request_status" -ne 0 ]; then
        exit "$request_status"
    fi
    exit "$reset_status"

# Prep for soak test by backing up, deploying the live code, zeroing the restart counter and starting the serial logger
soak presto="auto":
    #!/usr/bin/env bash
    set -euo pipefail
    # Every recipe here is for the Presto that is plugged in now, whichever one turns up while this one restarts.
    identifier="$({{ presto_tool }} {{ quote(presto) }} identify)"
    exec {{ just }} cycle "$identifier" zero-restarts "$identifier" logger "$identifier"

# Copy the Presto's serial console to a new logs/<start time>.log, timestamping each line, until Ctrl-C or --hours N. Read-only.
logger presto="auto" *arguments:
    uv run --frozen python host/serial_logger.py --port {{ quote(presto) }} {{ arguments }}

# Each release carries its own drivers, so a Presto needs nothing from this recipe to run Miasma.
# Install a micropython-lib or GitHub package into the Presto's /lib (writes to flash)
mip presto package:
    {{ presto_tool }} {{ quote(presto) }} mpremote mip install {{ package }}

# ─── Firmware stubs ──────────────────────────────────────────────────────────

# Regenerate stubs/device by introspecting the connected Presto's C modules (read-only on the device)
stubs-device presto="auto":
    #!/usr/bin/env bash
    set -euo pipefail
    raw_output="$(mktemp)"
    trap 'rm -f "$raw_output"' EXIT
    {{ presto_tool }} {{ quote(presto) }} mpremote run tools/describe_modules.py > "$raw_output"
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

# Re-download the third-party sensor drivers into stubs/drivers from the pinned refs
vendor-drivers:
    #!/usr/bin/env bash
    set -euo pipefail
    dfrobot_base="https://raw.githubusercontent.com/DFRobot/DFRobot_AS3935/{{ dfrobot_as3935_ref }}"
    samples_base="https://raw.githubusercontent.com/peterhinch/micropython-samples/{{ micropython_samples_ref }}"
    lis3mdl_base="https://raw.githubusercontent.com/jposada202020/MicroPython_LIS3MDL/{{ micropython_lis3mdl_ref }}"
    library_base="https://raw.githubusercontent.com/micropython/micropython-lib/{{ micropython_lib_ref }}"
    rm -rf stubs/drivers
    mkdir -p stubs/drivers/micropython_lis3mdl
    curl -fsSL "$dfrobot_base/MicroPython/DFRobot_AS3935_Lib.py" -o stubs/drivers/DFRobot_AS3935_Lib.py
    curl -fsSL "$samples_base/DS3231/ds3231_gen.py" -o stubs/drivers/ds3231_gen.py
    curl -fsSL "$library_base/micropython/drivers/imu/lsm6dsox/lsm6dsox.py" -o stubs/drivers/lsm6dsox.py
    for module in __init__ i2c_helpers lis3mdl; do
        curl -fsSL "$lis3mdl_base/micropython_lis3mdl/$module.py" -o "stubs/drivers/micropython_lis3mdl/$module.py"
    done
    # All four projects are MIT licensed, and the MIT terms require copies to carry the licence text.
    curl -fsSL "$dfrobot_base/LICENSE" -o stubs/drivers/LICENSE.dfrobot-as3935
    curl -fsSL "$samples_base/LICENSE" -o stubs/drivers/LICENSE.micropython-samples
    curl -fsSL "$lis3mdl_base/LICENSE" -o stubs/drivers/LICENSE.micropython-lis3mdl
    curl -fsSL "$library_base/LICENSE" -o stubs/drivers/LICENSE.micropython-lib
    echo "Vendored $(find stubs/drivers -name '*.py' | wc -l | tr -d ' ') driver files into stubs/drivers"
