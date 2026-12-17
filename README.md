# Miasma

Miasma is an ambient conditions monitor for Mog. It runs on a [Pimoroni Presto](https://github.com/pimoroni/presto), and it is written in MicroPython. It also has some features that stay undisclosed at first, to surprise and delight.

## Background

Mog's current barometer is a [Raspberry Pi Zero](https://www.raspberrypi.com/products/raspberry-pi-zero) with a [segment display](https://en.wikipedia.org/wiki/Segment_display) and a pressure sensor, probably a [BMP580](https://cdn-shop.adafruit.com/product-files/6411/BMP580.pdf) or similar, built into a cardboard box.

The Pi stays up all day and writes to its SD card constantly. It has worn out two cards so far, and a broken card takes the whole device down. A full Linux system also gives many more things the chance to go wrong.

The barometer shows too little, too. Its pressure reading is correct but imprecise, and its segment display can show only one number.

## Design

Miasma replaces the barometer with a [Pimoroni Presto](https://thepihut.com/products/pimoroni-presto?variant=54278362956161) and a set of sensors. The Presto is built around the [Raspberry Pi RP2350 microcontroller](https://pip-assets.raspberrypi.com/categories/1214-rp2350/documents/RP-008373-DS-4-rp2350-datasheet.pdf) and has a square 4-inch touchscreen of 480×480 pixels. The touchscreen is the only input. The design also calls for an 8 Ω mono speaker. The bill of materials does not list one yet, and "Microphone and speaker" explains why connecting it needs more hardware.

The software must keep working when any or all of the sensors, and the PCA9548 I2C multiplexer, are missing, so the code must treat every part as optional. The development Presto has had every I2C board attached since 2026-12-14, so the fakes in `tests/` are what exercise the missing cases.

### Bill of materials

| Part                                                                                                                                                                                                                    | Role                                                         |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| [Pimoroni Presto](https://thepihut.com/products/pimoroni-presto?variant=54278362956161)                                                                                                                                 | RP2350 board with the touchscreen, Wi-Fi, and a microSD slot |
| [Adafruit PCA9548 8-Channel STEMMA QT/Qwiic I2C Multiplexer - TCA9548A Compatible](https://thepihut.com/products/adafruit-pca9548-8-channel-stemma-qt-qwiic-i2c-multiplexer-tca9548a-compatible?variant=42201042354371) | I2C multiplexer                                              |
| [BME690 4-in-1 Air Quality Breakout (Gas, Temperature, Pressure, Humidity)](https://thepihut.com/products/bme690-4-in-1-air-quality-breakout-gas-temperature-pressure-humidity?variant=54382484128129)                  | gas, temperature, pressure, and humidity                     |
| [ICP-10125 Air Pressure Sensor Breakout - High Accuracy](https://thepihut.com/products/icp-10125-air-pressure-sensor-breakout-high-accuracy-pressure-altitude?variant=41359034056899)                                   | pressure                                                     |
| [Adafruit SCD-41 - True CO2 Temperature and Humidity Sensor - STEMMA QT / Qwiic](https://thepihut.com/products/adafruit-scd-41-ndir-co2-temperature-and-humidity-sensor-stemma-qt-qwiic?variant=40602800586947)         | CO2, temperature, and humidity                               |
| [Adafruit PMSA003I Air Quality Breakout - STEMMA QT / Qwiic](https://thepihut.com/products/adafruit-pmsa003i-air-quality-breakout-stemma-qt-qwiic?variant=42951823458499)                                               | particulate matter                                           |
| [Adafruit AS7343 14-Channel Light / Colour Sensor Breakout](https://thepihut.com/products/adafruit-as7343-14-channel-light-colour-sensor-breakout?variant=55437755875713)                                               | spectral light                                               |
| [Gravity: Lightning Distance Sensor](https://thepihut.com/products/gravity-lightning-distance-sensor?variant=42071740973251)                                                                                            | lightning distance and energy                                |
| [Adafruit I2S MEMS Microphone Breakout - SPH0645LM4H](https://thepihut.com/products/adafruit-i2s-mems-microphone-breakout-sph0645lm4h?variant=31955951377)                                                              | sound; not connected, see "Microphone and speaker"           |
| [Adafruit LSM6DSOX + LIS3MDL - Precision 9 DoF IMU (STEMMA QT / Qwiic)](https://thepihut.com/products/adafruit-lsm6dsox-lis3mdl-precision-9-dof-imu?variant=31618642182206)                                             | acceleration, rotation, and magnetic field                   |
| [Adafruit DS3231 Precision RTC - STEMMA QT](https://thepihut.com/products/adafruit-ds3231-precision-rtc-stemma-qt?variant=40339115114691)                                                                               | real-time clock                                              |
| [CR1220 3V Lithium Coin Cell Battery](https://thepihut.com/products/cr1220-12mm-diameter-3v-lithium-coin-cell-battery?variant=27740417809)                                                                              | backup battery for the DS3231                                |
| [Qwiic to Gravity Cable - JST-SH to JST-PH (200mm, 28 AWG)](https://thepihut.com/products/qwiic-to-gravity-cable-jst-sh-to-jst-ph-200mm-28-awg?variant=54814425383297)                                                  | connects the lightning sensor to the multiplexer             |
| [STEMMA QT/Qwiic JST-SH 4-Pin Cable (200mm)](https://thepihut.com/products/stemma-qt-qwiic-jst-sh-4-pin-cable-200mm-long?variant=31257708855358)                                                                        | I2C cables                                                   |

Every part comes from The Pi Hut.

### Block diagram

```mermaid
---
config:
  look: neo
  theme: neo-dark
  layout: hola
  fontFamily: '''Source Code Pro Variable'', monospace'
  themeVariables:
    fontFamily: '''Source Code Pro Variable'', monospace'
id: 9a4b48e3-cdee-42a2-872b-2005096e26eb
---
flowchart LR
    n2["Presto (RP2350)"] -- I2C --- n3["PCA9548"]
    n3 --- n5["BME690"] & n6["ICP-10125"] & n7["AS7343"] & n8["SCD-41"] & n9["PMSA003I"] & n10["DS3231"] & n22["LSM6DSOX + LIS3MDL"]
    n3 -- Qw/ST to Gravity --- n11["AS3935"]
    n10 --- n14["CR1220 3V battery"]
    n25["USB-C power"] -- USB-C --- n2
    n15["SPH0645LM4H (not connected)"]
    n2 -- SD --- n17["Onboard µSD"]
    n2 -- MQTT --- n18["Remote reporting and analysis"]
```

### Power

The Presto runs from a 5 V supply plugged into its own USB-C port. The build has no battery. In the [Presto schematic](https://cdn-shop.adafruit.com/product-files/6469/P6469+pico_presto_schematic.pdf), a Schottky diode takes USB power to the system rail, which feeds the backlight driver and the ambient LEDs. `miasma.app` builds `Presto(ambient_light=True)`, which turns the ambient LEDs on, so they count in the USB supply's total. An NCP115 regulator makes the 3.3 V rail from the system rail.

The 3.3 V rail has the tighter budget. It feeds the RP2350, the wireless module, the flash and PSRAM chips, the display logic, the microSD slot, and the Qw/ST port, so every I2C board shares it. Building a `Presto` activates the wireless module on every run, because its constructor builds an `EzWiFi`, which calls `network.WLAN(network.STA_IF).active(True)`, and Miasma then joins the Wi-Fi network in `secrets.py`, as "Network" describes, so the module transmits whenever Miasma runs. onsemi rates the [NCP115](https://www.onsemi.com/download/data-sheet/pdf/ncp115-d.pdf) for 300 mA.

Two sensors take a large share of that rail. The [PMSA003I](https://www.adafruit.com/product/4632) draws up to 100 mA at 5 V while active. Adafruit's board makes that 5 V from the 3.3 V rail with an [AP3602A](https://www.diodes.com/datasheet/download/AP3602A.pdf) charge pump, which doubles the voltage and so draws about twice its output current, so the sensor can take about 200 mA from the rail. The [SCD-41](https://sensirion.com/media/documents/48C4B7FB/64C134E7/Sensirion_SCD4x_Datasheet.pdf) averages 15 mA in its default periodic mode, and the low-power periodic mode that `Scd41.start_low_power_periodic()` starts brings the average down to 3.2 mA. Each measurement draws a typical 175 mA at 3.3 V and at most 205 mA, and Sensirion counts that as a sustained current.

Together, those two sensors can pass the regulator's 300 mA rating before the RP2350 and the wireless module draw anything. Up to its rating, the NCP115's output moves by 45 mV at most. Past it, onsemi specifies only the current limit, which is typically 600 mA and at least 300 mA. onsemi measures that limit at the point where the output has fallen to 90% of its voltage, about 2.97 V for the 3.3 V part. A typical NCP115 therefore holds the rail up through the overload. One near the minimum lets the rail fall to about 2.97 V, or lower, for as long as the overload lasts. Nobody knows where the Presto's regulator sits, so the TODO below asks for a measurement.

The PMSA003I would feel such a dip first. Diodes promises the AP3602A's 100 mA output only from an input of 3.0 V, and 50 mA from 2.7 V. Plantower's [datasheet](https://cdn-shop.adafruit.com/product-files/4505/4505_PMSA003I_series_data_manual_English_V2.6.pdf) asks for 4.5 V to 5.5 V at the module. So below 3.0 V at the board's connector, the charge pump no longer promises the module's full current at 5 V. The cables and connectors between the Presto and that board add their own drop, which nobody has measured either. A dip like that does not reset the RP2350, as "Boot count" explains, and "A stuck bus" under "Bus" lists it as one possible cause of the fault of 2026-12-15.

The only published figure for the Presto comes from [Elektronik-Kompendium](https://www.elektronik-kompendium.de/sites/raspberry-pi/3005051.htm), which measured a bare board at 225 mA on average and 255 mA at peak from USB. Their reading covers the whole board, so it does not show the 3.3 V rail's share.

TODO: measure the assembled build. A USB-C power meter between the supply and the Presto gives the total. A current meter in the 3.3 V wire of the Qw/ST cable gives the share that the I2C boards take from the regulator. Use the meter's amp range there. On its milliamp range, a typical multimeter drops a millivolt or more for each milliamp it measures, so at 350 mA the meter alone could pull the boards' supply down by a third of a volt.

The voltage answers the question in "A stuck bus". A multimeter shows an average, which can hide a short dip, so this needs an oscilloscope. Probe V+ at the PMSA003I board's connector, and trigger below 3.0 V while the SCD-41 measures, which it does every 5 s in the live readout. Where a probe can reach the charge pump's output, a reading under 4.5 V while the module runs puts the module's supply out of its specification.

Without an oscilloscope, soak tests can compare failure rates. Count the PMSA003I's `no answer` and `torn` and the guard's `freed` in the heartbeats for each hour, and compare a soak that changes one thing with one that changes nothing. One test powers the PMSA003I board from its own 3.3 V supply through its VIN header pin. Its Qw/ST cable then needs its power wire cut, and the supply's ground joined to the Presto's. That supply must stay on whenever the Presto is on, or the board's pull-ups, with no supply behind them, drag the bus down whenever its channel is open. Another changes the SCD-41's row to `start_low_power_periodic()`, which measures every 30 s, not every 5 s. Fewer failures with the separate supply point at the rail. The SCD-41 test is weaker evidence, because it changes the traffic on the bus as well as the load.

The Presto's 2-pin JST-PH battery connector stays empty. The schematic joins it to the system rail through a P-channel MOSFET whose gate USB power controls. Raspberry Pi recommends that circuit for a second supply in section 4.5 of the [Pico datasheet](https://datasheets.raspberrypi.com/pico/pico-datasheet.pdf). The MOSFET switches off while USB power is present, and the Schottky diode stops the battery connector from feeding the USB port, so the circuit is built for a supply on both connectors. A second supply helps only if it is independent of the first, such as a backup that takes over when USB power fails. Nobody has tried one on this build.

#### PMSA003I sleep mode

Nothing in this subsection is fitted. Decide on it once the measurement in the TODO above is done.

The PMSA003I sleeps only while its SET pin is low. Plantower's [datasheet](https://cdn-shop.adafruit.com/product-files/4505/4505_PMSA003I_series_data_manual_English_V2.6.pdf) gives the module a standby current of 200 µA or less, against up to 100 mA while it runs, and asks for 30 seconds after waking before the readings are stable. The sleep command from Plantower's UART sensors has no effect over I2C. In a thread on [Adafruit's forum](https://forums.adafruit.com/viewtopic.php?t=181836), the fan kept spinning after the command and stopped once SET went low. Sleeping between readings may also lengthen the module's life, which Adafruit lists as a mean time to failure of at least three years.

Adafruit's [breakout schematic](https://github.com/adafruit/Adafruit-PMSA003I-PCB) joins the SET header pin to the module through a 1N4148 diode. A 100 kΩ resistor holds the module's side at 3.3 V, so the header pin can only pull SET low, and the sensor runs while that pin floats. The same line feeds the shutdown input of the charge pump. The diode's drop may leave that input above the chip's 0.3 V low threshold, so the charge pump may stay on, idling, while the module sleeps.

Every Presto pin but GPIO 0 already has a job, and GPIO 0 reaches only a bare test pad, so this section drives SET from an I2C GPIO expander. "I2C addresses" explains why no Qw/ST connector is free for it. STEMMA QT carries only the I2C bus and power. Solder a header pin onto the expander's GPIO pad and another onto the PMSA003I's SET pad, then join the two with a jumper wire. Choose an expander that leaves the pin high or floating at power-up, so the sensor still runs if the app never starts.

| Board                                                                                                                            | Address | Pins at power-up                                                                                                                                                                                                          | MicroPython driver                                                                                                                            |
| -------------------------------------------------------------------------------------------------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| [Adafruit PCF8574](https://thepihut.com/products/adafruit-pcf8574-i2c-gpio-expander-breakout-stemma-qt-qwiic)                    | `0x20`  | weakly high                                                                                                                                                                                                               | a one-byte write, or mcauser's MIT-licensed [micropython-pcf8574](https://github.com/mcauser/micropython-pcf8574)                             |
| [Adafruit MCP23017](https://thepihut.com/products/adafruit-mcp23017-i2c-gpio-expander-breakout-stemma-qt-qwiic)                  | `0x20`  | high-impedance inputs, per [Microchip's datasheet](https://ww1.microchip.com/downloads/aemDocuments/documents/APID/ProductDocuments/DataSheets/MCP23017-MCP23S17-16-Bit-IO-Expander-with-Serial-Interface-DS20001952.pdf) | two register writes, or mcauser's MIT-licensed [micropython-mcp23017](https://github.com/mcauser/micropython-mcp23017)                        |
| [Adafruit ATtiny816 Breakout with seesaw](https://thepihut.com/products/adafruit-attiny816-breakout-with-seesaw-stemma-qt-qwiic) | `0x49`  | not checked                                                                                                                                                                                                               | mchobby's [micropython-seesaw](https://github.com/mchobby/micropython-seesaw), whose README lists only its keypad and NeoPixel code as ported |

We recommend the PCF8574. Its pins can only sink current or pull up weakly, which matches a SET pin that only goes low, and every pin starts high, so the sensor runs until the app says otherwise. A single byte sets all eight pins, so `i2c.writeto(0x20, bytes([0xFE]))` pulls P0 low. A small helper in `src/miasma/` could cover that, as `miasma.multiplexer` does for the PCA9548.

A MicroPython soft reset does not cut the expander's power, so the expander keeps its outputs, the way the PCA9548 keeps its channel mask. When the app starts, set the pin.

The seesaw breakout also has nine 10-bit ADC inputs, so one board could read the DFRobot sound meter from "Microphone and speaker" and drive SET. Its MicroPython support is the weak point. Adafruit's AW9523 expander suits this job less well. According to [Adafruit's product page](https://www.adafruit.com/product/4886), at its default address it starts with every pin an output driven low, which would hold the sensor asleep until the app reconfigured it.

Given Plantower's standby figure, sleeping the PMSA003I between readings lowers its average draw, but the two sensors' peaks can still meet. The SCD-41 measures on its own timer, every 5 seconds by default or every 30 in low-power mode, and the PMSA003I needs 30 seconds awake before each reading. The SCD-41's single-shot mode, in section 3.10 of Sensirion's datasheet, lets the app choose when each measurement runs, so the app could keep the two sensors apart. Pimoroni's `breakout_scd41` offers only `start()` and `start_low_power()`, so `Scd41.start_single_shot()` sends the raw I2C command itself.

### I2C addresses

The Presto's Qw/ST port connects straight to the PCA9548, whose eight channels take the other eight I2C boards, one each. Adafruit's PCA9548 board has one upstream Qw/ST connector, which the Presto's cable takes, so no Qw/ST connector is free. Where a new board goes is syn's choice. A board ahead of the multiplexer answers whichever channel is selected, so its address must differ from every board behind it. This table shows that every part on the bill of materials has its own default address, so nothing clashes, and any two boards could also share a channel.

| Address                   | Part                                                                 |
| ------------------------- | -------------------------------------------------------------------- |
| `0x01`, `0x02`, or `0x03` | AS3935 lightning sensor; DFRobot's example uses `0x03`               |
| `0x12`                    | PMSA003I                                                             |
| `0x1C`                    | LIS3MDL on the 9-DoF board; `0x1E` with its address pin pulled high  |
| `0x39`                    | AS7343                                                               |
| `0x62`                    | SCD-41                                                               |
| `0x63`                    | ICP-10125                                                            |
| `0x68`                    | DS3231                                                               |
| `0x6A`                    | LSM6DSOX on the 9-DoF board; `0x6B` with its address pin pulled high |
| `0x70`                    | PCA9548                                                              |
| `0x76`                    | BME690; `0x77` is the alternative                                    |

`I2C.scan()` checks only addresses `0x08` to `0x77`, so it never finds the lightning sensor. To tell whether the AS3935 is present, write to it or read one of its registers, as the `As3935` wrapper does.

### Microphone and speaker

Neither the SPH0645LM4H microphone nor the 8 Ω speaker is connected because the Presto has no free pins for them. The [Presto schematic](https://cdn-shop.adafruit.com/product-files/6469/P6469+pico_presto_schematic.pdf) assigns every RP2350 pin to the display, the wireless module, the touch panel, the ambient LEDs, the microSD slot, the piezo, or the Qw/ST port. GPIO 0 is the one exception, and [forum users](https://forums.pimoroni.com/t/pimoroni-presto-feedback/26951) found that it reaches only a bare test pad. Pimoroni [confirmed](https://forums.pimoroni.com/t/pimeroni-presto-debug/26824) that the other test pads carry the SWD debug pins, the wireless module's GPIO pins, and the end of the LED chain. None of them gives the three dedicated pins that an I2S microphone needs. The piezo on GPIO 43 still plays tones, as [Pimoroni's buzzer example](https://github.com/pimoroni/presto/blob/main/examples/buzzer.py) shows.

No Qw/ST connector is free for a new I2C board, as "I2C addresses" explains, and its address must differ from every other board's. Any of three routes can measure sound over I2C, and the choice is still open.

1. An analogue sound level meter, read by an I2C analogue-to-digital converter (ADC). DFRobot's [Gravity: Analog Sound Level Meter](https://thepihut.com/products/gravity-analog-sound-level-meter) (SEN0232) measures 30 to 130 dBA to within 1.5 dB, and its output voltage multiplied by 50 gives dBA without calibration. It draws 22 mA at 3.3 V, and its three-wire analogue lead needs jumper wires to an ADC's header pins. Adafruit's [ADS1115 ADC](https://www.adafruit.com/product/1085) has STEMMA QT connectors and an address from `0x48` to `0x4B`, and [robert-hh/ads1x15](https://github.com/robert-hh/ads1x15) is an MIT-licensed MicroPython driver for it. Pimoroni's [IO Expander](https://shop.pimoroni.com/products/io-expander) at `0x18` also has an ADC, and the firmware already includes its driver, `breakout_ioexpander`. It has a 5-pin header in place of a Qw/ST connector, so it needs an adapter cable. Its spare pins could also drive the PMSA003I's SET pin, which puts the sensor to sleep, and "PMSA003I sleep mode" covers a STEMMA QT board that could do both jobs.
2. A self-contained I2C sound level meter. PCB Artists' [I2C Decibel Sound Level Meter Module](https://pcbartists.com/product/i2c-decibel-sound-level-meter-module/) has its own MEMS microphone and reports A-weighted decibels at `0x48`, to within 2 dB for the Regular version. It has [MicroPython example code](https://pcbartists.com/product-documentation/pi-pico-sound-level-sensor/) and runs from 3.3 V. Its connector is a 0.1-inch header or a JST-XH socket, so it needs an adapter cable too.
3. A small co-processor. A microcontroller board with a STEMMA QT port, such as Adafruit's [QT Py RP2040](https://www.adafruit.com/product/4900), reads the SPH0645LM4H over I2S, works out the sound level, and answers on I2C as a target device. MicroPython 1.29 supports `machine.I2CTarget` on its rp2 port, which covers the RP2040. The same board could drive the speaker through an I2S amplifier. In exchange, it adds a second firmware to maintain, and someone has to calibrate the sound level by hand. Because it answers on I2C, it is also a board that can hold the bus, and if it sits ahead of the multiplexer, no PCA9548 reset can cut it off, as "A co-processor that resets the bus" explains.

The first two routes report a sound level and no audio. Only the third keeps the microphone that the bill of materials lists.

The microSD slot holds the only Presto pins that could be freed, GPIO 34 to 39, and a microSD breakout adapter could reach them. That route gives up the card, which Miasma now uses for its history. MicroPython 1.29's I2S driver also never sets the PIO pin window that the RP2350B needs for GPIO 32 and above, so the route may need a firmware change. That point comes from reading the source, and nobody has tested it.

## Quick start

You need [uv](https://docs.astral.sh/uv/), [just](https://just.systems/), the MicroPython 1.29 Unix port for the logic tests (`brew install micropython`), zstd and age for `just backup` (`brew install zstd age`), and a Presto connected over USB-C.

```fish
just setup          # install host tools into .venv, and MicroPython stubs into ./typings
just check          # lint, format check, type check, MicroPython compile check, logic and host tests
just run            # run src/main.py on the Presto without writing to its flash
```

Run `just` with no arguments to list every recipe. The recipes run under bash, so they behave the same from fish, zsh, or bash.

## Package managers

The project has two Python environments, so it uses two package managers. Host tooling and the scripts in `host/` run on your computer under CPython, and `uv` manages them. `pyproject.toml` declares the tools and `uv.lock` pins them. Device libraries run on the Presto under MicroPython, and MicroPython's own installer, `mip`, puts them on the device with `just mip <package>`.

Two MicroPython-specific project managers exist, and neither beats `uv` here. [micropy-cli](https://github.com/BradenM/micropy-cli) has had no release since August 2023. [mpstubs](https://micropython-stubs.readthedocs.io/en/main/12_mpstubs.html), from the maintainer of the MicroPython stubs, first reached PyPI in December 2026. On 2026-12-10, when this section was written, that fell inside the 7-day `exclude-newer` cooldown in the global `uv` config, so `uvx mpstubs` refused to resolve it. The Pyright configuration in `pyproject.toml` follows the mpstubs template, so the project loses nothing.

| Tool                                                                                             | Version | Purpose                                                                                        |
| ------------------------------------------------------------------------------------------------ | ------- | ---------------------------------------------------------------------------------------------- |
| [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html)                       | 1.29    | Opens the Presto's interactive prompt (the REPL), copies files, mounts folders, and runs `mip` |
| [mpy-cross](https://pypi.org/project/mpy-cross/)                                                 | 1.29    | Compiles sources with MicroPython's own compiler, to catch syntax it rejects                   |
| [basedpyright](https://docs.basedpyright.com/)                                                   | 1.40    | Type checker and language server                                                               |
| [ruff](https://docs.astral.sh/ruff/)                                                             | 0.17    | Linter and formatter                                                                           |
| [colour-science](https://www.colour-science.org/)                                                | 0.4     | CIE observers, illuminants and colour temperature for the light tools in `frontend/tools/`     |
| [numpy](https://numpy.org/)                                                                      | 2.5     | Arrays and least squares for the same light tools                                              |
| [micropython-rp2-rpi_pico2_w-stubs](https://pypi.org/project/micropython-rp2-rpi_pico2_w-stubs/) | 1.29    | Type stubs for MicroPython 1.29 on an RP2350 with a CYW43 radio                                |

`mpremote` and `mpy-cross` stay on the firmware's minor version, MicroPython 1.29. The Pico 2 W board stubs are the closest published match for the Presto, which uses the same RP2350 microcontroller and the same CYW43 wireless chip. colour-science and numpy serve only the host tools that fit and check the AS7343's colour matrices; nothing on the Presto uses them.

## The Presto

The development Presto runs Pimoroni's [Presto firmware v2.0.0](https://github.com/pimoroni/presto/releases/tag/v2.0.0), which is MicroPython 1.29.0 plus Pimoroni's additions. The release builds MicroPython from the `feature/presto-wireless-august-2026` branch of [pimoroni/micropython](https://github.com/pimoroni/micropython), and Pimoroni's drivers from [pimoroni-pico `v1.29.0`](https://github.com/pimoroni/pimoroni-pico/tree/v1.29.0). That tag merged the `patch/micropython-1.29.0` branch that the build checked out, and the branch's last commit, `0d1c4663`, differs from the tag only in `micropython/modules/picographics/README.md`.

On the device, `version.PIMORONI_PICO_SHA` reports `b96a8cbe`, which is the Presto repository's v2.0.0 commit. pimoroni-pico's `genversion.sh` fills that constant from `$GITHUB_SHA`, and the build runs in the Presto repository, so the name misleads. Use the pimoroni-pico tag above when you need the C++ source. Frozen modules are Python modules compiled into the firmware image, so they import without any file on the device.

| Kind                            | Modules                                                                                                                                                                    |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Pimoroni C modules              | `picographics`, `picovector`, `pngdec`, `jpegdec`, `qrcode`, `plasma`, `pimoroni_i2c`, `pimoroni_bus`, `adcfft`, `cppmem`, `_presto`, `ulab`, and drivers for 25 breakouts |
| Frozen Pimoroni Python modules  | `presto`, `touch`, `ezwifi`, `qwstpad`, `psram`, `lsm6ds3`                                                                                                                 |
| Frozen micropython-lib packages | `umqtt.simple`, `urllib.urequest`, `sdcard`, `datetime`, `aioble`, `requests`, `ntptime`                                                                                   |

The firmware has no LVGL. The UI draws with PicoGraphics and pngdec, and PicoVector is there if a screen needs it.

### Drivers for the bill of materials

Five parts from the bill of materials already have drivers in the firmware, so they need nothing installed on the device. Pimoroni's sensor drivers talk to the sensor chip, so they work with other makers' boards too. `breakout_scd41` read Adafruit's SCD-41 board on the development Presto on 2026-12-14. Miasma reads the ICP-10125 and the AS7343 through the chips' own commands and registers instead of `breakout_icp10125` and `breakout_as7343`.

| Part                 | Measures                             | Firmware module     | Documentation                                                                                                                                                                                         | Stub quality    |
| -------------------- | ------------------------------------ | ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------- |
| Adafruit SCD-41      | CO2, temperature, humidity           | `breakout_scd41`    | [Pimoroni module README](https://github.com/pimoroni/pimoroni-pico/tree/main/micropython/modules/breakout_scd41)                                                                                      | names only      |
| Pimoroni ICP-10125   | pressure                             | `breakout_icp10125` | [Pimoroni module README](https://github.com/pimoroni/pimoroni-pico/tree/main/micropython/modules/breakout_icp10125)                                                                                   | full signatures |
| Pimoroni BME690      | gas, temperature, pressure, humidity | `breakout_bme69x`   | [Pimoroni example README](https://github.com/pimoroni/pimoroni-pico/tree/main/micropython/examples/breakout_bme690)                                                                                   | names only      |
| Adafruit AS7343      | spectral light                       | `breakout_as7343`   | [Pimoroni examples](https://github.com/pimoroni/pimoroni-pico/tree/main/micropython/examples/breakout_as7343), which have no README                                                                   | names only      |
| Adafruit SPH0645LM4H | sound                                | `machine.I2S`       | [MicroPython's `machine.I2S` reference](https://docs.micropython.org/en/latest/library/machine.I2S.html) and [Mike Teachman's I2S examples](https://github.com/miketeachman/micropython-i2s-examples) | full signatures |

Miasma does not use the firmware's `breakout_icp10125` because it builds the pressure from the wrong bytes, reads the calibration words as unsigned, and ignores bus errors. "ICP-10125" under "Sensor modules" explains each defect and what it costs.

Miasma does not use the firmware's `breakout_as7343`, because it can hang the app, returns stale data, sets the wrong integration time, and drops the saturation flag. "AS7343" under "Sensor modules" explains each defect.

The SPH0645LM4H uses non-standard I2S timing. The SPH0645LM4H workaround in Mike Teachman's README fixes it by right-shifting every sample with `I2S.shift()`, which the Presto's firmware provides. The microphone is not connected yet, and "Microphone and speaker" explains why.

The other five parts have no firmware driver. The lightning sensor, the DS3231, and the 9-DoF board's two chips each need a third-party driver on the device, four in all. `just mip` installs each one into `/lib`, which writes to flash, so run `just backup` first. The PCA9548 needs no driver because `miasma.multiplexer` writes its channel mask, and Miasma carries a port of Adafruit's PMSA003I driver. The 9-DoF board carries two chips, so it takes two rows.

| Part                                                 | Measures                       | Driver                                                                                                                                                           | Install                                                                                                                             | Licence |
| ---------------------------------------------------- | ------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- | ------- |
| DFRobot Gravity Lightning Distance Sensor, SEN0290   | lightning distance and energy  | DFRobot's [MicroPython driver](https://github.com/DFRobot/DFRobot_AS3935/tree/master/MicroPython)                                                                | `just mip github:DFRobot/DFRobot_AS3935/MicroPython/DFRobot_AS3935_Lib.py@1d974051b06a0d3930311fc47a98b1fabfb1f35c`                 | MIT     |
| Adafruit DS3231                                      | time, kept by a backup battery | Peter Hinch's [`ds3231_gen.py`](https://github.com/peterhinch/micropython-samples/tree/master/DS3231)                                                            | `just mip github:peterhinch/micropython-samples/DS3231/ds3231_gen.py@6c4b362c0c0eb2ab8424dbe63587283154293ad0`                      | MIT     |
| Adafruit PCA9548                                     | I2C multiplexer                | SparkFun's [`qwiic_tca9548a`](https://github.com/sparkfun/qwiic_tca9548a_py)                                                                                     | not needed, because `miasma.multiplexer` covers it                                                                                  | MIT     |
| Adafruit PMSA003I                                    | particulate matter             | Adafruit's [CircuitPython driver](https://github.com/adafruit/Adafruit_CircuitPython_PM25/blob/main/adafruit_pm25/i2c.py), ported into `miasma.sensors.pmsa003i` | not needed, because the port is in `src/`                                                                                           | MIT     |
| Adafruit LSM6DSOX + LIS3MDL 9-DoF IMU, LSM6DSOX chip | acceleration and rotation      | micropython-lib's [`lsm6dsox`](https://github.com/micropython/micropython-lib/tree/master/micropython/drivers/imu/lsm6dsox)                                      | `just mip github:micropython/micropython-lib/micropython/drivers/imu/lsm6dsox/lsm6dsox.py@ee4bb8ff139e24c42b739935fbd8ec7c4d061e02` | MIT     |
| Adafruit LSM6DSOX + LIS3MDL 9-DoF IMU, LIS3MDL chip  | magnetic field                 | jposada202020's [MicroPython_LIS3MDL](https://github.com/jposada202020/MicroPython_LIS3MDL), which is archived                                                   | `just mip github:jposada202020/MicroPython_LIS3MDL@c4fdb898458c09079972dfd288a51552d6ce23f1`                                        | MIT     |

The lightning sensor is built around the AS3935 chip, which the block diagram names. DFRobot makes the sensor, and its repository keeps the MicroPython driver beside the Arduino library.

Peter Hinch's repository has three DS3231 drivers. `ds3231_gen.py` is the general-purpose one, and it supports alarms.

`just vendor-drivers` copies the AS3935, DS3231, LSM6DSOX, and LIS3MDL drivers into `stubs/drivers/` for the type checker and the logic tests. The `justfile` pins the commit of each. Each install command in the table takes that commit, so the device runs the code that the logic tests ran. Without the `@` and the commit, `just mip` takes the newest copy instead. The development Presto has run the commits that the `justfile` pins since 2026-12-14. When a driver changes upstream, move its pin in the `justfile`, in its install command in the table, and in the `drivers/` row of `stubs/README.md`. Then, before you install it, run `just vendor-drivers` and `just check`.

The LSM6DSOX driver has no pin of its own. It comes from `micropython_lib_ref`, which `just vendor-frozen` also uses and which must match the firmware, as "Update the firmware" explains. To move the LSM6DSOX driver alone, give it its own ref in the `justfile` first.

Adafruit sells the PCA9548 as TCA9548A compatible, so the TCA9548A driver applies. The SparkFun package also installs SparkFun's `Qwiic_I2C_Py` layer. Selecting a channel is a single-byte write to the multiplexer, `i2c.writeto(0x70, bytes([1 << channel]))`, so `miasma.multiplexer` does it without that dependency. Pimoroni's firmware drivers have no multiplexer support, so select the right channel before you talk to a sensor behind it. Open one channel at a time. The PCA9548 keeps its channel mask across a MicroPython soft reset (Ctrl-D or `machine.soft_reset()`), so set the mask when the application starts.

Adafruit's PMSA003I driver reads a 32-byte frame from I2C address `0x12` and checks the checksum in its last two bytes. It depends on CircuitPython's `adafruit_bus_device` and `digitalio`, so the port reads the frame with `machine.I2C.readfrom_into` instead. "PMSA003I" under "Sensor modules" lists what else the port changes.

The 9-DoF board puts both chips on one bus, the LSM6DSOX at `0x6A` and the LIS3MDL at `0x1C`. The firmware's frozen `lsm6ds3` module is for the older LSM6DS3. It never reads the chip's identity register, so it raises no error when an LSM6DSOX answers instead. micropython-lib's `lsm6dsox` checks for the LSM6DSOX's identity value, `0x6C`, so use it for this board.

jposada202020 has archived the LIS3MDL repository, and its README marks the driver deprecated, so the driver gets no fixes. mip still installs it from GitHub. Its three files are small enough to copy into `src/micropython_lis3mdl/` if the repository disappears, and `stubs/drivers/micropython_lis3mdl/` already holds them at the pinned commit. Keep the package's name, because `lis3mdl.py` imports `micropython_lis3mdl.i2c_helpers` and `miasma.sensors.lis3mdl` imports `micropython_lis3mdl.lis3mdl`. `just check` lints and type-checks everything in `src/`, and ruff reports errors in these files as they stand, so fix them or exclude the folder in `pyproject.toml`.

## Sensor modules

The `miasma.sensors` package wraps each sensor that has a driver, one module per chip, so the 9-DoF board has two. Every wrapper reaches its board through a `Route` and selects the board's multiplexer channel before each access. It converts the driver's raw output into physical units, and it turns every bus or driver failure into a `SensorError`, so the application keeps running when a sensor is missing.

Each module's `SENSOR_NAME` names its sensor, as in `"SCD-41"`. The sensor check and the live readout take each row's name from it, and the wrapper's errors and the `BusGuard`'s reports name the sensor by it.

The SPH0645LM4H microphone is not connected.

On 2026-12-14 every wrapper in this section but the PMSA003I's read its sensor on the development Presto, through the channel map in `miasma.multiplexer`, and every reading was physically plausible. The PMSA003I's wrapper came on 2026-12-15, and it read its sensor that day. The logic tests in `tests/` run each wrapper against a fake bus, which covers the failure paths that real sensors rarely show.

Each wrapper imports its driver when you build the sensor class, never at module level. A missing third-party driver then raises `DriverMissingError` instead of stopping the import. The ICP-10125, AS7343, and PMSA003I wrappers use no driver, because they talk to their chips directly.

A wait that must last a minimum time, such as a conversion time, belongs in `time.sleep_us()`. MicroPython's documentation says that `time.sleep_ms(n)` waits at least n ms, but on the Presto it can return just over n − 1 ms after the call. The rp2 port's `mp_hal_delay_ms()` counts whole millisecond ticks from the tick in progress when it starts, and an interrupt can wake it before its deadline. `sleep_us()` busy-waits to a microsecond deadline, so it never returns early. On 2026-12-14 the development Presto's `sleep_ms(2)` was short in 2 calls of 400, the shortest 1.014 ms. Each call in a loop starts in the tick where the last one ended, so a loop of `sleep_ms()` calls loses under 1 ms in total. The early return matters only for a wait with less than 1 ms to spare, as the ICP-10125's `LOW_POWER` wait had. `fake_clock.with_sleep_ms_returning_early()` runs a test with the same behaviour, starting 1 µs before a tick.

Every wrapper waits with `sleep_us()` where a wait must last a minimum time. Poll loops, which have deadlines, the AS7343's first wait, which a poll follows, and the PMSA003I's 30 ms gap between attempts keep `sleep_ms()`.

```python
from miasma.bus import open_guarded_qwst_bus
from miasma.multiplexer import SCD41_CHANNEL, Multiplexer, Route
from miasma.sensors.common import SensorError

i2c, guard = open_guarded_qwst_bus()
multiplexer = Multiplexer(i2c, guard=guard)
scd41_route = Route(i2c, multiplexer, SCD41_CHANNEL)
```

The guard watches the bus's two wires, as "A stuck bus" below explains. `open_qwst_bus()`, `Multiplexer(i2c)`, and `Route(i2c)` still work without one, and `just set-clock` uses them that way.

### Bus

`miasma.bus` opens the Presto's Qw/ST bus, and guards it against a board that holds one of its two wires low.

| Name                                                                                         | Kind       | Meaning                                                                                                                                                                                                                                                                                                       |
| -------------------------------------------------------------------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `QWST_I2C_ID`                                                                                | constant   | `0`, the RP2350's I2C0                                                                                                                                                                                                                                                                                        |
| `QWST_SDA_PIN`                                                                               | constant   | `40`                                                                                                                                                                                                                                                                                                          |
| `QWST_SCL_PIN`                                                                               | constant   | `41`                                                                                                                                                                                                                                                                                                          |
| `BUS_FREQUENCY_HZ`                                                                           | constant   | `50_000`, half the top of standard mode, the only mode the PMSA003I is specified for. syn chose it on 2026-12-15 to give that sensor twice as long for each clock edge. The soak test of 2026-12-16 showed no gain, as "PMSA003I" below explains. The AS3935 allows 400 kHz only when it is alone on the bus. |
| `BUS_CLEAR_PULSES`                                                                           | constant   | `9`, the most clock pulses that one bus clear sends                                                                                                                                                                                                                                                           |
| `BUS_CLEAR_STEP_US`                                                                          | constant   | `5`, the wait between two edges of a bus clear, in microseconds                                                                                                                                                                                                                                               |
| `CLOCK_STRETCH_TIMEOUT_US`                                                                   | constant   | `50_000`, how long a bus clear waits for a board to let go of SCL. `machine.I2C` waits as long before it raises `ETIMEDOUT`.                                                                                                                                                                                  |
| `open_qwst_bus()`                                                                            | function   | Returns a hardware `machine.I2C` on those pins. Every call returns the same object and starts the I2C controller again.                                                                                                                                                                                       |
| `open_guarded_qwst_bus(report=log)`                                                          | function   | Opens the bus, builds a `BusGuard`, clears the bus once, and returns the bus and the guard. The application starts this way.                                                                                                                                                                                  |
| `BusGuard(sda_pin=QWST_SDA_PIN, scl_pin=QWST_SCL_PIN, reopen_bus=open_qwst_bus, report=log)` | class      | Reads the two wires through their pins and clears the bus when a board holds one. `report` takes each message for the serial console.                                                                                                                                                                         |
| `BusGuard.lines()`                                                                           | method     | Returns the levels of SDA and SCL, `1` for high and `0` for low.                                                                                                                                                                                                                                              |
| `BusGuard.idle()`                                                                            | method     | Returns True when both wires read high.                                                                                                                                                                                                                                                                       |
| `BusGuard.ensure_idle()`                                                                     | method     | Returns when both wires are high. When one is low, it calls `recover()`. Every route with a guard calls it once in each `select()`, so before every operation, not before each transfer within one.                                                                                                           |
| `BusGuard.recover(reason)`                                                                   | method     | Clears the bus, and raises `BusStuckError` if a wire is still low.                                                                                                                                                                                                                                            |
| `BusGuard.clear(reason)`                                                                     | method     | Runs one bus clear and returns True if both wires are high afterwards. It reports the clear on the serial console, unless the bus stays stuck with the same levels as the last report. `reason` says when it ran, as in `"at start-up"`.                                                                      |
| `BusGuard.note_operation(sensor_name, action, route, error=None)`                            | method     | Records the operation that just ran, so that the next report can name it. Clears the bus at once if the operation timed out, or failed and left a wire low. It does not record an operation that the guard refused with `BusStuckError`, because that operation never reached the bus.                        |
| `BusGuard.announce_untimed(sensor_name, action, route)`                                      | method     | Reports an operation that is about to start in a driver with no timeout, as in `bus: no-timeout call: BME690 reading on multiplexer channel 1`, then calls `drain()` so that the line leaves the Presto first.                                                                                                |
| `BusGuard.status_text()`                                                                     | method     | Returns the levels and the counts for the heartbeat, as in `bus SDA high, SCL high, freed 0, stuck 0`.                                                                                                                                                                                                        |
| `BusGuard.freed_count`, `BusGuard.stuck_count`                                               | attributes | How many clears freed a stuck bus, and how many left it stuck                                                                                                                                                                                                                                                 |
| `line_levels_text(sda_level, scl_level)`                                                     | function   | Describes the two levels, as in `SDA low, SCL high`                                                                                                                                                                                                                                                           |
| `BusError(error_number, message)`                                                            | exception  | An `OSError` that keeps its number in `errno` and reads as its message. MicroPython prints a plain `OSError(110, "text")` as `(110, 'text')`.                                                                                                                                                                 |
| `BusStuckError`                                                                              | exception  | A board holds a wire low, and a bus clear did not free it. It subclasses `BusError`, its `errno` is `ETIMEDOUT`, and its message names the levels.                                                                                                                                                            |
| `I2CBus`                                                                                     | protocol   | The `machine.I2C` methods that the wrappers call. It exists only for the type checker.                                                                                                                                                                                                                        |

Pimoroni's breakout drivers accept a hardware `machine.I2C` and reject a `SoftI2C`. Each one builds its own I2C object on the same pins, which re-initialises I2C0 at the bus frequency and turns on the RP2350's internal pull-ups on GPIO 40 and 41. pimoroni-pico v1.29.0 gives that object no finaliser, so a driver that fails to build leaves the shared bus working.

#### A stuck bus

An I2C bus has two wires, SDA for data and SCL for the clock. Both rest high, and any board can pull one low. A board that stops part-way through a transfer can keep holding a wire, and then no transfer to any board can start.

A bus stuck that way in the overnight soak test of 2026-12-15, and `logs/20261215T013205.log` recorded it:

| Time     | What the log shows                                                                                                                              |
| -------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| 02:34:58 | The PMSA003I's check fails once with `EIO`, which means the board did not answer. It answers again 10 s later.                                  |
| 03:30:59 | The PMSA003I's check fails with `EIO` again. Over the next 3 s, every other sensor fails with `ETIMEDOUT` at its next read, the BME690 last.    |
| 03:31:09 | Every retry times out, and every row reads `not found`. The log then says nothing for eight hours, because a row announced a failure only once. |
| 11:33:43 | syn presses the reset button. The new boot finds no PCA9548. The ICP-10125 times out, and the sensor check then stops at the BME690.            |
| 11:34:12 | syn unplugs the Presto 14 s later. After power returns, every module but the PMSA003I passes its check.                                         |

The log has no `PORT LOST` between 01:32 and 11:33, so the RP2350 never reset by itself that night.

`ETIMEDOUT` is what `machine.I2C` raises when it has waited 50 ms for a wire that stays low, so a board held SDA or SCL from 03:30:59 on. The PMSA003I is the suspect, because its failure came first both times and its channel was the open one. Another project that uses this sensor [reports](https://github.com/roepkefeller/air-quality-sensor) that it sometimes holds the data wire low. The log cannot show which wire was held or which board held it, and it cannot show why. A dip in the 3.3 V rail is one possible cause, because the PMSA003I's charge pump is the first part to fall short, as "Power" above explains. A fault in the sensor's own firmware is another. The RP2350 kept running all night, which fits either, because a dip can starve the PMSA003I and leave the RP2350 running, as "Boot count" explains.

Later that day the development Presto read the PMSA003I 600 times, 30 ms apart, at 100 kHz, with the guard below in place. That is over 300 times as often as Miasma's check read it that night. Four reads failed with `EIO`, and after each one the sensor held SDA low until the guard's first clock pulse freed it. So the sensor alone can produce the first step of that night's log, an `EIO` that leaves a wire held. Nobody has proved that it caused that night's fault, because that run had no guard to send the pulse and nothing recorded which wire was held. "PMSA003I" under "Sensor modules" has the rest of the measurements.

The overnight soak test of 2026-12-16 ran for 11 hours at 50 kHz with the guard, and `logs/20261216T033800.log` recorded it. The bus never stuck. The guard found SDA held 23 times and SCL never, and each hold came straight after the PMSA003I's traffic:

| Hold                                                                  | Count | Clock pulses that freed it |
| --------------------------------------------------------------------- | ----- | -------------------------- |
| After a read of the PMSA003I failed with `EIO`, 19 of that night's 35 | 19    | 1, and 3 once              |
| During the read-back of the mask that opened the PMSA003I's channel   | 4     | 2 each time                |

Over 350,000 reads of the other eight sensors in the same 11 hours, none failed. The evening soak test of 2026-12-15, 1.6 hours at 50 kHz, freed 5 more holds of the same two kinds. In every run so far the PMSA003I is the only board that has held a wire, and it has always held SDA.

These holds fit the night of 2026-12-15, with one condition. There the PMSA003I's `EIO` came first, and then every other sensor's next transfer timed out. That order matches what the pico-sdk does with a held SDA. In `hardware_i2c/i2c.c`, at commit `98a542c`, which both MicroPython v1.29.0 and Pimoroni's `feature/presto-wireless-august-2026` branch build with, a blocking read returns `EIO` as soon as its transfer aborts. A blocking write waits for a STOP after an abort, and no STOP can happen while SDA is held, so it times out. Every transfer to another board starts with a write to the PCA9548.

But one or two falling clock edges freed every hold above. A hold like these could outlast eight hours and a reset of the RP2350 only if the I2C controller sent no clock edge in all that time. That is the case if the controller refuses to start a transfer while SDA is low, and nobody has checked whether it does. If it starts one anyway, the night's hold was a more stubborn kind that the soak tests have not seen again.

Three facts explain why the fault lasted until the power went off:

- A board behind the PCA9548 shares the Presto's wires while its channel is open. The multiplexer cannot be told to close that channel, because the command travels over the same wires.
- The reset button resets only the RP2350. The boards keep their power, so the stuck board keeps holding the wire, and the PCA9548 keeps its channel open. The PCA9548's RESET pin is not wired.
- Pimoroni's C drivers, which the BME690 and the SCD-41 use, call the pico-sdk's `i2c_write_blocking` and `i2c_read_blocking`. Those have no timeout, so on a stuck bus they never return, and Ctrl-C cannot stop them. After the reset, the multiplexer looked absent, `select()` therefore did nothing, and the BME690's driver started a transfer that could not end.

Miasma now does four things about it:

1. A `BusGuard` reads both wires through their pins each time a route is selected, which `open_on_route` and `run_on_route` do before every operation. The read works while the I2C controller owns the pins, and it took 19 µs on the development Presto.
2. When a wire is low, the guard runs the bus clear from section 3.1.16 of the [I2C specification](https://www.nxp.com/docs/en/user-guide/UM10204.pdf). It takes the two pins from the I2C controller and sends up to nine clock pulses. After each pulse it tries a STOP, the signal that ends a transfer. When the pulses are done, it gives the pins back. A board that was cut off while sending a byte lets go of SDA within nine pulses.
3. When the clear fails, the guard refuses the transfer with `BusStuckError`. The sensor's row reads `not found` or `no response`, no driver runs, and Miasma keeps going. Each row tries again 10 s later, so the readout recovers by itself once the board lets go.
4. The guard also clears the bus once at start-up, straight after an operation that times out or fails with a wire left low, and after a transfer to the PCA9548 times out or fails with a wire left low. After those last two, `Multiplexer.select()` tries the mask once more, so a board that takes SDA as its channel opens costs a clear, not a reading. `Multiplexer.select()` now looks for a multiplexer that did not answer at start-up, and it raises on a timeout instead of doing nothing.

Every clear puts one line on the serial console, except a clear that leaves the bus stuck just as the last one reported. The first line below is from the development Presto's start-up on 2026-12-15. The second is from the logic tests, which model a PMSA003I that leaves SDA held, so it shows what a freed bus looks like and has no timestamp:

```plaintext
Miasma [     22.695] bus: clear at start-up: was SDA high, SCL high; 1 clock pulse; now SDA high, SCL high: idle; no operation before it
bus: clear after a failed operation: was SDA low, SCL high; 6 clock pulses; now SDA high, SCL high: freed; last operation 0 ms earlier: PMSA003I reading a frame on multiplexer channel 4: failed: [Errno 5] EIO
```

A line gives the level of each wire before and after, the number of pulses, and the last operation that reached the bus, which is the one to suspect. The guard reports a bus that stays stuck once, then counts it in the heartbeat's `stuck` figure. It reports again when the bus frees itself or when a different wire is held.

The fix has limits:

- No clock pulse can be sent while a board holds SCL, and a board that never lets go of SDA ignores the pulses. Software cannot free either. Unplug the Presto.
- A bus that sticks in the middle of a C driver's own transfer still hangs Miasma, because nothing can interrupt the driver. A hung Presto reports nothing, so the guard announces each call into such a driver before it starts, as in `bus: no-timeout call: BME690 reading on multiplexer channel 1`. After a hang, that announcement is the last line in the log, and it names the operation that hung. The guard waits 5 ms after each one, because a blocked driver also stops the Presto's USB serial port, as "Serial console" below measures. The BME690 and the SCD-41 together print about 0.7 of these lines a second. Only a watchdog, a timer that resets the chip unless code feeds it, can end that, and the one in "Over-the-air updates" is not built.
- The guard has freed 32 real holds: the 4 of the 600 fast reads above, and the 28 of the soak tests of 2026-12-15 and 2026-12-16. Nobody has seen it meet a hold that lasts, like the one of that night. The logic tests run it against models of a stuck board in `tests/fake_bus_lines.py`. A `FakeI2C` given those wires raises `ETIMEDOUT` while one is low, as `machine.I2C` does. The fake C drivers reach their boards through `FakeI2C.device_for_firmware_driver()`, which raises `FirmwareDriverHangError` on a stuck bus where the real drivers hang, so a test fails if any code path lets a C driver start there. On the development Presto on 2026-12-15, a clear of the healthy bus took 3.5 ms, and drivers built before it read their sensors after it. The whole application then ran under `just run` from the splash screen to the readout's first heartbeat.

So far every hold has been of SDA, and the pulses freed each one. The next stuck bus will show which wire is held and whether the pulses free it. If SCL is the one, the cure is hardware, and syn has not chosen any:

- A pulse on the RESET pins of the PCA9548 and the PMSA003I ends the fault, as long as it does not travel over the bus. An I2C GPIO expander cannot send it, because its own command needs the bus that is stuck. A wire from GPIO 0, the RP2350's only spare pin, on a bare test pad, could send it. So could a co-processor that watches the bus, as "A co-processor that resets the bus" below describes.
- An expander could still prevent the fault, if the PMSA003I turns out to cause it, by holding the sensor asleep between readings. "PMSA003I sleep mode" above covers that.
- Leaving every multiplexer channel open, or replacing the multiplexer with passive hubs, does not help. Every address on the bill of materials is unique, so the boards can share one bus, but a stuck board then holds that bus all the time, and the PMSA003I sees every other board's traffic.

#### A co-processor that resets the bus

syn proposed this on 2026-12-15, for a hold that the clock pulses cannot free, and has neither chosen nor built any of it. Whether it is needed waits on the soak tests: if the guard frees every hold, it is not. The guard freed all 23 holds of the 11-hour soak test of 2026-12-16.

A co-processor is a small microcontroller board, such as Adafruit's [QT Py RP2040](https://www.adafruit.com/product/4900), wired to the boards' RESET pins. It decides for itself that the bus is stuck and pulses those pins, so its signal never travels over the bus. It can act while Miasma is hung or the Presto is rebooting.

The PCA9548's RESET pin exists for this job. NXP's [datasheet](https://www.nxp.com/docs/en/data-sheet/PCA9548A.pdf) says that it lets the chip "recover from a situation where one of the downstream I2C-buses is stuck in a LOW state". A low pulse of a few nanoseconds resets the chip's state machine and closes every channel. Every sensor sits behind the PCA9548, so the pulse frees the Presto's side of the bus whichever board holds whichever wire, SCL included. If a board behind the PCA9548 held the wire on 2026-12-15, the pulse would have freed the Presto's side without the unplug. Adafruit's board brings the pin out as RST, pulled high, next to the upstream SDA and SCL pins.

The pulse frees only the Presto's side. The board that held the wire keeps holding its own channel, and the PCA9548 joins that channel to the bus again when Miasma next opens it, at the row's retry 10 s later. The clear that follows ends the hold if the guard's clock pulses can free it. If they cannot, the bus is stuck again, and the Presto cannot close the channel, because that command needs the bus. The other rows then fail until the next pulse, and each waits 10 s before it retries. So a hold that lasts takes out more than its own sensor, unless a pulse resets the board that holds it as well, or the readout stops reopening a channel that keeps sticking, which nobody has written.

| Board                                                         | Reset pin                                                                      | What a pulse does                                                                                                                                                                                                                                                                                                                                                                                                          |
| ------------------------------------------------------------- | ------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| PCA9548                                                       | RST, low to reset                                                              | Closes every channel and resets the chip's I2C state machine.                                                                                                                                                                                                                                                                                                                                                              |
| PMSA003I                                                      | RST, low to reset, per [Adafruit](https://learn.adafruit.com/pmsa003i/pinouts) | Restarts the module, which then needs 30 s before its readings settle. Adafruit's [schematic](https://github.com/adafruit/Adafruit-PMSA003I-PCB) joins the pin to the module through a 1N4148 diode, with a 100 kΩ pull-up on the module's side, as it does SET, so the pin can only pull RESET low. Nobody knows whether the diode's drop takes the module's input low enough, or whether a reset lets go of a held wire. |
| DS3231                                                        | RST, an output                                                                 | Nothing for the bus. Analog Devices' [datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/ds3231.pdf) says "The state of RST does not affect the I2C interface", and the interface keeps running on the coin cell, so not even a power cut resets it. The datasheet's cure is to clock SCL until SDA goes high, which the guard's bus clear does.                                               |
| BME690, ICP-10125, SCD-41, AS7343, LSM6DSOX + LIS3MDL, AS3935 | none                                                                           | None has a reset pin, according to the makers' pinouts and product pages. Some take a reset command, such as the BME690's soft reset, but a command needs the bus, so a stuck bus leaves only a power cut.                                                                                                                                                                                                                 |

Bosch's [datasheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme690-ds001.pdf) adds that the BME690 never stretches the clock, and that its SCL pin is an input with no way to pull the wire low. If the next stuck bus holds SCL, the BME690 is not the board holding it.

As first proposed, the co-processor pings the Presto and pulses the pins when the Presto does not answer. It cannot work that way round. The Presto's I2C0 is the bus's controller, and section 4.3 of the [RP2040 datasheet](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf) says that its I2C block runs as a controller or a target, never both at once. The RP2350 uses the same Synopsys block, so nothing can address the Presto. The other way round, the Presto writes a heartbeat to the co-processor, and silence sets off the pulse. The heartbeat has two faults:

- The Presto also falls silent during a REPL session, an mpremote command, `just run`, a reboot, and a screen's 10 s wait for a touch. A co-processor that waited only for silence would reset the PCA9548 and the PMSA003I through every one of them.
- To hear a heartbeat, the co-processor must be an I2C target ahead of the multiplexer, the one place where a PCA9548 reset cannot cut a board off. A target can hold the bus. An RP2040 target, for one, holds SCL low after a read request until its firmware supplies a byte, as section 4.3.10.1.2 of the RP2040 datasheet says. A co-processor whose firmware stalled there would hold the bus where nothing could free it.

The co-processor can watch the wires instead. Two input pins on SDA and SCL make the same reads that the guard does, and they never drive the wires. A wire that stays low for seconds is stuck, because a bit lasts 20 µs at 50 kHz, `machine.I2C` gives up after 50 ms, and an idle bus rests high through a REPL session and a reboot alike. The co-processor then needs no address and no heartbeat, and with the series resistors below, nothing it does can hold the bus. It would work in these steps:

1. The co-processor reads both wires about once a millisecond and times how long each stays low.
2. When one stays low for a few seconds, it pulses the PCA9548's RST low for about a millisecond, then lets go. A needless pulse would cost nothing, because no healthy transfer holds a wire that long, and `Multiplexer.select()` writes the channel mask again before every operation.
3. If both wires then read high, the holder was behind the multiplexer. If the bus sticks again soon after each of several pulses, the co-processor pulses the PMSA003I's RST as well, because the PMSA003I is the only sensor with a reset pin and the first suspect.
4. If a wire stays low after the pulse, the holder is ahead of the multiplexer. The candidates are then the Presto, the PCA9548's own upstream pins, and the co-processor's two inputs, which the series resistors below rule out. The co-processor can do nothing more. The RP2350's watchdog, under "Over-the-air updates", can reset the Presto, and TI gives a power cut as the only other way to reset a PCA9548.

The wiring has to keep the co-processor from becoming a fault of its own:

- Pull each RST pin low or let it go, and never drive it high. Each pin has its own pull-up, and TI's [datasheet](https://www.ti.com/lit/ds/symlink/pca9548a.pdf) warns that a RESET above the chip's supply drives current into it.
- Keep the RST lines free while the co-processor starts. An RP2040's pins come out of reset with their pull-down on, as section 2.19.6.3 of its datasheet says. That pull-down, against the PMSA003I's diode and 100 kΩ pull-up, would hold the module's reset input near 1.5 V, between the logic levels, at every power-up and every reset of the co-processor. That figure comes from the nominal resistances, and nobody has measured it. On the PCA9548's RST, the effect depends on the pull-up that Adafruit fitted, which nobody has checked. A small N-channel MOSFET on each RST line solves both, because its drain can only pull low, and the pull-down holds its gate off.
- Put a resistor of about 100 kΩ in series with each input. Against the PCA9548 board's 10 kΩ pull-ups, a pin that a firmware fault turned into a low output could then pull its wire no lower than about 3 V. That stays above the 2.3 V high threshold, and the input protection of an unpowered co-processor could do no worse. The inputs still read the wires, because an input pin draws almost no current.
- Turn the pull-down off on both inputs as the firmware starts. Through the series resistor, it would make an idle wire read low, and the co-processor would pulse the RESET pins every few seconds.
- Power the co-processor from the bus's own 3.3 V, the PCA9548 board's V+ pin, so that it shares the bus's power cuts. Nobody has checked how the QT Py RP2040 takes 3.3 V on a pin, or what happens when its USB port is plugged in at the same time, which logging over USB needs. Its current counts against the 3.3 V rail, which "Power" asks to measure first.
- Wire the co-processor to the PCA9548 board's upstream breakout pins, which carry V+, GND, SDA, SCL, and RST, all that it needs to watch the bus and reset the multiplexer, so no Qw/ST connector is needed. The PMSA003I's RST takes one more wire.

The design leaves these gaps:

- A Presto hung inside a C driver stays hung, unless freeing the bus lets the driver's transfer finish, which nobody has tested. A read that finished that way would return bytes that the pull-ups made, not the sensor. The RP2350's watchdog is still needed. With both in place, the recovery that took an unplug on 2026-12-15 would run by itself.
- The co-processor treats the symptom. If dips in the 3.3 V rail cause the holds, it does nothing about the dips.
- The Presto does not learn of a pulse. After a PMSA003I reset, the readout would show 30 s of unsettled readings as settled. The co-processor can log its pulses on its own USB serial port during a soak test on the bench.
- Its firmware sits outside the over-the-air design, like the hardware in "What an update cannot fix", so it has to be small and tested before the Presto leaves. Written in MicroPython, its logic could run in the logic tests on the Unix port, as Miasma's does.
- A sensor without a reset pin that holds its wire for good comes back only after a power cut, which is what ended the fault of 2026-12-15. The co-processor could switch the multiplexer's power through a load switch, but no board on the bill of materials has one. The DS3231 would carry on from its coin cell, and nobody has checked whether the Presto's pull-ups would feed the unpowered boards through the bus wires.
- The same board could drive the PMSA003I's SET pin, as "PMSA003I sleep mode" describes, or read the microphone, as route 3 under "Microphone and speaker" describes. Both jobs need it to answer the Presto on I2C, which brings back the target ahead of the multiplexer, so keep this job on a board of its own.

A wire from GPIO 0's test pad to the PCA9548's RST would need no second firmware, and the guard would pulse it after a clear that fails, so it would know when the multiplexer was reset. It works only while Miasma runs, though, so a hang inside a C driver waits for the RP2350's watchdog. The pad also means soldering to the Presto, against the rule that new hardware never takes a Presto pin. The co-processor takes none, though it joins the bus wires without being an I2C device, and it acts whatever the Presto is doing.

### Multiplexer

`miasma.multiplexer` drives the PCA9548 and holds the channel map.

| Name                                                                                                                                           | Kind      | Meaning                                                                                                                                                                                                                                                                                                                                                                                                                           |
| ---------------------------------------------------------------------------------------------------------------------------------------------- | --------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PCA9548_ADDRESS`                                                                                                                              | constant  | `0x70`                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `CHANNEL_COUNT`                                                                                                                                | constant  | `8`                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ALL_CHANNELS_CLOSED`                                                                                                                          | constant  | `0`, the channel mask that closes every channel                                                                                                                                                                                                                                                                                                                                                                                   |
| `ICP10125_CHANNEL`, `BME690_CHANNEL`, `SCD41_CHANNEL`, `IMU_CHANNEL`, `PMSA003I_CHANNEL`, `AS7343_CHANNEL`, `DS3231_CHANNEL`, `AS3935_CHANNEL` | constant  | `0` to `7` in that order, the channel map as wired. The 9-DoF board's two chips share `IMU_CHANNEL`. This module is the one place to change when the wiring changes.                                                                                                                                                                                                                                                              |
| `Multiplexer(i2c, address=PCA9548_ADDRESS, guard=None)`                                                                                        | class     | Closes every channel on construction because the PCA9548 keeps its mask across a soft reset. With a `BusGuard`, every `select()` first checks the bus's wires.                                                                                                                                                                                                                                                                    |
| `Multiplexer.present`                                                                                                                          | attribute | False until the multiplexer answers at `address`. A board wired straight to the Presto's Qw/ST port in its place still works without it.                                                                                                                                                                                                                                                                                          |
| `Multiplexer.probe_error`                                                                                                                      | attribute | While `present` is False, the error from the last search for the multiplexer. `EIO` means that nothing answered, and `BusStuckError` or `ETIMEDOUT` that the bus is stuck. None once it is found.                                                                                                                                                                                                                                 |
| `Multiplexer.i2c`, `Multiplexer.address`                                                                                                       | attribute | The bus, and the PCA9548's address                                                                                                                                                                                                                                                                                                                                                                                                |
| `Multiplexer.guard`                                                                                                                            | attribute | The `BusGuard`, or None                                                                                                                                                                                                                                                                                                                                                                                                           |
| `Multiplexer.select(channel)`                                                                                                                  | method    | Opens one channel, closes the rest, and reads the mask back. With a guard, it reads the wires between the write and the read-back, and after a timeout, or a failure that leaves a wire low, it clears the bus and tries once more. Raises `OSError` if the bus is stuck or the transfer times out, and, once the multiplexer has answered, if it stops answering or the mask does not stick. Raises `ValueError` outside 0 to 7. |
| `Multiplexer.close_all()`                                                                                                                      | method    | Closes every channel. Does nothing while `present` is False.                                                                                                                                                                                                                                                                                                                                                                      |
| `MultiplexerError`                                                                                                                             | exception | A transfer to the PCA9548 failed, or its mask did not read back. It subclasses `BusError`, and its message names the step, and with a guard the wires' levels after the write, as in `failed while reading back mask 0x10, with SDA high, SCL high after the write`.                                                                                                                                                              |
| `Route(i2c, multiplexer=None, channel=None, guard=None)`                                                                                       | class     | How to reach one board. Pass both a multiplexer and a channel for a board behind the PCA9548, or neither for a board on the Presto's Qw/ST port. A route behind the multiplexer uses its guard, so pass `guard` only for a board on the Presto's Qw/ST port. Passing only one of the multiplexer and the channel, or a guard as well as a multiplexer, raises `ValueError`.                                                       |
| `Route.select()`                                                                                                                               | method    | Checks the bus's wires and opens the board's channel. The wrappers call it before every access.                                                                                                                                                                                                                                                                                                                                   |
| `Route.note(sensor_name, action, error=None)`                                                                                                  | method    | Tells the guard which operation just ran, and the error it raised if it failed. `open_on_route` and `run_on_route` call it.                                                                                                                                                                                                                                                                                                       |
| `Route.announce_untimed(sensor_name, action)`                                                                                                  | method    | Tells the guard that an operation is about to start in a driver with no timeout. The two helpers call it when given `untimed=True`.                                                                                                                                                                                                                                                                                               |
| `Route.i2c`, `Route.guard`                                                                                                                     | attribute | The shared bus, and the `BusGuard` or None                                                                                                                                                                                                                                                                                                                                                                                        |
| `Route.multiplexer`, `Route.channel`                                                                                                           | attribute | The `Multiplexer` and the board's channel, or None for a board on the Presto's Qw/ST port                                                                                                                                                                                                                                                                                                                                         |
| `str(route)`                                                                                                                                   | method    | `the Presto's Qw/ST port`, or `multiplexer channel` and its number. Every error message and bus report names the route this way.                                                                                                                                                                                                                                                                                                  |

While no multiplexer has answered, `select()` looks for it again at every call. When nothing answers at `address`, or the mask does not read back, it returns without opening a channel. When the transfer times out, fails and leaves a wire low, or the guard finds a wire held, it raises, because a stuck bus is not a missing multiplexer, and a driver must not start on one.

The PCA9548 joins a channel to the bus at the STOP that ends the write of its mask, so the read-back is the first transfer that the board behind it sees. Five times in the soak tests of 2026-12-15 and 2026-12-16, the PMSA003I took SDA during that read-back, which failed with `EIO`. Each time the PMSA003I's row failed, rebuilt its wrapper 10 s later, and waited 30 s for a sensor that had never stopped. Now `select()` clears the bus and writes the mask once more, and its clear reads like this in the logic tests:

```plaintext
bus: clear after a failed transfer to the PCA9548 (PCA9548 at 0x70 failed while reading back mask 0x10, with SDA high, SCL high after the write: [Errno 5] EIO): was SDA low, SCL high; 2 clock pulses; now SDA high, SCL high: freed; no operation before it
```

The levels after the write tell a board that already held SDA when its channel opened from one that took it during the read-back. The soak tests never recorded them, because the code that reads them came after. The last operation in such a line ran before the channel opened, so suspect the board behind the channel that the mask opens.

### Errors

`miasma.sensors.common` holds the errors that every wrapper raises, the two helpers that raise them, and the register helpers that several wrappers share.

| Name                                                                 | Kind      | Meaning                                                                                                                                             |
| -------------------------------------------------------------------- | --------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SensorError`                                                        | exception | The base class. Catch it to keep the application running.                                                                                           |
| `SensorNotFoundError`                                                | exception | A sensor class could not be built because nothing answered or the driver rejected the board.                                                        |
| `DriverMissingError`                                                 | exception | The driver module is not on the device. It subclasses `SensorNotFoundError`.                                                                        |
| `SensorReadError`                                                    | exception | An operation on a sensor failed, or its data failed a check.                                                                                        |
| `open_on_route(route, sensor_name, open_driver, untimed=False)`      | function  | Selects the route, then returns `open_driver()`. Converts `ImportError`, `OSError`, and `RuntimeError` into the errors above.                       |
| `run_on_route(route, sensor_name, action, operation, untimed=False)` | function  | Selects the route, then returns `operation()`. Converts `OSError` and `RuntimeError` into `SensorReadError`.                                        |
| `OPENING`                                                            | constant  | `"opening"`, the name that `open_on_route` gives its operation when it tells the route about it                                                     |
| `read_register(i2c, address, register)`                              | function  | Reads one byte from a register                                                                                                                      |
| `write_register(i2c, address, register, value)`                      | function  | Writes one byte, from 0 to 255, to a register                                                                                                       |
| `ensure_awake(route, sensor_name, asleep, action)`                   | function  | Raises `SensorReadError`, naming the refused `action`, when `asleep` is true                                                                        |
| `check_settings(i2c, address, register, expected)`                   | function  | Reads back as many bytes as `expected` holds and raises `RuntimeError` if they differ, as they do after a power cut. Call it inside `run_on_route`. |

Programming errors pass through. A `ValueError` for an out-of-range setting stays a `ValueError`.

Both helpers select the route first, and with a `BusGuard` that select refuses a stuck bus, so a driver never starts a transfer on one. Afterwards they tell the route how the operation ended, with `Route.note()`, and the guard names the last operation when it reports a stuck bus. They skip that when the driver module is missing, which means the driver made no transfer, and when a programming error passes through. They also skip it when the operation raises a `SensorError` of its own, as the AS7343's measurement timeout and the identity checks of the ICP-10125 and the AS7343 do. Keep every driver call inside one of the two helpers.

Pass `untimed=True` for a call into a driver that has no timeout, which today means Pimoroni's C drivers for the BME690 and the SCD-41. The route then announces the call on the serial console before it starts, as "A stuck bus" above explains.

### SCD-41

`miasma.sensors.scd41` wraps the firmware's `breakout_scd41` driver for the Sensirion SCD-41 at `0x62`. The driver already reports CO2 in ppm, temperature in °C, and relative humidity in %. The wrapper converts one value, the ambient pressure, which it takes in pascals and sends in hectopascals. It adds single-shot measurement, power-down, and wake-up, which the driver lacks, as raw commands on the shared bus.

| Name                                                                                  | Kind     | Meaning                                                                                                                                                                             |
| ------------------------------------------------------------------------------------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SCD41_ADDRESS`, `SENSOR_NAME`                                                        | constant | `0x62`, and `"SCD-41"`                                                                                                                                                              |
| `SINGLE_SHOT_DURATION_MS`                                                             | constant | `5000`, how long a single shot takes                                                                                                                                                |
| `WAKE_UP_DURATION_MS`, `POWER_DOWN_DURATION_MS`                                       | constant | `30` and `1`                                                                                                                                                                        |
| `MIN_AMBIENT_PRESSURE_HPA`, `MAX_AMBIENT_PRESSURE_HPA`                                | constant | `700` and `1200`                                                                                                                                                                    |
| `MAX_ALTITUDE_M`                                                                      | constant | `3000`                                                                                                                                                                              |
| `MAX_CO2_PPM`                                                                         | constant | `40_000`, the top of the sensor's output range                                                                                                                                      |
| `ambient_pressure_hpa(pressure_pa)`                                                   | function | Converts pascals to the whole hectopascals that the sensor takes, rounding half up. Raises `ValueError` outside 700 to 1200 hPa.                                                    |
| `Scd41Reading`                                                                        | class    | `co2_ppm` (an integer), `temperature_celsius`, and `relative_humidity_percent`                                                                                                      |
| `Scd41(route)`                                                                        | class    | Wakes the sensor, stops any periodic measurement, and builds the driver. Blocks for about 560 ms.                                                                                   |
| `Scd41.start_periodic()`                                                              | method   | A measurement every 5 s, at about 15 mA                                                                                                                                             |
| `Scd41.start_low_power_periodic()`                                                    | method   | A measurement every 30 s, at about 3.2 mA                                                                                                                                           |
| `Scd41.stop_periodic()`                                                               | method   | Stops periodic measurement. Blocks for 500 ms. The driver ignores the sensor's errors, so it raises `SensorReadError` only during a single shot or when the route fails.            |
| `Scd41.start_single_shot()`                                                           | method   | Starts one measurement, ready 5 s later                                                                                                                                             |
| `Scd41.ready()`                                                                       | method   | True when a measurement is waiting. It stays off the bus during a single shot.                                                                                                      |
| `Scd41.read()`                                                                        | method   | Returns an `Scd41Reading`. Raises `SensorReadError` when no measurement is waiting.                                                                                                 |
| `Scd41.sleep()`                                                                       | method   | Stops periodic measurement if the wrapper started it, then powers the sensor down.                                                                                                  |
| `Scd41.wake()`                                                                        | method   | Wakes the sensor and checks that it answers. Blocks for about 31 ms, or about 41 ms on a guarded route, whose guard waits 5 ms after announcing each of its two calls.              |
| `Scd41.set_ambient_pressure(pressure_pa)`                                             | method   | Pressure compensation, from 70 000 to 120 000 Pa. Works during periodic measurement and overrides the altitude.                                                                     |
| `Scd41.set_altitude(altitude_m)`                                                      | method   | Altitude compensation, from 0 to 3000 m                                                                                                                                             |
| `Scd41.set_temperature_offset(offset_celsius)`, `Scd41.temperature_offset()`          | method   | The sensor's self-heating, 4 °C by default. It corrects temperature and humidity, not CO2. Sensirion recommends 0 to 20 °C, and the driver raises `ValueError` outside 0 to 175 °C. |
| `Scd41.set_automatic_self_calibration(enabled)`, `Scd41.automatic_self_calibration()` | method   | On by default. It assumes the sensor sees fresh air, about 400 ppm, at least once a week.                                                                                           |
| `Scd41.force_recalibration(target_co2_ppm)`                                           | method   | Recalibrates against air of a known CO2 level and returns the correction in ppm. Blocks for 400 ms. Raises `SensorReadError` if the sensor rejects it.                              |

`ready()` and `read()` return at once, so the main loop polls them:

```python
from miasma.sensors.scd41 import Scd41

scd41 = Scd41(scd41_route)
scd41.set_ambient_pressure(101_325)
scd41.start_single_shot()

# Later, on each pass of the main loop until the reading arrives:
if scd41.ready():
    reading = scd41.read()
    scd41.sleep()
```

A sleeping sensor answers nothing, so `ready()` and `read()` raise `SensorReadError` until `wake()`. Before the next shot, call `wake()`, send the settings again, and call `start_single_shot()`. The wrapper discards that shot too, so the reading takes 10 s.

Sensirion says to discard the first single-shot reading after a power cycle, and it counts `power_down` and `wake_up` as one. The wrapper does this itself. After construction or `wake()`, `ready()` reads the first finished shot, throws it away, starts another, and returns False, so that first result takes 10 s instead of 5 s.

The wrapper keeps the sensor's mode rules itself, instead of trusting the sensor to refuse a command. During periodic measurement, only `ready()`, `read()`, `stop_periodic()`, `set_ambient_pressure()`, `sleep()`, and `wake()` go ahead. During the 5 s of a single shot, only `ready()` and `read()` go ahead, and they stay off the bus. A refused command sends nothing and raises `SensorReadError`. The wrapper does not track sleep, so it refuses nothing after `sleep()`. Until `wake()`, every method that reaches the sleeping sensor raises `SensorReadError`. The exception is `stop_periodic()`, whose driver call ignores errors, so it returns as if it had worked.

The ambient pressure usually comes from another sensor, so `set_ambient_pressure()` treats an impossible value as bad data and raises `SensorReadError`. The other settings come from configuration, so an out-of-range altitude, temperature offset, or recalibration target raises `ValueError`.

Settings live in the sensor's RAM. A power cycle loses them, and so does building an `Scd41`, because its driver reloads the settings saved in the sensor's non-volatile memory (EEPROM). Sensirion lists `power_down` and `wake_up` as one way to power-cycle the sensor without saying whether settings survive, so send them again after `wake()` as a precaution.

Automatic self-calibration does not run while the sensor sleeps between shots. In idle single-shot use, Sensirion tunes it for one shot every 5 minutes. A sensor that sleeps between shots needs `force_recalibration()` from time to time. Run periodic measurement for at least 3 minutes in steady air with a known CO2 level, call `stop_periodic()`, and then call `force_recalibration()`.

### ICP-10125

`miasma.sensors.icp10125` reads the TDK InvenSense ICP-10125 at `0x63` through the chip's own commands, without the firmware's `breakout_icp10125`. It follows datasheet DS-000329 and TDK's own driver. Construction reads the sensor's four calibration words, every reply's CRC is checked, and the datasheet's formula converts each measurement to pascals and °C.

| Name                                                                | Kind             | Meaning                                                                                                                                                                                                                          |
| ------------------------------------------------------------------- | ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ICP10125_ADDRESS`, `SENSOR_NAME`                                   | constant         | `0x63`, and `"ICP-10125"`                                                                                                                                                                                                        |
| `ICP10125_PRODUCT_CODE`                                             | constant         | `0x08`, bits 5 to 0 of the chip's ID word                                                                                                                                                                                        |
| `LOW_POWER`, `NORMAL`, `LOW_NOISE`, `ULTRA_LOW_NOISE`               | constant         | The measurement modes, as the chip's commands that send temperature first                                                                                                                                                        |
| `MEASUREMENT_MODES`                                                 | constant         | All four modes, in that order                                                                                                                                                                                                    |
| `CONVERSION_TIME_US`                                                | constant         | Maps each mode to its maximum conversion time from the datasheet, `1800`, `6300`, `23800`, and `94500` µs, which `read()` waits for                                                                                              |
| `crc8(data)`                                                        | function         | The CRC-8 that the chip sends after each 16-bit word                                                                                                                                                                             |
| `temperature_celsius(raw_temperature)`                              | function         | Converts the chip's 16-bit temperature to °C                                                                                                                                                                                     |
| `pressure_pa(raw_pressure, raw_temperature, calibration_constants)` | function         | Converts the chip's 24-bit pressure to pascals, compensated for temperature                                                                                                                                                      |
| `Icp10125Reading`                                                   | class            | `pressure_pa` and `temperature_celsius`                                                                                                                                                                                          |
| `Icp10125(route, mode=NORMAL)`                                      | class            | Soft-resets the sensor, checks its product code, and reads its calibration words. Raises `SensorNotFoundError` when nothing answers, another chip answers, or a reply fails its CRC check, and `ValueError` for an unknown mode. |
| `Icp10125.calibration_constants`                                    | attribute        | The four calibration words, as signed integers                                                                                                                                                                                   |
| `Icp10125.mode`, `Icp10125.set_mode(mode)`                          | property, method | The mode that `read()` uses. `set_mode()` raises `ValueError` for an unknown mode.                                                                                                                                               |
| `Icp10125.read()`                                                   | method           | Measures once and returns an `Icp10125Reading`, blocking for the mode's conversion time. Raises `SensorReadError` when the bus fails, the chip refuses the transfer, or a reply fails its CRC check.                             |

The modes trade conversion time and current against noise. These figures come from datasheet DS-000329, at one measurement a second:

| Mode              | Conversion time | Current | Pressure noise |
| ----------------- | --------------- | ------- | -------------- |
| `LOW_POWER`       | 1.8 ms          | 1.3 µA  | 3.2 Pa RMS     |
| `NORMAL`          | 6.3 ms          | 2.6 µA  | 1.6 Pa RMS     |
| `LOW_NOISE`       | 23.8 ms         | 5.2 µA  | 0.8 Pa RMS     |
| `ULTRA_LOW_NOISE` | 94.5 ms         | 10.4 µA | 0.4 Pa RMS     |

The sensor wakes for each measurement and returns to idle at about 1 µA, so the wrapper has no `sleep()` or `wake()`. The chip ignores every transfer while it measures, so a read that comes too early fails instead of returning old data. If construction finds the chip busy, as after a restart in the middle of a measurement, it waits out the longest conversion time and tries once more.

The wrapper waits with `time.sleep_us()`, because `time.sleep_ms()` can return a millisecond early on the Presto, as the start of "Sensor modules" explains. The development Presto's sensor finishes a `LOW_POWER` conversion in 1.4 to 1.6 ms. On 2026-12-14 a `sleep_ms(2)` wait made the chip refuse 6 reads in 500, where `sleep_us(1800)` made it refuse none.

Pimoroni's driver gets three things wrong, in pimoroni-pico v1.29.0 and on main as of December 2026:

- The datasheet builds the raw pressure as `P_MMSB << 16 | P_MLSB << 8 | P_LMSB` and discards `P_LLSB`. The driver drops `P_LMSB` instead and ORs `P_LLSB` into bits 8 to 15. The development Presto's sensor sent `0x00` in `P_LLSB` in all 41 frames of a test on 2026-12-14. There the driver's pressure read up to 255 counts, about 1.4 Pa, low, in steps of that size. The datasheet does not promise that `P_LLSB` stays zero, and a sensor that sent anything else would read high by up to 65,280 counts, several hPa.
- It reads the calibration words as unsigned, where section 5.10 of the datasheet says they are signed. A sensor with a negative word would read far out. The development Presto's sensor has four positive words, 191, 314, 448, and 3825.
- It ignores bus errors, so a sensor that stops answering leaves it decoding stale memory.

On the development Presto on 2026-12-14, the wrapper's pressure averaged 0.67 Pa and 0.72 Pa above the driver's in two runs, close to the 0.69 Pa that a dropped `P_LMSB` costs on average. It read 0.87 hPa below the BME690, within the ICP-10125's ±1 hPa absolute accuracy. Back-to-back readings through the wrapper scattered by 2.75 Pa in `LOW_POWER` mode, 1.20 Pa in `NORMAL`, 0.66 Pa in `LOW_NOISE`, and 0.38 Pa in `ULTRA_LOW_NOISE`, standard deviations of 500 readings in `LOW_POWER` and 50 in each other mode. Those are close to the datasheet's noise figures, and shorter runs that day gave 0.30 to 0.50 Pa in `ULTRA_LOW_NOISE`.

### BME690

`miasma.sensors.bme690` wraps the firmware's `breakout_bme69x` driver for the Bosch BME690 at `0x76`, or `0x77` with its address jumper changed. The driver runs Bosch's BME69x API, which returns °C, pascals, % relative humidity, and the gas plate's resistance in ohms, so the wrapper converts nothing. It reads the status bits that come with each measurement and reports a gas resistance only when it can be trusted.

| Name                                                                                                           | Kind     | Meaning                                                                                                                                                                                                      |
| -------------------------------------------------------------------------------------------------------------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `BME690_ADDRESS`, `BME690_ALTERNATE_ADDRESS`                                                                   | constant | `0x76` and `0x77`                                                                                                                                                                                            |
| `SENSOR_NAME`                                                                                                  | constant | `"BME690"`                                                                                                                                                                                                   |
| `OVERSAMPLING_1X` to `OVERSAMPLING_16X`, `OVERSAMPLING_SETTINGS`                                               | constant | Oversampling settings, as the driver's values. Skipping a measurement is not offered.                                                                                                                        |
| `FILTER_COEFF_OFF` to `FILTER_COEFF_127`, `FILTER_COEFFICIENTS`                                                | constant | Coefficients of the infinite impulse response (IIR) filter, as the driver's values                                                                                                                           |
| `STANDBY_TIME_OFF`                                                                                             | constant | `8`, the setting for the output data rate that forced mode uses                                                                                                                                              |
| `STATUS_GAS_VALID`, `STATUS_HEATER_STABLE`                                                                     | constant | `0x20` and `0x10`, the status bits that the wrapper checks                                                                                                                                                   |
| `DEFAULT_HEATER_TEMPERATURE_C`, `DEFAULT_HEATER_DURATION_MS`                                                   | constant | `300` and `100`                                                                                                                                                                                              |
| `MAX_HEATER_TEMPERATURE_C`, `MAX_HEATER_DURATION_MS`                                                           | constant | `400` and `4032`                                                                                                                                                                                             |
| `Bme690Reading`                                                                                                | class    | `temperature_celsius`, `pressure_pa`, `relative_humidity_percent`, `gas_resistance_ohms`, `gas_valid`, and `heater_stable`                                                                                   |
| `Bme690(route, address=BME690_ADDRESS)`                                                                        | class    | Builds the driver. Raises `ValueError` for an address other than `0x76` or `0x77`.                                                                                                                           |
| `Bme690.configure(temperature_oversampling, pressure_oversampling, humidity_oversampling, filter_coefficient)` | method   | Sets oversampling and the IIR filter. Every argument has a default, and the defaults restore the driver's start-up configuration. Raises `ValueError` for a value that is not one of the module's constants. |
| `Bme690.set_heater(temperature_celsius, duration_ms)`                                                          | method   | Sets the gas heater for every later `read()`, from 1 °C to 400 °C and from 1 ms to 4032 ms. Raises `ValueError` outside those ranges.                                                                        |
| `Bme690.read_duration_ms()`                                                                                    | method   | How long `read()` blocks with the current settings, by Bosch's timing model                                                                                                                                  |
| `Bme690.read()`                                                                                                | method   | Runs one forced-mode cycle and returns a `Bme690Reading`. Raises `SensorReadError` if the cycle fails.                                                                                                       |

Each `read()` is one forced-mode cycle. The sensor measures temperature, pressure, and humidity, heats its gas plate and measures the gas, then sleeps again at about 0.11 µA by itself, so the wrapper has no `sleep()` or `wake()`. The heater draws about 12 mA while it runs. With the defaults, `read()` blocks for about 143 ms, and heating takes 100 ms of that.

`gas_resistance_ohms` is `None` unless both `gas_valid` and `heater_stable` are True. A heater that never reaches its target needs a longer duration. Bosch says the plate needs about 20 ms to 30 ms to heat, and gives 200 °C to 400 °C as typical targets.

The gas resistance falls when reducing gases reach the heated plate, and rises when oxidising gases do. A Bosch Sensortec moderator describes both and names chlorine cleaner, exhaust NOx, and high ozone among the oxidising gases. Alcohols and most other volatile organic compounds are reducing gases. On 2026-12-15 syn held a piece of paper wet with isopropyl alcohol next to the sensor, and the reading fell sharply. An earlier spray from the bottle seemed to raise it instead, which the moving air over the plate may explain.

A reading on its own means little, since a new sensor drifts upwards as it settles and humidity changes its response. Look instead for excursions from a baseline, in either direction. Treat a rise with more care than a drop, since airflow and the settling drift also push the reading up.

The driver starts with the configuration from Bosch's forced-mode example, which oversamples temperature 2×, pressure 1×, and humidity 16×, with the IIR filter off. The binding's `configure()` has different defaults for the arguments you leave out, so the wrapper always passes every setting. The driver ignores errors from `configure()`, so a missing sensor shows up only at the next `read()`.

The driver sets the ambient temperature in Bosch's API to a fixed 20 °C, which the API uses when it converts the heater's target temperature into a resistance, and the binding cannot change that. The plate's real temperature therefore drifts a little from its target as the room warms or cools.

### AS7343

`miasma.sensors.as7343` reads the ams OSRAM AS7343 at `0x39` through its registers, without the firmware's `breakout_as7343` driver. It reports raw counts for each spectral channel, ams's basic counts, and an estimate of each channel's irradiance in mW/m². ATIME and ASTEP are the chip's two integration time registers.

| Name                                                                                                                        | Kind     | Meaning                                                                                                                                                                                                     |
| --------------------------------------------------------------------------------------------------------------------------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AS7343_ADDRESS`, `AS7343_PART_ID`, `SENSOR_NAME`                                                                           | constant | `0x39`, `0x81`, the value of the chip's ID register, and `"AS7343"`                                                                                                                                         |
| `GAINS`                                                                                                                     | constant | The gains the chip takes, from `0.5` to `2048`                                                                                                                                                              |
| `CHANNEL_COUNTS`                                                                                                            | constant | `6`, `12`, and `18`                                                                                                                                                                                         |
| `DEFAULT_GAIN`, `DEFAULT_ATIME`, `DEFAULT_ASTEP`, `DEFAULT_CHANNEL_COUNT`                                                   | constant | `256`, `29`, `599`, and `18`, which give 50.04 ms per cycle and every spectral channel                                                                                                                      |
| `MAX_ATIME`, `MAX_ASTEP`, `MAX_COUNT`                                                                                       | constant | `255`, `65534`, and `65535`                                                                                                                                                                                 |
| `READ_TIMEOUT_MARGIN_MS`                                                                                                    | constant | `1000`, how long `read()` waits past the expected measurement time                                                                                                                                          |
| `CHANNEL_PEAK_WAVELENGTHS_NM`, `CHANNELS_BY_WAVELENGTH`                                                                     | constant | Each channel's peak wavelength, from F1 at 405 nm to the near-infrared (NIR) channel at 855 nm, and the channel names in that order                                                                         |
| `TYPICAL_RESPONSIVITY_COUNTS`, `RESPONSIVITY_GAIN`, `RESPONSIVITY_INTEGRATION_TIME_MS`, `RESPONSIVITY_IRRADIANCE_MW_PER_M2` | constant | The datasheet's typical responsivity for each channel (its Figure 8), and `1024`, `27.8`, and `155`, the gain, integration time in ms, and irradiance in mW/m² it was measured at                           |
| `CURVE_PEAK_RESPONSIVITY`, `PEAK_RESPONSIVITY_COUNTS`                                                                       | constant | Each channel's peak spectral responsivity, read from the datasheet's Figure 11, and the counts at its peak, scaled so that the visible channels add up to the Figure 8 total                                |
| `integration_time_ms(atime, astep)`, `full_scale_count(atime, astep)`                                                       | function | (ATIME + 1) × (ASTEP + 1) × 2.78 µs in milliseconds, and the highest raw count for those settings                                                                                                           |
| `basic_counts(raw_count, gain, integration_time)`                                                                           | function | Raw counts divided by gain and by integration time in milliseconds                                                                                                                                          |
| `irradiance_mw_per_m2(channel_name, basic_count)`                                                                           | function | An irradiance estimate from the peak responsivity                                                                                                                                                           |
| `As7343Reading`                                                                                                             | class    | `raw_counts`, `basic_counts`, and `irradiance_mw_per_m2`, each a dictionary keyed by channel name, with `saturated`, `gain`, and `integration_time_ms`                                                      |
| `As7343(route)`                                                                                                             | class    | Checks the part ID, stops any measurement left running, turns the LED off, and powers the chip off                                                                                                          |
| `As7343.configure(gain=DEFAULT_GAIN, atime=DEFAULT_ATIME, astep=DEFAULT_ASTEP, channel_count=DEFAULT_CHANNEL_COUNT)`        | method   | Sets all four settings for every later `read()`. A setting left out goes back to its default, not to its last value. Raises `ValueError` for a value the chip cannot take, and keeps the previous settings. |
| `As7343.read()`                                                                                                             | method   | Runs one measurement and returns an `As7343Reading`. Raises `SensorReadError` if the bus fails or no result arrives in time.                                                                                |

Pimoroni's driver has four defects, in pimoroni-pico v1.29.0, which rule it out:

- Its `read()` waits for data in C with no timeout. A failed register read returns an uninitialised value, so a sensor that drops off the bus can stop the app for good.
- Its constructor leaves the chip measuring into a 128-entry FIFO, which keeps the oldest entries when full. `read()` takes the oldest entries, so its data is stale, and after an overflow it can fall out of step between channels.
- Its `set_integration_time()` writes ASTEP with the high byte first, but the chip expects the low byte first. A request for 50.04 ms gives about 55.7 ms.
- Its binding drops ASTATUS, which carries the saturation flag.

The wrapper follows the datasheet's order and the read path of Adafruit's library for this board. Each `read()` powers the chip on, writes the whole configuration, and starts one measurement. It waits for the chip's data-valid flag, AVALID, then reads ASTATUS and the data in one transfer and powers the chip off. The chip sleeps at about 0.7 µA between reads, so the wrapper has no `sleep()` or `wake()`. A measurement draws about 210 µA. Because every read sends the configuration again, a chip that lost power in between still gets it.

The chip has six analogue-to-digital converters, so its sensor multiplexer (SMUX) connects six photodiodes at a time. A measurement runs one of these auto-SMUX cycles for every six channels. Each cycle takes one integration time and a few milliseconds more, so the default 18 channels take about 160 ms. The cycles also read the broadband visible-light (VIS) photodiodes, which the wrapper does not report.

| Channel count | Channels read                           |
| ------------- | --------------------------------------- |
| `6`           | FZ, FY, FXL, NIR                        |
| `12`          | the 6-channel set, plus F2, F3, F4, F6  |
| `18`          | the 12-channel set, plus F1, F5, F7, F8 |

Basic counts come from ams, and they do not change with the gain or the integration time. The irradiance estimate scales them by each channel's responsivity at its own peak, `PEAK_RESPONSIVITY_COUNTS`. The datasheet's table of typical responsivity, `TYPICAL_RESPONSIVITY_COUNTS`, comes from two LEDs either side of each channel's peak, at 1024× gain and 27.8 ms, with 155 mW/m² of light, and for a narrow channel those LEDs miss most of its response. F3's 770 counts, from LEDs at 448 nm and 500 nm, made the 475 nm band read about three times too bright, so on 2026-12-17 it topped the Light page's spectrum under every lamp. The peak figures follow the datasheet's spectral responsivity curves (its Figure 11), read by eye to about 0.01, and take their overall scale from the table. Under one tunable LED lamp the spectrum then led with red at its warmest and with blue at its coolest. Parts differ from it by about −25% to +35%. The real gain also differs from its nominal value by up to about 8%, so treat the estimate as rough. Calibrate each sensor against a reference if you need accurate figures.

The datasheet says to discard saturated results. A reading counts as saturated when ASTATUS flags it or when a channel reaches `full_scale_count()`. Its `basic_counts` and `irradiance_mw_per_m2` are then `None`, and its raw counts remain. Lower the gain or the integration time and read again.

### AS3935

`miasma.sensors.as3935` reads the ScioSense AS3935 lightning sensor on DFRobot's Gravity SEN0290 board, through DFRobot's MicroPython driver. The board's switches set its address to `0x01`, `0x02`, or `0x03`. The wrapper reports lightning with its distance and energy. It also reports disturbers, the man-made pulses that the chip rejects as not lightning, and noise, and it can power the chip down.

ScioSense's [AS3935 datasheet](https://www.sciosense.com/wp-content/uploads/2026/09/SC-003226-DS-1-AS3935-Lightning-Sensor-Datasheet.pdf), revision 1-05 of August 2026, is the reference for this section. Two of its application notes cover interference: AN03, on [setting up the demonstration kit](https://www.sciosense.com/wp-content/uploads/2023/12/AS3935-Application-Note-Demonstration-Kit-Set-up.pdf), and AN04, the [hardware design guide](https://www.sciosense.com/wp-content/uploads/2023/12/AS3935-Application-Note-Hardware-Design-Guide.pdf). DFRobot documents the board in its [wiki](https://wiki.dfrobot.com/sen0290/).

Keep the board away from the Presto. Right up against it, the chip reported about 4.5 disturbers a second. On 2026-12-15 syn moved it away, and the disturbers stopped. Nobody has worked out which part of the Presto set them off, and the fix makes that unnecessary.

| Name                                                                                                      | Kind     | Meaning                                                                                                                                                                                                                                                           |
| --------------------------------------------------------------------------------------------------------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AS3935_ADDRESS`, `AS3935_ADDRESSES`, `SENSOR_NAME`                                                       | constant | `0x03`, the address in DFRobot's examples, the three addresses the switches allow, and `"AS3935"`                                                                                                                                                                 |
| `INTERRUPT_LIGHTNING`, `INTERRUPT_DISTURBER`, `INTERRUPT_NOISE_TOO_HIGH`                                  | constant | `0x08`, `0x04`, and `0x01`, the event codes the datasheet describes                                                                                                                                                                                               |
| `STORM_OVERHEAD_CODE`, `OUT_OF_RANGE_CODE`, `NO_ESTIMATE_CODE`                                            | constant | `0x01`, `0x3F`, and `0x00`, the distance codes that are not kilometres                                                                                                                                                                                            |
| `POLL_INTERVAL_MS`                                                                                        | constant | `600`, the longest gap between polls, which leaves 400 ms of the second that SparkFun's library gives the host                                                                                                                                                    |
| `DEFAULT_TUNING_CAPACITANCE_PF`, `MAX_TUNING_CAPACITANCE_PF`, `TUNING_CAPACITANCE_STEP_PF`                | constant | `96`, `120`, and `8`                                                                                                                                                                                                                                              |
| `MAX_NOISE_FLOOR`, `MAX_WATCHDOG_THRESHOLD`, `MAX_SPIKE_REJECTION`, `MINIMUM_STRIKE_SETTINGS`             | constant | `7`, `15`, `15`, and `(1, 5, 9, 16)`                                                                                                                                                                                                                              |
| `LCO_STARTUP_MS`, `CALIBRATION_DISPLAY_MS`, `CALIBRATION_TIMEOUT_MS`, `CALIBRATION_POLL_MS`               | constant | `2`, `2`, `20`, and `1`, the timing of the oscillator calibration                                                                                                                                                                                                 |
| `distance_km(distance_code)`                                                                              | function | The distance register in kilometres. Returns `0` when the storm is overhead, and `None` when it is out of range or the chip has no estimate yet.                                                                                                                  |
| `strike_energy(low, middle, high)`                                                                        | function | Joins the three energy registers into one 21-bit number                                                                                                                                                                                                           |
| `tuning_capacitance_code(capacitance_pf)`                                                                 | function | The register code for a capacitance. Raises `ValueError` unless the value is a multiple of 8 pF from 0 to 120 pF.                                                                                                                                                 |
| `As3935Event`                                                                                             | class    | `kind` and `lightning`, and for lightning, `distance_code`, `distance_km`, `storm_overhead`, and `energy`                                                                                                                                                         |
| `As3935(route, address=AS3935_ADDRESS, indoor=True, tuning_capacitance_pf=DEFAULT_TUNING_CAPACITANCE_PF)` | class    | Restores the chip's defaults, sets the tuning and the indoor or outdoor gain, and calibrates the oscillators. Raises `ValueError` for an address outside `AS3935_ADDRESSES` or a capacitance that `tuning_capacitance_code()` rejects, before it touches the bus. |
| `As3935.poll()`                                                                                           | method   | Returns the latest `As3935Event`, or `None` if nothing happened since the last poll. Raises `SensorReadError` while the chip sleeps.                                                                                                                              |
| `As3935.storm_distance_km()`                                                                              | method   | The current distance estimate, in the form `distance_km()` returns. Raises `SensorReadError` while the chip sleeps.                                                                                                                                               |
| `As3935.sleep()`, `As3935.wake()`                                                                         | method   | `sleep()` powers the chip down to about 1 µA. `wake()` powers it up and recalibrates it.                                                                                                                                                                          |
| `As3935.set_indoor(indoor)`                                                                               | method   | Chooses the indoor gain, which is the default, or the outdoor gain when `indoor` is False                                                                                                                                                                         |
| `As3935.set_noise_floor(level)`                                                                           | method   | 0 to 7, 2 by default. Raise it when `poll()` reports noise.                                                                                                                                                                                                       |
| `As3935.set_watchdog_threshold(threshold)`, `As3935.set_spike_rejection(rejection)`                       | method   | 0 to 15, 2 by default. Higher values reject more disturbers and miss more distant lightning.                                                                                                                                                                      |
| `As3935.set_minimum_strikes(strikes)`                                                                     | method   | Reports lightning only after 1, 5, 9, or 16 strikes within 15 minutes                                                                                                                                                                                             |
| `As3935.set_disturber_detection(enabled)`                                                                 | method   | Masks disturber events when `enabled` is False, and discards any event that `poll()` has not taken                                                                                                                                                                |
| `As3935.set_tuning_capacitance(capacitance_pf)`                                                           | method   | Changes the antenna's tuning, and recalibrates the oscillators when the chip is awake                                                                                                                                                                             |
| `As3935.clear_statistics()`                                                                               | method   | Clears the strike history behind the distance estimate and the minimum strike count                                                                                                                                                                               |

The chip's interrupt pin (IRQ) is not on the board's Gravity connector, so the application polls. `poll()` reads the interrupt register and returns the event or `None`. The read clears the register as well, which the development Presto confirmed for disturbers, as the end of this section explains. An event does not wait to be read. SparkFun's library gives the host about 1 s to read a lightning event and 1.5 s for a disturber, so poll every `POLL_INTERVAL_MS` or sooner:

```python
from miasma.multiplexer import AS3935_CHANNEL
from miasma.sensors.as3935 import As3935

as3935 = As3935(Route(i2c, multiplexer, AS3935_CHANNEL), indoor=True)

# Every POLL_INTERVAL_MS (600 ms) or sooner, on a pass of the main loop:
event = as3935.poll()
if event is not None and event.lightning:
    record_strike(event.distance_km, event.energy)
```

The datasheet asks the host to wait 2 ms after IRQ rises before it reads the register. A poll cannot see IRQ, so it can land inside those 2 ms, and the datasheet does not say what the register holds then.

The distance is to the head of the storm, not to the strike. The chip estimates it from its recent strikes, and the estimate changes as old strikes expire. The chip marks that change with an IRQ pulse and code 0, which a poll reads the same as a quiet period, so `storm_distance_km()` reads the current estimate on demand. The register holds kilometres, from 5 km to 40 km. Three codes mean something else:

| Code   | Meaning                                             | `distance_km`                  |
| ------ | --------------------------------------------------- | ------------------------------ |
| `0x01` | The storm is overhead                               | `0`, with `storm_overhead` set |
| `0x3F` | Out of range                                        | `None`                         |
| `0x00` | No estimate yet, the power-on value the table omits | `None`                         |

The datasheet calls the strike energy a pure number with no physical meaning, so the wrapper reports the 21-bit value as it is. DFRobot's driver divides it by 16777, which the wrapper does not.

`kind` carries the register's code as it is, and improwis's notes on this chip report the undocumented code `0x2` now and then. An event whose code lacks the lightning bit, such as `0x2`, carries no lightning data. `lightning` tests the lightning bit, so a lightning event flagged alongside noise keeps its distance and energy.

DFRobot's `writeByte()` catches every write error and returns 0, and every other method of the driver but `reset()` ignores that result. So a register write that the chip did not take looks like success, and so does `calRCO()` sent to a missing chip. The wrapper reads back every register it writes and raises when the value did not stick. A direct command, such as PRESET_DEFAULT or CALIB_RCO, has no read-back, so the wrapper checks the driver's return value instead. `I2C.scan()` never finds the board, so the PRESET_DEFAULT that construction sends is also the presence check. The wrapper never calls the driver's setters, which never check that a write took effect, and four of which print. Nor does it call `getStrikeEnergyRaw()` or `powerUp()`.

The datasheet requires a calibration of the chip's two internal oscillators after power-up and after every power-down. `wake()` waits 2 ms for the antenna's oscillator (LCO) to start, sends CALIB_RCO, and shows an oscillator on the IRQ pin for 2 ms. It then polls registers `0x3A` and `0x3B` until both DONE bits rise. It raises if either failure bit, NOK, rises or 20 ms pass first, so `wake()` blocks for 4 ms to about 24 ms, and construction for 3 ms more. DFRobot's `powerUp()` skips the 2 ms wait for the LCO.

The datasheet revisions name different oscillators for the calibration to show. The 2012 austriamicrosystems revision, DFRobot, and flashbee show the timer oscillator (TRCO). ams's v5, ScioSense's 1-05, and SparkFun show the system oscillator (SRCO), and so does the wrapper.

The calibration depends on the antenna's tuning, which only an oscilloscope on the IRQ pin can measure. The wrapper uses 96 pF, as four of DFRobot's five examples do. DFRobot's MicroPython example uses 120 pF.

The development Presto settled two questions on 2026-12-14. The rp2 port reaches the board at `0x03`, an address that I2C reserves, and both DONE bits rise when the calibration shows the SRCO. On 2026-12-15 it showed that reading the interrupt register clears a disturber event, as muman.ch and BiffoBear's CircuitPython driver report. A second read 3 ms after one that returned a disturber came back empty 69 times in 70. Two questions remain:

- whether a read clears a lightning event in the same way, which needs a strike to test;
- how long an unread event stays in the register.

#### Strikes with no storm

On 2026-12-16 the live readout counted 7 strikes while [Blitzortung's map](https://www.blitzortung.org/) showed no lightning. The last one read overhead, with an energy of 427882, and none came straight after start-up. The board sat within a metre of a laptop, monitors, a touchpad, and a keyboard.

The datasheet allows for this. Its validation turns most man-made pulses into disturbers, but some get through. It describes the minimum-strikes setting as one that "eliminates false triggers by man-made disturbers that may pass the validation algorithm". AN03 warns that "some disturbers like cell phones create noise that can actually trigger lightning events", and the datasheet's list of noise sources to avoid includes inductor-based DC-DC converters and phone and smartwatch displays. The energy argues against a misread register, since a bus that reads all ones gives 2097151, though a corrupt read need not be all ones.

The antenna's tuning may make it worse. The datasheet asks for the antenna to be tuned "with an accuracy of ±3.5% to optimize the performance of the signal validation". The wrapper's 96 pF comes from DFRobot's examples, and nobody has measured this board.

Since that day the readout logs every event as it reads it, as "Live readout" shows, so a log shows when each strike came and whether they came together.

The chip has three settings that trade sensitivity for fewer false strikes, and the wrapper has a method for each.

| Setting            | Method                     | Values             | Effect, according to the datasheet                                                                                                                                                                                                                               |
| ------------------ | -------------------------- | ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| minimum strikes    | `set_minimum_strikes()`    | 1, 5, 9, or 16     | The chip holds back the lightning interrupt until that many strikes have come within 15 minutes, then reports each strike as usual. It stops false strikes that come alone, not a source that sends them in bursts. Miasma leaves it at the chip's default of 1. |
| spike rejection    | `set_spike_rejection()`    | 0 to 15, default 2 | "Larger values … correspond to more robust disturber rejection, yet with the drawback of a decrease in detection efficiency"                                                                                                                                     |
| watchdog threshold | `set_watchdog_threshold()` | 0 to 15, default 2 | A higher threshold makes the chip "more robust against disturbers", and "less sensitive for weaker signals from far away lightning events"                                                                                                                       |

Leave the gain on indoor while the board is indoors. The datasheet calls it "of paramount importance that the gain is set according to the surrounding environment". syn has not chosen any of these changes.

#### Options for a noisy room

The searches of 2026-12-16 found no other lightning sensor chip. ScioSense calls the AS3935 the first, and every hobby board and weather-station sensor that the searches found either names it or matches its specification. A different board therefore keeps the same weakness. The chip's settings and a well-tuned antenna help it reject more of that interference. Beyond those, a detector resists the interference of a room full of electronics in one of three ways: its antenna sits somewhere quieter, a network of distant sensors confirms each strike, or it measures something else.

| Option                                     | Chip                              | Why the lab's interference troubles it less                                                                        | Fit with Miasma                                                  |
| ------------------------------------------ | --------------------------------- | ------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------- |
| The settings in "Strikes with no storm"    | the AS3935 already fitted         | fewer pulses pass validation, at a cost in sensitivity                                                             | register writes that the wrapper already makes                   |
| A factory-tuned board                      | AS3935                            | the antenna is tuned within the datasheet's ±3.5%, so validation works as designed                                 | I2C on channel 7, with a Qwiic cable in place of the Gravity one |
| A differential I2C link                    | the AS3935 already fitted         | the antenna can sit up to 30 m away from the lab                                                                   | no new code or address, but a power budget to settle             |
| An outdoor weather-station sensor          | AS3935, or a chip that matches it | it sits outdoors on its own battery                                                                                | needs Wi-Fi, which Miasma does not use yet                       |
| Strikes from Xweather's network            | none on the Presto                | a network locates a strike from several distant sensors, so a pulse that only Miasma's antenna hears never appears | needs Wi-Fi, an API key, and the Presto's location               |
| The Met Office's or Blitzortung.org's data | none on the Presto                | the same as Xweather                                                                                               | paid, or forbidden for this use                                  |
| Boltek's detectors                         | Boltek's own                      | a direction finder, or a field mill that senses the charge before the first strike                                 | no I2C, and their own power supplies                             |

[Playing With Fusion](https://www.playingwithfusion.com/files/sen39003_datasheet_r01.pdf) tunes each of its SEN-39003 boards before shipping and writes the capacitance on the label, which no other supplier that the searches found does. It was in stock on 2026-12-16. The board has two Qwiic connectors, so it replaces the Qwiic-to-Gravity cable as well as the SEN0290. Its datasheet promises I2C "with no modifications", while its product page says that SPI is "configured by default" and I2C needs "minor changes", and nobody has checked its addresses against the bill of materials.

To tune the SEN0290 instead, put an oscilloscope on its IRQ pin while the chip shows its antenna's oscillator there. DFRobot's example divides that oscillator by 16 and asks for 500/16 kHz ± 3.5%. Playing With Fusion also sells a lightning sensor tester, which could settle whether a read clears a lightning event without waiting for a storm. Nobody has checked whether it works with the SEN0290.

SparkFun's [QwiicBus EndPoint](https://www.sparkfun.com/sparkfun-qwiicbus-endpoint.html) boards carry the bus over Ethernet cable as differential pairs, through NXP's PCA9615, which NXP designed for "rugged high noise environments". Two of them go on channel 7's cable, so the AS3935 keeps its channel and its address. SparkFun recommends up to 100 feet. NXP's [datasheet](https://www.nxp.com/docs/en/data-sheet/PCA9615.pdf) rates 3 m at 1 MHz and longer at lower speeds, and Miasma's bus runs at 50 kHz. A longer plain Qw/ST cable stretches the single-ended bus that has already stuck and adds capacitance and more wire for interference to reach. The PCA9615 needs care in three places.

- A PCA9615 that drives the cable low on both channels draws 70 mA typical and 91 mA at most, by NXP's figures at 5.5 V. The boards' jumpers, as shipped, take that from the 3.3 V rail that "Power" already finds tight.
- The cable side needs at least 3.0 V. Under an overload, a regulator near its minimum current limit lets the rail fall to about 2.97 V, as "Power" explains. NXP recommends 5 V for that side, and the boards can take a supply of their own there.
- The single-ended side drives low to between 0.47 V and 0.6 V, an offset that stops two buffers from holding each other low. Nobody has tried that level with the PCA9548, the bus guard's pin readings, or the SEN0290.

Ecowitt's WH57 is an outdoor sensor that runs on two AA batteries and reaches the house by radio every 79 seconds. Ecowitt's gateways answer `get_livedata_info` on the local network over HTTP with no authentication, as [Ecowitt's API documentation](https://doc.ecowitt.net/gw-http-api/live-data) describes. Its lightning entry holds the distance and time of the last strike and a count, without energy or disturbers, and Ecowitt asks for one request a minute at most.

The sources disagree about the gateways that work with the WH57. The [WH57 manual](https://oss.ecowitt.net/uploads/20260605/WH57Manual.pdf) lists the GW1200, GW3000, WS6210, and GW3010, the API documentation covers the GW1100, GW2000, and GW3000, and Ecowitt's shop page names more. Only the GW3000 appears in both documents. Neither document names the WH57's chip, though its 40 km range matches the AS3935's, and Ecowitt's shop page blames some of its false strikes on lithium batteries.

A WeatherFlow Tempest's hub broadcasts each strike on the local network, as UDP on port 50222, in an `evt_strike` message with the time, the distance, and the energy. Its [UDP reference](https://apidocs.tempestwx.com/reference/tempest-udp-broadcast) asks other software to use WeatherFlow's cloud API first and the broadcast only as a backup. WeatherFlow's FAQ lists motors, microwave ovens, computer monitors, speakers, and motion detectors as sources of false strikes. Its crowdfunding page named the AS3935 in the AIR, the Tempest's predecessor. Users on its forum report that the cloud drops strikes from the broadcast that its other data does not confirm.

Seeed's SenseCAP S-Lightning-01A is an outdoor sensor that speaks Modbus over RS-485, so it needs a bridge to reach Miasma. Its energy scale, 0 to 2097151, is the AS3935's.

Xweather, Vaisala's weather API, serves strikes from Vaisala's network through its [lightning endpoint](https://www.xweather.com/docs/weather-api/endpoints/lightning), up to 1000 strikes from the past 5 minutes within 100 km. Its free Developer tier gives 15,000 accesses a month and is for non-commercial use only. A lightning query counts as 10 accesses, so the tier allows 1,500 queries a month, about one every 29 minutes, against a 5-minute window. It suits a check on each strike that the AS3935 reports, not a continuous feed.

Xweather's pages disagree on the limits. The product page offers "full access to every endpoint", while the [terms of use](https://www.xweather.com/terms-of-use) limit "premium lightning endpoints" on developer trials to 20 locations and the current hour. Nobody has asked Xweather which applies. Each query sends the Presto's location to Vaisala, and the API key belongs in `secrets.py`. The firmware's `requests` does not check certificates, as "What the design has to survive" explains, so anyone who can intercept the connection can read the key. Nobody has timed a fetch against `RUN_BUDGET_MS`.

The Met Office retired DataPoint, and with it a lightning imagery API, on 2025-12-01. According to its [retirement FAQ](https://www.metoffice.gov.uk/services/data/datapoint/datapoint-retirement-faqs), lightning data now comes from its Data Provisioning Team for a charge.

Blitzortung.org's [terms](https://www.limaps.org/terms-of-conditions.html) forbid its data "for storm warning systems" and allow its raw data only to the people who run its stations and to projects it approves. A station is a kit with a GPS receiver, two antennas, and a wired internet connection, and Blitzortung's [FAQ](https://docs.lightningmaps.org/faq/) asks for an antenna "as far away from electronic devices and power lines as possible", so it needs the quiet site that the AS3935 lacks.

Boltek's LD-350 finds a strike's direction from its magnetic field and reports over USB. Its EFM-100 field mill measures the electric field that builds under a storm before its first strike, from a mast outdoors, over RS-232 or RS-485. Neither speaks I2C, and both need their own supply.

The datasheet adds one idea that needs no hardware: "In consumer weather stations power can be saved and false triggers avoided by powering down the AS3935 based on humidity and pressure information." The BME690 and ICP-10125 measure both, though indoors the humidity follows the room more than the weather.

We recommend trying these in order. First, read a night's log from a quiet lab. If the false strikes still come one at a time, raise the minimum strikes. Keep the board as far from electronics as its cable allows, since its eventual home may be quiet enough already. If false strikes continue there, a factory-tuned board can take the SEN0290's place on channel 7.

A check against Xweather is the only free option here that local interference cannot fool, and it waits on Wi-Fi. The differential link suits a Presto that has to stay in a noisy room, once its power is settled.

syn has chosen none of these. Nothing in this subsection is fitted, and Miasma has no code for any of it.

### DS3231

`miasma.sensors.ds3231` reads the DS3231 real-time clock on Adafruit's STEMMA QT board at `0x68`, through Peter Hinch's `ds3231_gen` driver. A CR1220 coin cell keeps it counting while the Presto is off. The wrapper reads and sets the time, copies it to and from the Presto's own clock, and reads the chip's temperature.

| Name                                                             | Kind     | Meaning                                                                                                                                                                                                                                                       |
| ---------------------------------------------------------------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DS3231_ADDRESS`, `SENSOR_NAME`                                  | constant | `0x68`, and `"DS3231"`                                                                                                                                                                                                                                        |
| `MIN_YEAR`, `MAX_YEAR`                                           | constant | `2000` and `2099`, the years that the two-digit years register can hold                                                                                                                                                                                       |
| `TEMPERATURE_RESOLUTION_CELSIUS`, `TEMPERATURE_ACCURACY_CELSIUS` | constant | `0.25` and `3`                                                                                                                                                                                                                                                |
| `TEMPERATURE_CONVERSION_INTERVAL_S`                              | constant | `64`, how often the chip measures its temperature                                                                                                                                                                                                             |
| `to_bcd(value)`                                                  | function | Packs 0 to 99 into binary-coded decimal (BCD), the format of the time registers                                                                                                                                                                               |
| `is_leap_year(year)`, `days_in_month(year, month)`               | function | The Gregorian calendar's rules                                                                                                                                                                                                                                |
| `day_of_year(year, month, day)`, `day_of_week(year, month, day)` | function | The day of the year from 1, and the weekday from 0 on Monday, as `time.localtime()` numbers them                                                                                                                                                              |
| `Ds3231(route)`                                                  | class    | Raises `SensorNotFoundError` when nothing answers at `0x68`                                                                                                                                                                                                   |
| `Ds3231.read_time()`                                             | method   | Returns the time as `time.localtime()` does, or `None` if the oscillator has stopped since the clock was last set                                                                                                                                             |
| `Ds3231.set_time(datetime_tuple)`                                | method   | Sets the clock from `(year, month, day, hour, minute, second)` and clears the oscillator stop flag. Accepts a `time.localtime()` tuple. Raises `ValueError` for a time the clock cannot hold, such as a year outside 2000 to 2099, before it touches the bus. |
| `Ds3231.temperature_celsius()`                                   | method   | The chip's temperature, as of its last conversion                                                                                                                                                                                                             |
| `Ds3231.restore_system_clock()`                                  | method   | Sets the Presto's clock from the DS3231 and returns True, or returns False while the oscillator stop flag is set. Raises `SensorReadError`, as `read_time()` does, if the bus fails or the clock holds an impossible time or runs in 12-hour mode.            |
| `Ds3231.save_system_clock()`                                     | method   | Sets the DS3231 from the Presto's clock                                                                                                                                                                                                                       |
| `Ds3231.set_32khz_output(enabled)`                               | method   | Turns the 32 kHz output pin on or off                                                                                                                                                                                                                         |

At start-up, before the network is up, copy the DS3231's time to the Presto. Miasma does that now: the DS3231's row in the live readout calls `restore_system_clock()` every time it builds the sensor, and then tells the monitor, as "Conditions and history" describes. Once `ntptime` has set the Presto's clock, copy it back:

```python
import ntptime

from miasma.multiplexer import DS3231_CHANNEL
from miasma.sensors.ds3231 import Ds3231

clock = Ds3231(Route(i2c, multiplexer, DS3231_CHANNEL))
clock.restore_system_clock()

# Later, once Wi-Fi is up:
ntptime.settime()
clock.save_system_clock()
```

Call `save_system_clock()` only after something has set the Presto's clock. The rp2 port starts that clock at 2021-01-01 after power-up or a hard reset, and saving it then replaces a good time with that date. `ntptime` sets the clock to UTC, so the DS3231 keeps UTC too.

TODO: set the clock over the Network Time Protocol. Miasma joins Wi-Fi now, as "Network" describes, but nothing calls `ntptime.settime()` or `save_system_clock()` yet. The restore at start-up is done. `ntptime.settime()` waits up to 1 s for its answer, longer than the loop allows, and on 2026-12-17 three calls in a row timed out on syn's network, so network time needs a stepped request of its own, as "Network" describes for HTTPS. Without it, a Presto whose DS3231 is missing or has lost its time never sets its clock, and so never makes an HTTPS request. Until then, `just set-clock` sets the DS3231 by hand, and nothing corrects its drift. The datasheet puts that at ±2 ppm between 0 °C and 40 °C, or about a minute a year.

The update check in "Over-the-air updates" needs network time too, so the TODO above is the first step of that design.

Hinch's driver reads and decodes the time well, so the wrapper uses it for the time, the presence check, and the temperature. The driver leaves four gaps, which the wrapper fills:

- The chip sets its oscillator stop flag at its first power-up and whenever its oscillator stops, such as when both the supply and the coin cell fail. The time means nothing until the clock is set again. The driver never reads the flag, so it returns that time as if it were good. `read_time()` returns `None` instead, and `set_time()` clears the flag and raises `SensorReadError` if the flag stays set.
- The driver's `set_time()` writes the seven time registers in seven transfers, so a bus failure part-way leaves a half-written time that looks valid. The wrapper writes all seven in one transfer.
- The driver decodes whatever the registers hold. The wrapper checks every field, and raises `SensorReadError` for an impossible date, or for a clock that another tool left in 12-hour mode. `set_time()` always writes 24-hour mode.
- The chip leaves the meaning of its day-of-week register to whoever set it. The wrapper works out the weekday and the day of the year from the date, and writes 1 for Monday, as Hinch's driver does.

Writing the seconds register restarts the chip's count to the next second, as the datasheet says, with one exception that the datasheet leaves out. On 2026-12-14 a write that landed on one of the chip's own ticks left that tick in place, and the clock ended up a second ahead. `just set-clock` writes twice to avoid that. `save_system_clock()` writes whole seconds at whatever point in the second it runs, so it can leave the clock up to a second behind anyway.

The temperature comes from the sensor the chip uses to correct its crystal. It has 0.25 °C steps but is accurate only to ±3 °C, so it is no substitute for the BME690.

The DS3231 has no sleep mode, because it has to keep counting. It draws up to 110 µA from the bus supply while idle, and about 1 µA to 3 µA from the coin cell while the Presto is off. Its only power setting is the 32 kHz output, which is on at power-up. The Presto does not use it, and turning it off saves a little current.

### LSM6DSOX

`miasma.sensors.lsm6dsox` reads the LSM6DSOX accelerometer and gyroscope from STMicroelectronics (ST) on Adafruit's 9-DoF board, through micropython-lib's `lsm6dsox` driver. The chip shares `IMU_CHANNEL` with the LIS3MDL, and answers at `0x6A`, or at `0x6B` with the board's address pin pulled high.

| Name                                                                                                           | Kind      | Meaning                                                                                                                                                                     |
| -------------------------------------------------------------------------------------------------------------- | --------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `LSM6DSOX_ADDRESS`, `LSM6DSOX_ADDRESSES`, `SENSOR_NAME`                                                        | constant  | `0x6A`, `(0x6A, 0x6B)`, and `"LSM6DSOX"`                                                                                                                                    |
| `ACCELERATION_RANGES_G`, `ROTATION_RANGES_DPS`                                                                 | constant  | `(2, 4, 8, 16)` and `(250, 500, 1000, 2000)`, the full scales                                                                                                               |
| `DATA_RATES_HZ`                                                                                                | constant  | `(12.5, 26, 52, 104, 208, 416, 833)`, for both sensors                                                                                                                      |
| `DEFAULT_ACCELERATION_RANGE_G`, `DEFAULT_ROTATION_RANGE_DPS`, `DEFAULT_DATA_RATE_HZ`                           | constant  | `4`, `2000`, and `104`                                                                                                                                                      |
| `ACCELERATION_SENSITIVITY_MG`, `ROTATION_SENSITIVITY_MDPS`                                                     | constant  | ST's sensitivity at each full scale, in milli-g or millidegrees per second per count                                                                                        |
| `STANDARD_GRAVITY_M_PER_S2`                                                                                    | constant  | `9.80665`                                                                                                                                                                   |
| `TEMPERATURE_COUNTS_PER_CELSIUS`, `TEMPERATURE_ZERO_CELSIUS`, `TEMPERATURE_OFFSET_CELSIUS`                     | constant  | `256` counts per degree, `25` °C at zero counts, and an offset of up to `15` °C                                                                                             |
| `GYROSCOPE_TURN_ON_MS`, `SETTLING_SAMPLES`                                                                     | constant  | `70` and `3`, the parts of `settling_time_ms()`                                                                                                                             |
| `acceleration_m_per_s2(counts, range_g)`                                                                       | function  | Converts an accelerometer count to m/s²                                                                                                                                     |
| `rotation_dps(counts, range_dps)`                                                                              | function  | Converts a gyroscope count to degrees per second                                                                                                                            |
| `temperature_celsius(counts)`                                                                                  | function  | Converts a temperature count to °C                                                                                                                                          |
| `settling_time_ms(data_rate_hz)`                                                                               | function  | The time from power-down to settled data, 99 ms at 104 Hz                                                                                                                   |
| `Lsm6dsoxReading`                                                                                              | class     | `acceleration_m_per_s2` and `rotation_dps`, each `(x, y, z)`, and `temperature_celsius`                                                                                     |
| `Lsm6dsox(route, address=LSM6DSOX_ADDRESS, acceleration_range_g=4, rotation_range_dps=2000, data_rate_hz=104)` | class     | Resets the chip, writes the configuration, and waits `settling_time_ms()`. Raises `ValueError` for a setting that the constants above leave out, before it touches the bus. |
| `Lsm6dsox.address`, `.acceleration_range_g`, `.rotation_range_dps`, `.data_rate_hz`                            | attribute | The address and settings that construction checked. Changing one does not reconfigure the chip.                                                                             |
| `Lsm6dsox.read()`                                                                                              | method    | Returns an `Lsm6dsoxReading` from one transfer. Raises `SensorReadError` while the chip sleeps, or once it has lost its settings.                                           |
| `Lsm6dsox.sleep()`                                                                                             | method    | Powers both sensors down, to about 3 µA                                                                                                                                     |
| `Lsm6dsox.wake()`                                                                                              | method    | Writes the whole configuration again and waits `settling_time_ms()`                                                                                                         |

```python
from miasma.console import log
from miasma.multiplexer import IMU_CHANNEL
from miasma.sensors.lsm6dsox import Lsm6dsox

imu_route = Route(i2c, multiplexer, IMU_CHANNEL)
accelerometer_gyroscope = Lsm6dsox(imu_route)
reading = accelerometer_gyroscope.read()
log(f"{reading.acceleration_m_per_s2} {reading.rotation_dps}")
accelerometer_gyroscope.sleep()
```

The wrapper uses the driver for its identity check and its soft reset. It writes the configuration and reads the data through the chip's registers because the driver gets these wrong or leaves them out:

- The driver turns gyroscope counts into degrees per second by dividing by 32768 / full scale. ST gives 70 mdps per count at ±2000 dps, in the same ratio at every range, so the driver's rotation reads 12.8% low. The wrapper uses ST's figures for both sensors. For the accelerometer, the driver's figure is within 0.06% of ST's.
- The driver's rate keys 1.6, 3.33, and 6.66 select 1.66 kHz, 3.33 kHz, and 6.66 kHz, and its key 888 selects 833 Hz. The wrapper takes the rates in `DATA_RATES_HZ` and writes their codes itself.
- The driver leaves block data update off. That setting holds each output's two bytes together until both have been read, so without it a read can take the low byte of one sample and the high byte of the next. ST recommends it for reads that do not wait for the data-ready flags (AN5272, section 4.4), so the wrapper turns it on.
- The driver returns as soon as it turns the sensors on. AN5272 gives the gyroscope 70 ms to start from power-down and then up to three samples to discard, so the wrapper waits `settling_time_ms()` after construction and after `wake()`. The accelerometer settles sooner.
- The driver cannot sleep the chip or read its temperature.

Each `read()` first compares the three control registers with the configuration that the wrapper wrote. A board that lost power, as when someone unplugs it and plugs it back in, starts again powered down with its default settings. `read()` then raises `SensorReadError` until `wake()` writes the configuration again, instead of returning data from a chip that has stopped measuring.

The temperature comes from the chip's own sensor, which can be off by up to ±15 °C (DS12814, Table 4). It shows changes, not the room's temperature. It arrives in the same transfer as the motion data, so it costs nothing to read.

The chip draws about 0.55 mA with both sensors on in high-performance mode, which the driver and the wrapper leave selected. `sleep()` cuts that to about 3 µA.

### LIS3MDL

`miasma.sensors.lis3mdl` reads the LIS3MDL magnetometer from ST on Adafruit's 9-DoF board, through jposada202020's `micropython_lis3mdl` driver. The chip shares `IMU_CHANNEL` with the LSM6DSOX, and answers at `0x1C`, or at `0x1E` with the board's address pin pulled high.

| Name                                                     | Kind      | Meaning                                                                                                                                                                                                                                                                                                |
| -------------------------------------------------------- | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `LIS3MDL_ADDRESS`, `LIS3MDL_ADDRESSES`, `SENSOR_NAME`    | constant  | `0x1C`, `(0x1C, 0x1E)`, and `"LIS3MDL"`                                                                                                                                                                                                                                                                |
| `FIELD_RANGES_GAUSS`, `DEFAULT_FIELD_RANGE_GAUSS`        | constant  | `(4, 8, 12, 16)`, the full scales, and `4`                                                                                                                                                                                                                                                             |
| `COUNTS_PER_GAUSS`                                       | constant  | ST's sensitivity in counts per gauss, `6842` at ±4 gauss down to `1711` at ±16 gauss                                                                                                                                                                                                                   |
| `MICROTESLA_PER_GAUSS`                                   | constant  | `100`                                                                                                                                                                                                                                                                                                  |
| `DATA_RATE_HZ`, `SAMPLE_PERIOD_MS`                       | constant  | `10` and `100`, the fixed sample rate                                                                                                                                                                                                                                                                  |
| `TURN_ON_MS`                                             | constant  | `7`, how long ultra-high-performance mode takes to deliver its first sample after the start command                                                                                                                                                                                                    |
| `CONVERSION_MS`                                          | constant  | `7`, the length of one conversion in ultra-high-performance mode. Every other mode takes less.                                                                                                                                                                                                         |
| `SAMPLE_TIMEOUT_MS`                                      | constant  | `207`, the longest the wrapper waits for a sample                                                                                                                                                                                                                                                      |
| `field_microtesla(counts, range_gauss)`                  | function  | Converts a magnetometer count to µT                                                                                                                                                                                                                                                                    |
| `Lis3mdlReading`                                         | class     | `field_microtesla`, as `(x, y, z)`                                                                                                                                                                                                                                                                     |
| `Lis3mdl(route, address=LIS3MDL_ADDRESS, range_gauss=4)` | class     | Writes the configuration and waits for the first sample, about 14 ms. Raises `ValueError` for an address or range that the constants above leave out, before it touches the bus.                                                                                                                       |
| `Lis3mdl.address`, `.range_gauss`                        | attribute | The address and full scale that construction checked. Changing one does not reconfigure the chip.                                                                                                                                                                                                      |
| `Lis3mdl.read()`                                         | method    | Returns a sample that no read has returned, as an `Lis3mdlReading`. When none has arrived, it waits for the next, which a converting chip delivers within 100 ms. Raises `SensorReadError` while the chip sleeps, once it has lost its settings, or when no sample arrives within `SAMPLE_TIMEOUT_MS`. |
| `Lis3mdl.sleep()`                                        | method    | Powers the chip down, to about 1 µA                                                                                                                                                                                                                                                                    |
| `Lis3mdl.wake()`                                         | method    | Writes the whole configuration again and waits for the first sample                                                                                                                                                                                                                                    |

```python
from miasma.console import log
from miasma.multiplexer import IMU_CHANNEL
from miasma.sensors.lis3mdl import Lis3mdl

imu_route = Route(i2c, multiplexer, IMU_CHANNEL)
magnetometer = Lis3mdl(imu_route)
log(f"{magnetometer.read().field_microtesla}")
magnetometer.sleep()
```

The wrapper uses the driver for its identity check. It writes the configuration and reads the data through the chip's registers because the driver gets these wrong:

- The driver reads the six output bytes from register `0x28`. The datasheet promises that the LIS3MDL steps through its registers in one transfer only when bit 7 of the register address is set (DS9463, section 5.1.1). The chip on the development Presto steps through them without it as well, so the driver's read works there, but the wrapper reads from `0xA8`, as the datasheet asks.
- The driver's data rate setter writes one 6-bit field that spans the operating mode, the rate, and the fast-rate bit, so every rate up to 80 Hz also puts the X and Y axes in low-power mode. Its names for the fast rates are mirrored: `RATE_1000_HZ` selects 155 Hz, `RATE_155_HZ` selects 1000 Hz, and `RATE_300_HZ` and `RATE_560_HZ` swap places. Its data rate getter calls the power-on 10 Hz `RATE_155_HZ` and raises `IndexError` in any mode but low-power.
- The driver's operation mode getter raises `IndexError` while the chip is powered down, which is its state at power-on.
- The driver's `reset()` keeps the scale factor from before the reset, so after a reset from any range but ±4 gauss, its `magnetic` scales by the wrong sensitivity.
- The driver leaves block data update off, so a read can take an axis's low byte from one sample and its high byte from the next. It also never waits for a new sample.

The wrapper runs the chip continuously at 10 Hz in ultra-high-performance mode, its lowest-noise mode, on all three axes. ST quotes 270 µA for that mode at 20 Hz (DS9463, Table 4), and 10 Hz runs half as many conversions. `sleep()` cuts the current to about 1 µA.

`read()` never returns a sample twice. When a sample has arrived since the last read, `read()` returns it at once. Otherwise, it waits for the next one, which arrives within `SAMPLE_PERIOD_MS` while the chip converts, and gives up after `SAMPLE_TIMEOUT_MS`. It reads the sample as soon as the chip flags it, which leaves the transfer 100 ms before the sample after.

The wrapper turns block data update on, which keeps each axis's two bytes together. A sample that lands during a transfer can still give it X and Y from one sample and Z from the next (AN4602, section 3.2.3). Only a read that finds a sample waiting runs that risk. Its transfer of 9 bytes takes about 2 ms at 50 kHz, so about 1 in 50 such reads overlaps a new sample, and its axes then come from samples 100 ms apart.

Building the driver starts the chip at its power-on settings. Construction and `wake()` first power the chip down and wait out any conversion under way. They write the whole configuration and read the output once, which clears the data-ready flag, then start the chip and wait for its first sample. A `read()` straight after construction or `wake()` therefore returns a sample at the new settings without waiting.

Each `read()` first compares the five control registers with the configuration. A board that lost power starts again powered down with its default settings, so `read()` then raises `SensorReadError` until `wake()` writes the configuration again, instead of waiting for a sample that never comes.

The field is along the chip's axes, and it includes the offsets that the board and its surroundings add. A compass heading needs calibration for those offsets, and the LSM6DSOX's accelerometer to correct for a board that is not level. The wrapper leaves both to the application. It also leaves the chip's temperature sensor off because the LSM6DSOX reports its own temperature with every sample.

### PMSA003I

`miasma.sensors.pmsa003i` reads the Plantower PMSA003I at `0x12`. It ports Adafruit's CircuitPython driver, `adafruit_pm25` from [Adafruit_CircuitPython_PM25](https://github.com/adafruit/Adafruit_CircuitPython_PM25) at commit `c9050a6fc9c94913af2db2ccc12331f065bc5be9`, and carries that driver's MIT licence notice. The sensor takes no commands. It measures all the time, and a plain 32-byte read returns its latest frame, which section 3.1 of Plantower's [data manual](https://cdn-shop.adafruit.com/product-files/4505/4505_PMSA003I_series_data_manual_English_V2.6.pdf) (V2.6) calls a continuous read. The wrapper never writes to the sensor.

| Name                                                                                                                                                                  | Kind      | Meaning                                                                                                                                                                                                                                                     |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PMSA003I_ADDRESS`, `SENSOR_NAME`                                                                                                                                     | constant  | `0x12`, and `"PMSA003I"`                                                                                                                                                                                                                                    |
| `FRAME_LENGTH`                                                                                                                                                        | constant  | `32`, the bytes in a frame                                                                                                                                                                                                                                  |
| `START_CHARACTERS`, `FRAME_LENGTH_OFFSET`, `FRAME_DATA_LENGTH`, `DATA_OFFSET`, `DATA_WORD_COUNT`, `CHECK_CODE_OFFSET`                                                 | constant  | The frame's layout: `b"BM"` first, the frame length at byte `2`, which holds `28`, `13` data words from byte `4`, and the check code at byte `30`                                                                                                           |
| `WARM_UP_MS`                                                                                                                                                          | constant  | `30000`. The data manual asks for 30 s after the sensor wakes before its readings are stable, while its fan spins up.                                                                                                                                       |
| `ATTEMPTS`, `ATTEMPT_GAP_MS`                                                                                                                                          | constant  | `3` and `30`, the most reads that one reading may take and the milliseconds between them                                                                                                                                                                    |
| `READING_ACTION`, `TORN_FRAME`, `NO_ANSWER`                                                                                                                           | constant  | `"reading a frame"`, the action that a read's errors and bus reports name, and `"torn frame"` and `"no answer"`, the two failures that another attempt can cure                                                                                             |
| `frame_check_code(frame)`                                                                                                                                             | function  | The 16-bit sum of the frame's first 30 bytes, which its last two bytes should hold                                                                                                                                                                          |
| `frame_is_whole(frame)`                                                                                                                                               | function  | Whether a frame has 32 bytes, the start characters `BM`, a frame length of 28, and a check code that matches                                                                                                                                                |
| `decode_frame(frame)`                                                                                                                                                 | function  | Returns a `Pmsa003iReading`. Raises `ValueError` for a frame that is not whole, so a torn frame can never be read as data.                                                                                                                                  |
| `Pmsa003iReading`                                                                                                                                                     | class     | `pm1_0_ug_per_m3`, `pm2_5_ug_per_m3`, and `pm10_ug_per_m3`; the same three under the CF=1 calibration, as `pm1_0_cf1_ug_per_m3` and so on; six `particles_over_` counts; `version` and `error_code`                                                         |
| `Pmsa003iDiagnostics(report=log)`                                                                                                                                     | class     | Counts and logs the failed attempts of every wrapper that shares it                                                                                                                                                                                         |
| `Pmsa003iDiagnostics.torn_frames`, `.no_answers`, `.recovered_reads`, `.latest`                                                                                       | attribute | Failed attempts of each kind, reads that got a good frame after a failed attempt, and the last good reading                                                                                                                                                 |
| `Pmsa003iDiagnostics.take_summary()`                                                                                                                                  | method    | One line for the live readout's heartbeat, with the slowest read since the last call                                                                                                                                                                        |
| `Pmsa003iDiagnostics.note_transfer(duration_us)`, `.note_failed_attempt(route, failure, details, attempt_number)`, `.note_good_frame(route, reading, attempt_number)` | method    | What `Pmsa003i` calls after each read that reaches the end of its 32 bytes, torn or not, after each failed attempt, and after each good frame. `failure` is `TORN_FRAME` or `NO_ANSWER`.                                                                    |
| `Pmsa003i(route, diagnostics=None)`                                                                                                                                   | class     | Reads one good frame, with the same attempts as `read()`. Raises `SensorNotFoundError` when no attempt gets one, and at once on a timeout, a stuck bus, or a failed multiplexer. Without `diagnostics`, it keeps its own, which logs to the serial console. |
| `Pmsa003i.read()`                                                                                                                                                     | method    | Returns a `Pmsa003iReading` in 6.3 ms at 50 kHz. Raises `SensorReadError` when every attempt fails, which takes about 80 ms, and at once on a timeout, a stuck bus, or a failed multiplexer.                                                                |

A frame holds thirteen 16-bit data words, high byte first, after the start characters and the frame length. Its last two bytes hold the check code.

| Data word | Meaning                                                                                               |
| --------- | ----------------------------------------------------------------------------------------------------- |
| 1 to 3    | PM1.0, PM2.5, and PM10 in µg/m³ under the CF=1 "standard particle" calibration                        |
| 4 to 6    | PM1.0, PM2.5, and PM10 in µg/m³ "under atmospheric environment"                                       |
| 7 to 12   | The number of particles larger than 0.3, 0.5, 1.0, 2.5, 5.0, and 10 µm in 0.1 L of air                |
| 13        | A version in the high byte and an error code in the low one, which the data manual leaves unexplained |

For room air, use the fields without `cf1`. The data manual says that CF=1 "should be used in the factory environment".

The sensor refreshes its frame every 2.3 s in steady air, and every 200 to 800 ms while the concentration changes fast. A read between refreshes returns the last frame again, so reads need no gap between them. In ten pairs of reads with no gap, both reads of each pair returned the same whole frame. Its readings need `WARM_UP_MS` to settle after it wakes. Here that means after it powers up, because the wrapper never puts it to sleep.

The development Presto read the sensor on 2026-12-15 through `machine.I2C` at 100 kHz, in clean indoor air:

- Every read started at the frame's first byte, even straight after a 1-, 2-, 5-, 16-, or 31-byte read. So a plain read never falls out of step with the frame, and the wrapper needs no write to set a register.
- The 76 whole 32-byte reads that the test timed took 3.205 to 3.219 ms, so the sensor stretched the clock in none of them, and `machine.I2C`'s 50 ms timeout has room.
- Some reads came back torn. Partway through, the rest of the frame read `0xff`, and sometimes the byte before that came back garbled. One read in 40 tore with 250 ms between reads, and 7 in 600 with 30 ms between them. The tear fell anywhere from byte 4 to byte 30. The check code caught every torn frame, and the next read was whole each time.
- With 30 ms between reads, 4 reads in 600 failed with `EIO`. After each one the sensor held SDA low until the bus guard's first clock pulse freed it. "A stuck bus" above explains why that matters.
- Every PM figure read 0 µg/m³, and the sensor counted between 27 and 49 particles over 0.3 µm in each 0.1 L. The version byte read `0x97` and the error code `0x00` in every whole frame.

A sensor that replaced its frame mid-read would give valid bytes from two frames instead. In steady air the frame changes every 2.3 s, so a 3.2 ms read would meet a change about once in 700 reads, far less often than the tears came. A RAKwireless engineer saw the same `0xff` tail after byte 5 with one controller and not with another, and blamed that controller's I2C clock signal. So later on 2026-12-15 the bus moved to 50 kHz, half the top of standard mode, which gives the sensor twice as long for each clock edge. At 50 kHz a 32-byte read took 6.311 to 6.337 ms and a 1-byte read about 440 µs, and all ten modules passed the sensor check.

The overnight soak test of 2026-12-16 read the sensor every 10 s for 11 hours at 50 kHz, and `logs/20261216T033800.log` holds every failed attempt:

| Measure                                                  | Count       | Rate                                                                                                   |
| -------------------------------------------------------- | ----------- | ------------------------------------------------------------------------------------------------------ |
| Attempts                                                 | about 4,080 |                                                                                                        |
| Torn frames                                              | 62          | 1 attempt in 66, 1.5%                                                                                  |
| `EIO`                                                    | 35          | 1 attempt in 117                                                                                       |
| `EIO` that left SDA held                                 | 19          | 19 of the 35                                                                                           |
| Reads that got a good frame on a second or third attempt | 92          | all but one of the reads that met a torn frame or an `EIO`                                             |
| Reads that failed                                        | 4           | each at the multiplexer's read-back, which `select()` now tries again, as "Multiplexer" above explains |

The one read that met a failure and still failed tore on its first attempt, at 04:40, and its second attempt failed at the multiplexer's read-back 37 ms later.

So 50 kHz shows no gain. A rate of 1 in 66 sits inside the 1 in 40 to 1 in 90 measured at 100 kHz, and the evening soak test of 2026-12-15 tore 7 frames in 581 attempts at 50 kHz, 1 in 83. The failures came at random: two pairs of consecutive reads failed, about as many as independent failures give by chance.

The torn bytes show why the clock speed makes no difference. In six of them, the sensor sent the byte's later bits early, as if it had counted SCL edges that the Presto never sent:

| Byte                              | True value         | Read as            | What the sensor did                                         |
| --------------------------------- | ------------------ | ------------------ | ----------------------------------------------------------- |
| Frame length, low byte            | `0x1c`, `00011100` | `0x73`, `01110011` | skipped 2 bits, then sent `11`                              |
| Frame length, low byte            | `0x1c`, `00011100` | `0x19`, `00011001` | sent `00011`, skipped 1 bit, then sent the rest and `1`     |
| Check code, high byte             | `0x02`, `00000010` | `0x0b`, `00001011` | skipped 2 of its leading zeros, then sent the rest and `11` |
| Check code, low byte              | `0xd7`, `11010111` | `0xaf`, `10101111` | skipped 1 bit, then sent the rest and `1`                   |
| Check code, low byte              | `0x1d`, `00011101` | `0x1b`, `00011011` | sent `00011`, skipped 1 bit, then sent the rest and `1`     |
| Version, at 100 kHz on 2026-12-15 | `0x97`, `10010111` | `0x5f`, `01011111` | skipped 2 bits, then sent `11`                              |

A sensor that has counted k edges too many reaches the acknowledge bit k bits early. The Presto is still reading data then and drives nothing, so the sensor sees no acknowledge, takes that as the end of the read, and lets go of SDA. Every bit after that reads 1. The byte at the tear therefore holds its true leading bits, then its later bits shifted, then k ones, and every byte after it reads `0xff`, as in each row above.

A sensor that only let go of SDA, without counting extra edges, gives the true leading bits and then ones, which explains none of the six. The other torn bytes whose true value is known fit both explanations: 19 are `0x00` read as `0x01`, `0x03`, or `0x07`, and 4 frames tore cleanly between two bytes. None of them contradicts the extra edges.

An extra edge depends on how each edge looks at the sensor, not on how many come each second, which is why halving the clock changed nothing. Ringing on a fast edge, or noise on a slow one, can cross an input's threshold more than once. The I2C specification requires a fast-mode part to filter out spikes of up to 50 ns, and a standard-mode part, such as the PMSA003I, need not. Over 350,000 reads of the other eight sensors in the same soak test, none failed. An oscilloscope on SCL at the PMSA003I's connector can show which edge it is.

Plantower's [data manual](https://cdn-shop.adafruit.com/product-files/4505/4505_PMSA003I_series_data_manual_English_V2.6.pdf) specifies the bus as "100K sps, Standard NXP EEPROM Protocol", so 50 kHz and 100 kHz are both inside it. Its timing table copies the I2C specification's standard mode, down to the 5.0 µs data hold time that NXP's [UM10204](https://www.nxp.com/docs/en/user-guide/UM10204.pdf) asks only of CBUS-compatible controllers. For I2C devices the specification asks for 0, and the pico-sdk's 300 ns meets that.

The manual also gives the interface level as "L <0.8 @3.3 H >2.7@3.3", without saying whether that is what the pins accept or what they drive. If 2.7 V is the high that SCL must reach, it sits well above the 0.7 × VDD, 2.31 V, that the I2C specification asks a receiver to accept. TI's [datasheet](https://www.ti.com/lit/ds/symlink/pca9548a.pdf) gives the PCA9548A's switch output as 1.9 V, typically, at a supply of 3.3 V. So on channel 4 the switch carries a rising edge quickly to about 1.9 V, and the channel's pull-ups alone carry it the rest of the way, ever more slowly as it nears 3.3 V. A threshold at 2.7 V would sit further up that slow tail than any other board's, where a little noise takes longest to cross. Nobody has measured either. The manual's typical circuit pulls SCL and SDA up with 4.7 kΩ, and nobody has checked which pull-ups channel 4 has.

If the oscilloscope shows a slow tail, stronger pull-ups on channel 4 shorten it. A resistor and capacitor filter on SCL slows it further, so it may make things worse. syn has chosen no cure.

The pulse counts fit the same cause, though nothing has measured it. A board lets go of an acknowledge at the next falling clock edge, so one pulse frees it, and one extra edge can leave the sensor acknowledging.

The extra edge does that when it comes during the seventh bit of the address. The sensor reads that bit twice, so it hears a write to `0x12` instead of a read and acknowledges one bit early, while the Presto sends the read bit. The Presto then loses arbitration, which `machine.I2C` reports as `EIO`, and the sensor holds SDA until a clock edge ends its acknowledge.

An extra edge during most other address bits gives another board's address, and so an `EIO` with nothing held, as 16 of the 35 were. Two pulses end an acknowledge and one `0` bit, and `0x42`, the first byte of every frame, starts with a `0`. So the four holds at the read-back look as if the sensor took the PCA9548's read-back for a read of its own address. Nobody knows why it might.

The check code catches every frame torn this way. A tear before the check code leaves it reading `0xffff`, more than 30 bytes can sum to, since 30 × `0xff` is 7650. A tear inside the check code changes it, unless the bits sent early match the ones they replace, which leaves the frame right. So a torn frame never decodes as a reading.

So a read tries again after a torn frame or an `EIO`, up to `ATTEMPTS` times, `ATTEMPT_GAP_MS` apart. The Presto tested a gap of 30 ms after an `EIO`, and the next read was whole every time.

Each attempt runs on its own `run_on_route()`. The guard therefore checks the wires after a failed attempt, and clears a wire that the sensor holds, before the next one starts. A timeout, a stuck bus, or a failed multiplexer is never retried. The guard deals with those, and another attempt only adds traffic to a bus in trouble. The multiplexer tries its own read-back once more after a clear, when the sensor takes SDA during it.

Each failed attempt goes to the serial console, a torn frame with its bytes in hex and an unanswered read with its `EIO` error. A frame's version and error code go there when the first good frame arrives and whenever they change. The wrapper also logs a good frame on a second or third attempt. It does not log a failure again while it repeats the last one logged with no good frame between them, so a sensor that has gone stays quiet. A torn frame looks like this in the logic tests, which use the frames captured on the Presto:

```plaintext
PMSA003I on multiplexer channel 4: attempt 1 of 3 failed: torn frame 424d001c000000000000000000000000001e0019000000000000000097ffffff
PMSA003I on multiplexer channel 4: good frame on attempt 2 of 3
```

The port changes Adafruit's driver in five ways:

- Adafruit's constructor tries five times, a second apart, to find the sensor. Those tries take seconds, and the live readout polls the AS3935 every 250 ms, so the wrapper makes three attempts 30 ms apart.
- Adafruit's `read()` raises on the first bad frame. The wrapper reads again, as above.
- Adafruit's dictionary keys `"pm10 standard"` and `"pm10 env"` mean PM1.0, not PM10. The reading names each field in full.
- Adafruit ignores the last data word. The wrapper decodes the version and error code, and logs them.
- Adafruit can pulse a reset pin. The board's RESET and SET pins are not wired, so the wrapper cannot reset the sensor or put it to sleep.

## The application

`src/main.py` counts the boot, as "Boot count" below explains, then calls `miasma.app.run()`, which first shows the splash screen, `SPLASH_IMAGE_PATH` (`images/splash.png`), for `SPLASH_DURATION_MS` (10 seconds) or until someone touches the screen. When that PNG cannot be read, `draw_centred_png()` logs `could not draw images/splash.png` with the error, and `run()` skips the splash screen.

The sensor check screen follows and shows whether each module answers. It holds for 10 seconds after its last check finishes, or until someone touches the screen. Last comes Home, the first of four pages, and Miasma stays on the pages until the power goes off. "Screens and navigation" below describes the pages and what a touch does on each. The live readout, which shows every sensor's latest reading as text, is the engineering screen, hidden behind three taps on a page's header. The live readout's loop still reads every sensor, and it runs the screen between reads.

`run()` opens the bus with `open_guarded_qwst_bus()`, so the sensor check and the live readout both run behind a `BusGuard`. "A stuck bus" above explains what the guard does.

`run()` builds the display with `Presto(full_res=True, ambient_light=True)`. `full_res=True` gives the 480×480 frame buffer that every screen is laid out for. Building a `Presto` also turns on the wireless module and, with `ambient_light=True`, the ambient LEDs, and "Power" above counts both.

After the sensor check, `run()` builds a `Monitor`, which holds the conditions, their history, and the clock that places the history in time. It passes the monitor's conditions to `live_readout_rows()`, so that every reading that a row takes reaches the pages, and it passes the monitor's `clock_restored()` as the DS3231 row's `on_clock_set`. "Conditions and history" below describes both. Before it builds the `Presto`, it mounts the microSD card and forbids writes to the flash, as "Storage and the flash" below explains. It enables the history's store only when the card mounted.

The splash screen and the sensor check screen end on a touch only when it is a new press. A finger still on the glass from the screen before must lift first, so one touch skips one screen, and a finger left on the glass only lets the wait run out. A press counts only after the panel has read untouched for half a second, `RELEASE_SETTLE_MS`. When the touch controller fails to answer, the firmware's driver reports no touch for about 420 ms, and the half second covers that gap under a resting finger. After 10 failed reads in a row, the driver raises OSError from `touch_poll()`, `update()`, and `partial_update()`. Nothing in Miasma catches it, so Miasma stops. A tap in a screen's first half second does not count. The pages follow the same rule through `miasma.touch_gestures`, which "Screens and navigation" describes.

### Serial console

Everything Miasma reports goes to the serial console through `miasma.console.log()`, and `just logger` records it. Each line starts with `Miasma` and the time since Miasma started, in seconds to the millisecond:

```plaintext
Miasma [     11.236] boot not counted in /RESTARTS.txt, because Miasma runs from /remote, not from flash
Miasma [     11.237] starting Miasma 0.1.0, reset cause 3
Miasma [     22.695] bus: clear at start-up: was SDA high, SCL high; 1 clock pulse; now SDA high, SCL high: idle; no operation before it
Miasma [     23.546] sensor check: PCA9548: OK: PCA9548 answers at 0x70
Miasma [     23.598] sensor check: ICP-10125: OK: ICP-10125 answers and responds on multiplexer channel 0
Miasma [     23.633] bus: no-timeout call: BME690 opening on multiplexer channel 1
Miasma [     23.663] bus: no-timeout call: BME690 reading on multiplexer channel 1
Miasma [     23.831] sensor check: BME690: OK: BME690 answers and responds on multiplexer channel 1
```

Those lines came from `just run` on the development Presto on 2026-12-15. Under `just run` the Presto imports every module over USB, which is why the first line comes 11 s in.

`just logger` adds the computer's date and time as each line arrives. It collects lines for up to a second first, so lines printed a few milliseconds apart can carry the same time, and only Miasma's own stamp shows the order of events and the gaps between them. The stamp counts from the first import of `miasma.console`. It adds up the time between one line and the next, so it keeps counting past 12.4 days, where `time.ticks_ms()` wraps, as long as two lines are never more than 6.2 days apart. The heartbeat writes a line every minute, so they never are.

The start-up line gives the version and `machine.reset_cause()` as a number. The `3` above is the rp2 port's watchdog reset, which is how `just reset` restarts the chip. "The watchdog" below explains how little the rp2 port tells apart, so read the number beside the boot count.

| Name                        | Kind     | Meaning                                                                                                     |
| --------------------------- | -------- | ----------------------------------------------------------------------------------------------------------- |
| `log(message, write=print)` | function | Writes `message` to the serial console behind the stamp                                                     |
| `stamp(message)`            | function | Returns the stamped line                                                                                    |
| `running_ms()`              | function | Returns how long Miasma has run, in milliseconds. It never wraps while calls come less than 6.2 days apart. |
| `drain()`                   | function | Waits `CONSOLE_DRAIN_MS` in `time.sleep_ms()`, so that the lines already written leave the Presto           |
| `CONSOLE_DRAIN_MS`          | constant | 5 ms                                                                                                        |

Write to the console only through `log()`, never with a bare `print()`.

A line has not left the Presto when `log()` returns. MicroPython hands the bytes to its USB stack, and the rp2 port runs that stack from its scheduler, between bytecodes and inside `time.sleep_ms()`. Code that blocks without going back to the scheduler keeps the line in the Presto, and a C driver waiting on a stuck bus blocks for good. Call `drain()` after `log()` and before any call that may never return, as `BusGuard.announce_untimed()` does.

On 2026-12-15 a reader on the computer timed each byte from the development Presto as it arrived, to about 10 ms. Only a line before a long driver call can show a delay, and two calls are long enough: a BME690 reading, at about 160 ms, and the building of the SCD-41's driver, at about 530 ms. Without the wait, all 7 announcements before those calls arrived only when the call returned. With a 2 ms wait, all 17 arrived within 6 ms of their stamps, and with the 5 ms that Miasma uses, all 26 did. A real hang has not tested the wait, because nothing has made the bus stick since.

### Sensor check

The sensor check screen lists the PCA9548 and the nine sensors behind it, one row each, in channel order. It draws in the design system's colours on a flat `surface`, as `frontend/README.md` describes. Each row has a status badge, which reads "checking" on `pending` grey until that module's check finishes. The badge then turns `ok` for a module that answered and responded, and `fail` for anything else, and its text says which. A cat in the title row sums up the screen. It sleeps in `ink-faint` while the checks run, then turns fresh in `ok-ink` when every module passed, or poor in `fail-ink` when any failed.

| Badge         | Fill   | Meaning                                                                                                                                                                                                                                                                                                                                                |
| ------------- | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `OK`          | `ok`   | The module answered and responded.                                                                                                                                                                                                                                                                                                                     |
| `not found`   | `fail` | Building the wrapper failed: nothing answered, another chip did, a transfer failed, a start-up step failed, such as the AS3935's calibration or the LIS3MDL's first sample, or the PMSA003I sent no whole frame in three attempts. The wrapper raised `SensorNotFoundError`. The PCA9548's row reads `not found` while `Multiplexer.present` is False. |
| `no driver`   | `fail` | The driver module is not on the device, and `just mip` installs it. The wrapper raised `DriverMissingError`.                                                                                                                                                                                                                                           |
| `no response` | `fail` | The wrapper's one operation raised `SensorError`, or building the wrapper raised one other than those above.                                                                                                                                                                                                                                           |

Every result also goes to the serial console, with the error message behind a `fail` badge, so `just run` shows why a check failed. While a board holds the bus, every row reads `not found`, and each message names the wire, as in `the Qw/ST bus is stuck with SDA high, SCL low`. The PCA9548's message ends with the error from the last search for it, which tells a missing multiplexer from a stuck bus. On 2026-12-14, with the bus at 100 kHz, the development Presto passed every check except the PMSA003I's, which had no wrapper then and read `no code yet`. The checks took about 2 s in all, 566 ms of it for the SCD-41. On 2026-12-15, with its wrapper, all ten passed. At 50 kHz that day the checks again took about 2 s, 626 ms of it for the SCD-41.

A sensor passes when its wrapper is built and then completes one short operation. That operation changes nothing that the sensor measures next. Building a wrapper puts the chip in the state that the application starts from. Most wrappers reset the chip, write its settings, or both. The AS7343's wrapper only stops the chip, because every read writes its settings. The DS3231's only checks that the chip answers, so the clock keeps its time, and the PMSA003I's only reads a frame, because nothing can reset that sensor.

| Row       | Passes when                                                                                                |
| --------- | ---------------------------------------------------------------------------------------------------------- |
| PCA9548   | `Multiplexer.present` is True                                                                              |
| ICP-10125 | `Icp10125.read()` returns one measurement, which takes about 6 ms                                          |
| BME690    | `Bme690.read()` returns one forced-mode cycle, which takes about 143 ms                                    |
| SCD-41    | `Scd41.temperature_offset()` returns. A measurement would take 5 s and draw 175 mA.                        |
| LSM6DSOX  | `Lsm6dsox.read()` returns                                                                                  |
| LIS3MDL   | `Lis3mdl.read()` returns the sample that construction waited for                                           |
| PMSA003I  | `Pmsa003i.read()` returns a whole frame, after the one that construction read. A torn frame is read again. |
| AS7343    | `As7343.read()` returns one measurement, which takes about 160 ms                                          |
| DS3231    | `Ds3231.temperature_celsius()` returns, which it does even while the clock is unset                        |
| AS3935    | `As3935.storm_distance_km()` returns. `poll()` could swallow a real event.                                 |

`miasma.sensor_check` holds the checks, and it imports nothing from the firmware's display modules, so the logic tests run every check against the fake bus. `miasma.sensor_check_screen` draws them.

| Name                                                      | Kind      | Meaning                                                                                                                                                                   |
| --------------------------------------------------------- | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sensor_checks(i2c, multiplexer, report=log)`             | function  | Returns one check per row, in screen order. Nothing touches the bus until a check runs. The PMSA003I's wrapper sends its failed attempts and its version to `report`.     |
| `ModuleCheck`                                             | class     | The base class. Each check has a `name`, and `run()` returns a `CheckResult` and never raises `SensorError`.                                                              |
| `MultiplexerCheck(multiplexer)`                           | class     | Passes when `multiplexer.present` is True. A failure's message ends with `multiplexer.probe_error`.                                                                       |
| `SensorCheck(name, route, open_sensor, exercise)`         | class     | Builds the wrapper with `open_sensor(route)`, then calls `exercise(sensor)` once. Pass the wrapper class and one of its methods.                                          |
| `outcome_for_error(error)`                                | function  | Returns the outcome that a `SensorError` from a wrapper means. The live readout uses it too.                                                                              |
| `CheckResult`                                             | class     | `name`, `outcome`, and `message`, plus `passed`, which is True only for `PASSED`                                                                                          |
| `PASSED`, `NOT_FOUND`, `DRIVER_MISSING`, `NOT_RESPONDING` | constants | The outcomes, which are also the badge labels. `OUTCOMES` holds all four.                                                                                                 |
| `MULTIPLEXER_NAME`                                        | constant  | The PCA9548 row's name, which has no wrapper module to take it from                                                                                                       |
| `show_sensor_check(presto, checks, theme=MOCHA)`          | function  | In `miasma.sensor_check_screen`. Draws the screen, runs each check, holds for `HOLD_DURATION_MS`, and returns True if a touch ended the hold. `run()` ignores the result. |
| `HOLD_DURATION_MS`                                        | constant  | In `miasma.sensor_check_screen`. `10_000`, how long the screen holds after its last check                                                                                 |

`miasma.screen` holds what every screen shares. It does not import `presto` or `pngdec`, so the logic tests run the waits against a fake Presto.

| Name                                                        | Kind      | Meaning                                                                                                                                                                                        |
| ----------------------------------------------------------- | --------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `draw_centred_png(display, png, image_path, width, height)` | function  | Clears the screen to `SPLASH_BACKGROUND_RGB` and draws the PNG centred on it. Returns False, leaving the plain fill, when the file cannot be read.                                             |
| `wait_for_timeout_or_touch(presto, duration_ms)`            | function  | Waits up to `duration_ms` for a new press. Returns True at the press, or False when the time runs out.                                                                                         |
| `wait_for_touch_release(presto)`                            | function  | Returns once the panel has read untouched for `RELEASE_SETTLE_MS`                                                                                                                              |
| `ReleaseTracker`                                            | class     | `poll(presto)` polls the panel and returns True while a finger is on it, in either slot. `settled()` is True once the panel has read untouched for `RELEASE_SETTLE_MS`.                        |
| `TOUCH_POLL_INTERVAL_MS`                                    | constant  | `20`, the wait between polls, in milliseconds                                                                                                                                                  |
| `RELEASE_SETTLE_MS`                                         | constant  | `500`, how long the panel must read untouched before a press counts                                                                                                                            |
| `FONT`, `FONT_HEIGHT`                                       | constants | `bitmap6`, and its height of 6 pixels at scale 1                                                                                                                                               |
| `SPLASH_BACKGROUND_RGB`                                     | constant  | `(16, 24, 32)`, the fill behind the splash PNG and the whole screen when the PNG cannot be read. The splash stays dark in both themes. Every other screen draws with pens from `miasma.theme`. |

`draw_centred_png()` reads the PNG into memory in binary mode and decodes it with `PNG.open_RAM()`. pngdec's `open_file()` opens files in text mode, which works on the Presto's flash but fails over the `/remote` mount that `just run` uses. There, mpremote decodes the PNG's bytes as UTF-8 on the computer and stops with a `UnicodeDecodeError`.

### Live readout

The live readout reads the sensors. It gives each of the nine sensors behind the PCA9548 multiplexer a row, in channel order, and runs each row on its own schedule. It is the engine behind the pages and the engineering screen. A row keeps the sensor's latest reading as text for the engineering screen, and publishes it as a number to the conditions, which the pages read, as "Conditions and history" below describes. On the engineering screen each row shows the sensor's name on the left and its latest reading on the right. A sensor's name is in `ok-ink` and its reading in `ink` while readings arrive, and both are in `ink-faint` while the sensor starts up. A missing sensor, or one that stops responding, turns its whole row `fail-ink`, with the sensor check's label for the failure, which is `not found`, `no driver`, or `no response`.

The serial console gets each row's first reading, each failure with its reason, and each recovery. A row whose build keeps failing for the same reason announces that failure once. A row whose build succeeds and whose read then fails the same way again announces the failure at every retry. Every minute it also gets a heartbeat, one line that sums up the readout:

```plaintext
Miasma [     85.822] live readout: heartbeat: ICP-10125 live 60/0, BME690 live 20/0, SCD-41 live 11/0, LSM6DSOX live 59/0, LIS3MDL live 59/0, PMSA003I live 6/0, AS7343 live 30/0, DS3231 live 59/0, AS3935 live 231/0; PMSA003I: PM2.5 0 ug/m3, error code 0x00, torn 0, no answer 0, recovered 0, slowest read 6337 us; bus SDA high, SCL high, freed 0, stuck 0; slowest run 582 ms by SCD-41; 6512480 bytes free
```

Each row gives its state, or the label of its failure, then its counts of readings and failures since start-up. The PMSA003I's probe then adds a part of its own: the latest PM2.5, the error code, its failed attempts of each kind since start-up, the reads that another attempt saved, and its slowest read since the last heartbeat. A read much longer than 6.3 ms means that the sensor stretched the clock, and one that reaches 50 ms makes `machine.I2C` time out. The bus part gives the level of each wire and how many bus clears freed the bus or left it stuck. The slowest run is the longest single run of a row since the last heartbeat, and the last figure is the free memory. The development Presto printed that line on 2026-12-15. It covers the readout's first minute, when building the SCD-41's wrapper was the slowest run.

The slowest run in the heartbeat can now be `screen`, which is the screen's idle hook, as "Screens and navigation" below explains. The heartbeat shows that Miasma was running, and what each row was doing, in the minute before a fault. On 2026-12-15 the log said nothing for eight hours after the bus stuck.

Every 30 s, `VALUES_INTERVAL_MS`, each row also logs what it shows, so that a soak test's log holds the readings and not only the counts:

```plaintext
Miasma [     30.004] live readout: values: BME690 live: 21.4 C  41.2 %RH / 1012.63 hPa / gas 52.3 kohm
Miasma [     30.006] live readout: values: AS3935 live: storm none  strikes 0 / disturbers 0  noise 0 / no strikes yet
```

The AS3935's probe logs each event as it reads it. The tally on the screen starts again at every restart and records no times, so before this, nobody could tell when a strike came or what the chip said about it:

```plaintext
Miasma [   1234.567] AS3935 event: lightning, code 0x08, energy 51234, distance code 0x3f, no distance
Miasma [   1240.012] AS3935 event: disturber, code 0x04
```

These examples show the format. The figures are illustrative, not from the Presto.

Each sensor is read on its own schedule, at the rate that its driver and datasheet call for:

| Row       | Read every            | Shows                                                                                            | Why                                                                                                                                                                                                                                                              |
| --------- | --------------------- | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| ICP-10125 | 1 s                   | pressure and temperature                                                                         | The datasheet's current and noise figures assume one measurement a second.                                                                                                                                                                                       |
| BME690    | 3 s                   | temperature, humidity, pressure, and gas                                                         | Every read heats the gas plate for 100 ms at about 12 mA. Bosch's low-power mode reads every 3 s.                                                                                                                                                                |
| SCD-41    | 5 s                   | CO2, temperature, and humidity                                                                   | `start_periodic()` measures every 5 s. The first measurement comes 5 s after the start.                                                                                                                                                                          |
| LSM6DSOX  | 1 s                   | acceleration, rotation, and chip temperature                                                     | The chip samples at 104 Hz by itself, so every read takes a fresh sample.                                                                                                                                                                                        |
| LIS3MDL   | 1 s                   | the magnetic field on each axis                                                                  | The chip samples every 100 ms, so a sample is always waiting and `read()` never blocks.                                                                                                                                                                          |
| PMSA003I  | 10 s                  | PM1, PM2.5, and PM10 in µg/m³, and particles over 0.3 and 2.5 µm in 0.1 L                        | Its frame changes every 2.3 s, but every read risks an `EIO` that leaves SDA held. Reading every 10 s keeps the rate of the check that ran in the overnight soak test of 2026-12-15. At that rate, the soak test of 2026-12-16 measured about 1.7 holds an hour. |
| AS7343    | 2 s                   | estimated irradiance for each of 12 channels                                                     | Each read blocks the loop for about 175 ms, so 2 s keeps that under a tenth of the time.                                                                                                                                                                         |
| DS3231    | 1 s, temperature 64 s | the UTC time, or `clock not set` while the oscillator stop flag is set, and the chip temperature | The time shows seconds, and the chip converts its temperature once every 64 s.                                                                                                                                                                                   |
| AS3935    | 250 ms, distance 10 s | storm distance, event counts, and latest strike                                                  | SparkFun's library gives the host about 1 s to read a lightning event. The rest of `POLL_INTERVAL_MS`, 600 ms, is `RUN_BUDGET_MS`, room for one other row's run. The storm distance changes only as strikes come and go, and each strike brings its own.         |

A row runs one blocking read at most, and then the loop picks the next row that is due. The AS3935 goes first whenever it is due, so a poll waits behind one other read at most. Keep every run within `RUN_BUDGET_MS`, 350 ms, and the polls stay within `POLL_INTERVAL_MS`, 600 ms, of each other.

The budget leaves room for a garbage collection on top of the slowest read. In the soak test of 2026-12-16 the heap of about 7.4 MB filled every 14 minutes or so, and each collection added about 115 ms to the run that set it off. The AS7343's read never took more than 191 ms without one, and took up to 305 ms with one. Collections landed in a sensor's read like that 18 times out of 49, and each time pushed it past the old budget of 250 ms.

A build can take longer than the budget. The SCD-41's row builds its wrapper and starts periodic measurement in one run of about 580 ms. At start-up the ICP-10125's and the BME690's builds end before the AS3935's second poll falls due, so that poll waits behind the SCD-41's build alone. On 2026-12-15 the SCD-41's log lines put it about 0.7 s after the first. After a failure, a build can start just before a poll falls due. That poll can then come up to the 250 ms interval plus the build, about 830 ms, after the one before. An AS7343 read that never gets a result holds the loop longer still, `READ_TIMEOUT_MARGIN_MS` past the expected time, about 1150 ms with the defaults, so that failure can cost an AS3935 event. The other rows run in the order they fell due. Each row counts its next interval from the start of its last read, so no sensor is read more often than its interval.

The PMSA003I's second line reads `settling, 30 s left`, counting down, until `WARM_UP_MS` after its row builds the sensor. The data manual asks for that long after the sensor wakes. The row builds the sensor when the readout starts, after the splash screen and the sensor check, about 28 s after a boot when nobody touches the screen. It builds it again after a failure, which may mean that the sensor restarted. The sensor powers up with the Presto, but a reset of the Presto alone leaves it running, so the countdown can run longer than the sensor needs. The probe logs `opened; readings settle for 30 s` and, when the time is up, `settled`.

Until 2026-12-15 the PMSA003I's row read one byte every 10 s to see whether the board answered. It now reads a 32-byte frame every 10 s, with up to two more attempts after a torn frame or an `EIO`, and the bus runs at 50 kHz, not 100 kHz. Keep both changes in mind when you compare a later stuck-bus log with the one from that night.

A row that fails drops its sensor and builds it again 10 s later, `RETRY_INTERVAL_MS`. Building the wrapper again repeats the first build, which puts the chip back in the state that "Sensor check" above describes. The rebuild brings back a board plugged in after start-up, a board that dropped off the bus and returned, and a chip that lost its settings in a power cut. A row whose driver is missing never retries, because only a restart can load the driver. An SCD-41 that lost power still answers but no longer measures, so its row also fails after 15 s without a new measurement, and the rebuild starts periodic measurement again.

The readout keeps the SCD-41 in periodic measurement, which averages 15 mA and draws 175 mA during each measurement, beside the PMSA003I, which never stops. "Power" above explains why that pair can pass the 3.3 V regulator's rating. The development Presto ran the readout for 25 s on 2026-12-14 without a reset, which says nothing about the margin, so the measurement in "Power" is still due. If the rail proves too weak, `start_low_power_periodic()` measures every 30 s instead.

Every row but the PMSA003I's went live in that run, and again in a 60 s run of the whole application from the splash screen on 2026-12-15. Later that day, with the PMSA003I's wrapper in place, the sensor check passed all ten modules, and a 65 s run of the readout under `just run` had every row live with no failure. The PMSA003I's reads took at most 3.237 ms, and its readings settled 30 s after its row opened it. The AS3935's polls came 250 ms to 251 ms apart. The longest reads took 178 ms for the AS7343 and 163 ms for the BME690. Redrawing one row with `partial_update()` took 2.9 ms, where a full `update()` took 24 ms. A screenshot reads the draw buffer, so it cannot show whether a partial update reached the panel. On the deployed build, syn saw the DS3231's seconds tick on the screen, which settles it.

All of those runs were at 100 kHz. A 75 s run at 50 kHz the same day also passed all ten modules and kept every row live, and the heartbeat above comes from it. The PMSA003I's reads took at most 6.337 ms, and the SCD-41's start was the slowest run, at 582 ms. A poll of the AS3935 now waits longer behind the other rows' reads. In the first minute of each build on flash it polled 238 times at 100 kHz and 233 times at 50 kHz, about 253 ms and 258 ms apart on average. SparkFun's library gives the host about 1 s to read a lightning event, so the polls keep well inside it.

For its first runs, the AS3935 sat right up against the Presto and reported a steady stream of disturbers and nothing else. A disturber is a man-made pulse that the chip rejects as not lightning. In the 60 s run, 217 of 239 polls found one. Polling every 20 ms showed about 4.5 disturbers a second, 80 ms to 300 ms apart, each on one poll only. Each one the tally counts is therefore a separate event, though two that land between the same pair of polls count as one. They came from the sensor's position, and they stopped when it moved away from the Presto.

Nobody has tested whether a disturber that lands between a strike and the next poll replaces the unread strike in the register. With the sensor away from the Presto, the question matters only if disturbers come back.

`miasma.live_readout` runs the rows, and it imports nothing from the firmware's display modules, so the logic tests run it on the fake clock. `miasma.readout_probes` sets each sensor's schedule, the text of its row, and what it publishes. `miasma.engineering_screen` draws the rows, and "Screens and navigation" below describes it. The rows' text is ASCII, with `C` for degrees Celsius, `uT` for microtesla, and `ug/m3` and `um` for the PMSA003I. PicoGraphics' bitmap6 font draws every letter as a capital. On 2026-12-16 the Presto showed that `°` draws a degree glyph in bitmap6 at scale 2, so Home's temperature tile writes `°C`. Nobody has checked other characters outside ASCII, and the rows keep to ASCII.

The loop gives the screen its time through an idle hook. While no row is due, `run_live_readout()` calls `idle()`, and while none is due it calls it at least every `IDLE_HOOK_INTERVAL_MS`, 20 ms, the touch panel's poll interval. The hook never runs while a row is due, and it delays a row that falls due while it runs, as a row's run does, so one call must stay within `RUN_BUDGET_MS`. The heartbeat counts the hook as `IDLE_HOOK_NAME`, `screen`, when it is the slowest run. A second hook, `background()`, runs on the same terms after `idle()`, unless a row fell due during `idle()`. The network service runs there, as "Network" describes, and the heartbeat counts it as `BACKGROUND_HOOK_NAME`, `network`. `after_run(row)` still runs after every row's run, so that the screen can log the row's announcement and draw a changed row.

The DS3231's row copies the DS3231's time into the Presto's clock with `restore_system_clock()` every time it builds the sensor, which is at start-up and after every failure. It does so unless the oscillator stop flag is set, and it then calls `on_clock_set()`. The monitor acts on the first call only, as "Conditions and history" below explains.

| Name                                                                                                                                                                                                       | Kind      | Meaning                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `live_readout_rows(i2c, multiplexer, report=log, conditions=None, on_clock_set=None)`                                                                                                                      | function  | In `miasma.readout_probes`. Returns one row per sensor, in screen order. Nothing touches the bus until a row runs. The PMSA003I's and the AS3935's probes send their own messages to `report`. With `conditions`, every probe also publishes its readings there. `on_clock_set()` runs each time the DS3231's row copies a good time into the Presto's clock.                                                                                                                                                                                                                                                    |
| `ICP10125_INTERVAL_MS`, `BME690_INTERVAL_MS`, `SCD41_INTERVAL_MS`, `LSM6DSOX_INTERVAL_MS`, `LIS3MDL_INTERVAL_MS`, `PMSA003I_INTERVAL_MS`, `AS7343_INTERVAL_MS`, `DS3231_INTERVAL_MS`, `AS3935_INTERVAL_MS` | constants | In `miasma.readout_probes`. The read intervals in the table above, in milliseconds. `AS3935_INTERVAL_MS` is `250`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `RUN_BUDGET_MS`                                                                                                                                                                                            | constant  | In `miasma.readout_probes`. `350`, the longest that one row's run may take: the AS3935's `POLL_INTERVAL_MS` less `AS3935_INTERVAL_MS`, so that a poll that waits behind such a run still comes within `POLL_INTERVAL_MS`.                                                                                                                                                                                                                                                                                                                                                                                        |
| `SCD41_NOT_READY_RETRY_MS`, `SCD41_STALE_AFTER_MS`                                                                                                                                                         | constants | In `miasma.readout_probes`. `1000`, how soon the SCD-41's row asks again while a measurement is late, and `15_000`, how long the row waits for a measurement before it fails                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `DS3231_TEMPERATURE_INTERVAL_MS`, `AS3935_DISTANCE_INTERVAL_MS`                                                                                                                                            | constants | In `miasma.readout_probes`. `64_000` and `10_000`, how often the DS3231's row reads the chip temperature and the AS3935's row reads the storm distance                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `AS7343_CHANNELS_PER_LINE`, `AS7343_DECIMAL_LIMIT`                                                                                                                                                         | constants | In `miasma.readout_probes`. `3`, the channels on each AS7343 line, and `100`, the irradiance below which a channel shows one decimal place                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `icp10125_lines(reading)` and the other `<sensor>_lines()` functions                                                                                                                                       | functions | In `miasma.readout_probes`. Each turns a reading into its row's lines, with no bus access. `pmsa003i_lines(reading, settling_seconds_left)`, `ds3231_lines(datetime_tuple, temperature_celsius)`, and `as3935_lines(tally, storm_distance_km)` take more than a reading. `as3935_event_text(event)` writes one AS3935 event for the serial console.                                                                                                                                                                                                                                                              |
| `As3935Tally`                                                                                                                                                                                              | class     | In `miasma.readout_probes`. The AS3935's events since the readout started, as `strikes`, `disturbers`, `noise`, `other`, and `last_strike`. `count(event)` adds one event.                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ReadingProbe(name, interval_ms, line_count, open_sensor, read, lines, publish=None)`                                                                                                                      | class     | In `miasma.readout_probes`. A probe for a wrapper that measures on demand. `open_sensor(route)` builds the wrapper, `read(sensor)` takes a reading, and `lines(reading)` turns it into the row's lines. `publish(reading)`, when given, passes the reading on to the conditions.                                                                                                                                                                                                                                                                                                                                 |
| `Scd41Probe(publish=None)`, `Pmsa003iProbe(report=log, publish=None)`, `Ds3231Probe(on_clock_set=None)`, `As3935Probe(report=log, publish_event=None, publish_distance=None)`                              | classes   | In `miasma.readout_probes`. The probes with rules of their own. `Pmsa003iProbe` keeps one `Pmsa003iDiagnostics` across every build, and its `publish(reading, settling_seconds_left)` gets each reading with the seconds left until it settles. `Ds3231Probe` copies the DS3231's time into the Presto's clock at every build and then calls `on_clock_set()`. `As3935Probe` sends each AS3935 event to `report` as it reads it, to `publish_event(event)`, and each storm distance to `publish_distance(km)`.                                                                                                   |
| `LiveReadout(rows, guard=None)`                                                                                                                                                                            | class     | The rows, with `next_due_row()`, which picks the row to run next, `ms_until_next_due()`, `note_run(row, duration_ms)`, `note_activity(name, duration_ms)`, which counts something that is not a row, such as the idle hook, towards the slowest run, `take_heartbeat()`, which returns the heartbeat line and starts the slowest run afresh, and `take_values()`, which returns one line per row with what the row shows. The guard supplies the heartbeat's bus part.                                                                                                                                           |
| `run_live_readout(readout, after_run, duration_ms=None, heartbeat=None, values=None, idle=None, background=None)`                                                                                          | function  | Runs each row as it falls due, and calls `after_run(row)` after every run. Calls `heartbeat(text)` every `HEARTBEAT_INTERVAL_MS` when `heartbeat` is given, and `values(line)` for each row every `VALUES_INTERVAL_MS` when `values` is given. Calls `idle()` only while no row is due, and at least every `IDLE_HOOK_INTERVAL_MS` while none is, when `idle` is given, and `background()` on the same terms after it. Runs forever unless `duration_ms` is given.                                                                                                                                               |
| `ReadoutRow(name, line_count, urgent=False)`                                                                                                                                                               | class     | The base class: `name`, `line_count`, `urgent`, `status`, `lines`, `message`, `due_ms`, `needs_drawing`, `success_count`, `failure_count`, `run()`, `mark_drawn()`, `take_announcement()`, `summary()`, the row's part of the heartbeat, and `take_heartbeat_detail()`, a part of its own after the rows, or None                                                                                                                                                                                                                                                                                                |
| `SensorRow(probe, route)`                                                                                                                                                                                  | class     | A row that reads a sensor through a `Probe`, and builds the sensor again after a failure                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `Probe(name, interval_ms, line_count, first_reading_delay_ms=0, not_ready_retry_ms=0, stale_after_ms=None, urgent=False)`                                                                                  | class     | What a row reads. `interval_ms` runs from the start of one reading to the start of the next, and `first_reading_delay_ms` from building the sensor to its first reading. When `sample()` returns None, the row asks again `not_ready_retry_ms` later. It fails once `stale_after_ms` passes without a reading, unless that is None. An urgent probe runs before any other due row. A subclass implements `open(route)`, `sample()`, and `close()`, and may implement `take_heartbeat_detail()`, which returns the probe's own part of the heartbeat, or None. `miasma.readout_probes` holds one for each sensor. |
| `STARTING`, `WAITING`, `LIVE`, `FAILED`                                                                                                                                                                    | constants | A row's states, which `STATUSES` holds. A starting row shows `STARTING_TEXT`, `starting`, and a waiting row shows `WAITING_TEXT`, `waiting for first reading`.                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `RETRY_INTERVAL_MS`, `LONGEST_IDLE_MS`, `HEARTBEAT_INTERVAL_MS`, `VALUES_INTERVAL_MS`                                                                                                                      | constants | `10_000`, the wait before a failed row builds its sensor again, `1000`, the longest the loop sleeps at once, `60_000`, the time between heartbeats, and `30_000`, the time between two logs of every row's values                                                                                                                                                                                                                                                                                                                                                                                                |
| `IDLE_HOOK_INTERVAL_MS`, `IDLE_HOOK_NAME`, `BACKGROUND_HOOK_NAME`                                                                                                                                          | constants | `20`, the longest the loop goes without calling the idle hook while no row is due, `"screen"`, the name that the heartbeat gives the idle hook when it is the slowest run, and `"network"`, the background hook's                                                                                                                                                                                                                                                                                                                                                                                                |     |

### Screens and navigation

After the sensor check, Miasma shows four pages that sit side by side in this order: Home, Verdicts, History and Light. The design system in `frontend/` draws them, in Mocha, its dark theme. `Ui` and `show_sensor_check()` take a `theme` argument, and nothing chooses Latte yet. `miasma.theme`, `miasma.draw` and `miasma.light` are the design system's modules, and `frontend/README.md` documents them. Every page and the engineering screen were drawn on the development Presto on 2026-12-16, in both themes, and checked in screenshots.

| Page     | Shows                                                                                                                                                                                                                                                                                                                                                          |
| -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Home     | The UK time and date in the header, or `--:--` while the clock is not set. A card for the worst reading's verdict. Six tiles: pressure, temperature and humidity in the left column, CO2, PM2.5 and the light in the right. A notice takes the bottom row, in place of the humidity and light tiles, while the AS3935 reports a recent strike or interference. |
| Verdicts | The same card, and one tile for each reading that feeds the verdict: CO2, PM2.5, gas and light. A tile shows its reading, its own level, and its advice. The header says `worst decides`.                                                                                                                                                                      |
| History  | One quantity over the last hour or the last 24 hours: its latest value and unit, the window's lowest and highest, and a chart. Six chips along the bottom pick the quantity, pressure first. A control in the header, `1 h` and `24 h`, picks the range.                                                                                                       |
| Light    | The light's own card, or a notice when the light cannot be judged, above a well that charts the AS7343's 12 bands. The colour temperature shows `--` because Miasma has no matrix from the bands to CIE XYZ, the colour space of the International Commission on Illumination, yet.                                                                            |

Every page has a header with its title and four page dots, with a paw on the current page. A tile shows `--` for a missing reading and writes a stale one in `ink-muted`. The PM2.5 tile shows a settling meter, with the seconds left, while the PMSA003I settles. The light's tile shows `--` too, with the word `dark` or `bright` when the light is. While nothing can be judged, the verdict card shows a sleeping cat and `Waiting`. A tile, chip or control that a finger is on draws as pressed, and goes back when the finger slides away or lifts.

#### Navigation

syn chose these rules on 2026-12-16. "Navigation" in `frontend/design-system/README.md` holds them too.

| Gesture                                           | What it does                                                                                                                                                                                                                                      |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Swipe left or right, starting below the header    | Moves one page forward or back. The pages do not wrap.                                                                                                                                                                                            |
| Tap a card, tile or chip                          | Opens what it leads to. Home's verdict card opens Verdicts. A reading's tile opens that quantity's History, and the light's tile opens Light. Verdicts' tiles do the same. On History, a chip picks the quantity and the control picks the range. |
| Tap blank space below the header, in a side third | Turns back a page in the left third, `SIDE_THIRD_WIDTH` (160 px) wide, and forward in the right third.                                                                                                                                            |
| Three taps on the header strip, the top 60 px     | Open the engineering screen, from any page. Each tap must lift within `HEADER_TAP_GAP_MS` (1500 ms) of the one before, with no other gesture between. A tap on History's range control does not count.                                            |
| A tap, swipe or lift on the engineering screen    | Closes it, and shows the page that it was opened from. A gesture that lifts within `ENGINEERING_EXIT_GRACE_MS` (1000 ms) of the third tap's lift does not close it. The engineering screen never times out.                                       |
| Nothing for `IDLE_RETURN_MS` (120 s)              | Takes any page but Home back to Home. The count restarts at every touch event, including the one that closes the engineering screen.                                                                                                              |

`miasma.touch_gestures` turns the touch panel's polls into the gestures above. A contact counts only after the panel has read untouched for `CONTACT_SETTLE_MS` (160 ms), which ignores a finger that bounces. The recogniser starts with no untouched polls behind it, so a finger still down from the sensor check is ignored until it lifts. A contact that does not count is ignored until it lifts. Either touch slot, `state` or `state2`, counts as a finger.

When the touch controller NACKs, the firmware's FT6236 driver reports no touch and skips its next 20 polls without reading the panel, which under a resting finger looks like a lift of about 420 ms. The driver counts those skips down in its `_i2c_skip`, so `Ui` passes `panel_read=False` for any poll that starts or ends with the count above 0, and the recogniser ignores those polls. That lets the settle time stay short, so taps every half second, as syn taps, all count: a tap of about 100 ms leaves about 400 ms off the glass before the next. Until 2026-12-17 the recogniser used the screens' 500 ms instead, and only the first of those taps counted. The splash screen's and the sensor check's waits cannot see the driver's count, and keep `RELEASE_SETTLE_MS`, 500 ms.

A contact that stays within `TAP_SLOP_PX` (30 px) of where it landed is a tap at that point. One that travels at least `SWIPE_MIN_DISTANCE_PX` (80 px) across, and further across than up or down, is a swipe, named for the way the finger went. Anything else that moves is a plain lift.

The known limit is a tap or swipe that falls wholly inside a blocking sensor read. It never reaches a poll, so it is lost. The AS7343's read takes about 190 ms every 2 s, and the BME690's about 143 ms every 3 s. Estimated, that loses roughly 6% of short taps. A pin interrupt on the touch controller's INT pin, GPIO 32, could catch them. The firmware's FT6236 driver has an interrupt mode, and nobody has tried it.

Nobody has tested touch on the glass yet. Only syn can, because a screenshot shows the draw buffer and the tests script the polls.

#### How a page is drawn

A page is a list of regions. Each region is an opaque rectangle that one component draws from one view, as `miasma.pages` describes. `Ui.idle()` runs from the live readout's loop while no row is due, and it polls the touch panel, acts on each gesture, moves the history on, and returns to Home when due. Once a second, `REFRESH_INTERVAL_MS`, it works out the page's regions again and draws only those whose `key` changed, each sent with `partial_update()`. A change of layout, or a page turn, draws the whole page and sends it with `update()`.

The screen's work shares the loop with the sensors, so each call must stay within `RUN_BUDGET_MS`, as "Live readout" above explains. The development Presto measured these figures on 2026-12-17, at 50 kHz under `just run`, with the final verdicts. A full draw of a page, with its views, its regions and the `update()`, took 209 ms for Home, 206 ms for Verdicts, 143 ms for History and 187 ms for Light. The engineering screen took 124 ms. Over 2251 calls in 60 s, the idle hook's median was 0.46 ms and its slowest run 78 ms to 97 ms, a region refresh. The longest gap between two AS3935 polls was 424 ms, inside its 600 ms `POLL_INTERVAL_MS`. A garbage collection, about 115 ms, on top of Home's draw still fits `RUN_BUDGET_MS`, 350 ms. The free heap falls by about 1.9 MB a minute while the pages run, so a collection comes every four minutes or so.

#### Components

`miasma.components` draws each component of the design system as an opaque rectangle, with the display's pens. The functions take what to show as arguments. The pages pass in the text, levels and values that `miasma.views` and `miasma.verdicts` work out. Two recipes differ from their component READMEs, because the design system keeps `ink-faint` off `surface-tile`. The waiting verdict card draws its cat and word in `ink-muted`, and the settling meter inside a tile writes in `ink-muted`. The Light page's notice for a dark room reads `Too dark to judge the light.`, with no cat joke, because the design system keeps puns about cats out of its words.

#### The engineering screen

The engineering screen is the old live readout in the design system's colours. Its title is `Engineering`, with the version at the right. It lists one row for each sensor, in channel order, 22 lines in all, ending at y 464. Each row sits on an opaque `surface-well` panel.

While the screen is open, `after_run(row)` redraws a row that changed and sends that panel's strip with `partial_update()`. Nothing on a page leads to it but the three header taps. When Wi-Fi arrives, its state belongs here too.

#### Screenshots and tests

To take a screenshot, print `memoryview(presto.display)` in base64 over serial under `just run`, and decode it on the computer as big-endian RGB565, 16 bits a pixel. The buffer is 480×480 pixels only with `Presto(full_res=True)`, as `miasma.app.run()` builds it. A screenshot shows the draw buffer, not the panel.

`tests/test_ui.py` runs the whole `Ui` against a fake Presto on the fake clock, with `tests/fake_canvas.py` as its display. It draws every page in every state, in both themes, and plays taps, swipes and the three header taps through the real recogniser and navigator. It draws the engineering screen and the components too. The fake canvas raises an error for a rectangle or text that lands off the screen. It cannot check a layout to the pixel, so check layouts on the Presto. `miasma.sensor_check_screen` has no test, so check its layout there too.

`miasma.ui`, `miasma.pages`, `miasma.views`, `miasma.navigation`, `miasma.touch_gestures`, `miasma.verdicts`, `miasma.conditions`, `miasma.history`, `miasma.monitor`, `miasma.local_time`, `miasma.twilight` and `miasma.layout` do not import `presto` or `pngdec`, so that the logic tests can run them.

#### Names

| Name                                                                                                                                         | Kind      | Meaning                                                                                                                                                                                                                                                       |
| -------------------------------------------------------------------------------------------------------------------------------------------- | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Ui(presto, readout, monitor, theme=MOCHA, report=log)`                                                                                      | class     | In `miasma.ui`. The screen after the sensor check. `report` gets each row's announcements, as `live readout: ...`, and each change of page, as `screen: Home` and `screen: engineering`.                                                                      |
| `Ui.start()`                                                                                                                                 | method    | Draws the page on show in full                                                                                                                                                                                                                                |
| `Ui.idle()`                                                                                                                                  | method    | The loop's idle hook. Ticks the monitor, polls the panel, acts on the gesture, returns to Home when due, and refreshes once a second.                                                                                                                         |
| `Ui.after_run(row)`                                                                                                                          | method    | The loop's `after_run`. Logs the row's announcement, and redraws a changed row while the engineering screen is open.                                                                                                                                          |
| `Ui.refresh()`                                                                                                                               | method    | Draws again each region whose view changed, or the whole page when its layout changed. Does nothing while the engineering screen is open.                                                                                                                     |
| `REFRESH_INTERVAL_MS`                                                                                                                        | constant  | In `miasma.ui`. `1000`, how often the page on show checks its regions for changes                                                                                                                                                                             |
| `page_regions(page, navigator, monitor)`                                                                                                     | function  | In `miasma.pages`. Returns every region of `page`, in drawing order, as the conditions, history and verdicts stand now.                                                                                                                                       |
| `draw_region(display, pens, region, pressed_target=None)`                                                                                    | function  | In `miasma.pages`. Draws one region over whatever was there. Raises ValueError for a region whose kind and view do not match, which is a bug in `page_regions()`.                                                                                             |
| `structure(regions)`                                                                                                                         | function  | In `miasma.pages`. The kinds and rectangles of some regions. When it changes, the page must be drawn again in full.                                                                                                                                           |
| `region_for_target(regions, target)`                                                                                                         | function  | In `miasma.pages`. The region that a tap target lies in, or None                                                                                                                                                                                              |
| `Region(kind, rect, view, key=None, targets=())`                                                                                             | class     | In `miasma.pages`. One opaque rectangle, with the view it draws. `key` is what the screen compares to decide whether to draw it again, and defaults to the view. `targets` are what a tap inside it lands on.                                                 |
| `PageHeaderView(title, aside, icon, page)`, `ChipView(quantity, selected, available)`                                                        | classes   | In `miasma.pages`. The views of a page's header and of a History chip                                                                                                                                                                                         |
| `HEADER`, `CARD_KIND`, `NOTICE_KIND`, `TILE`, `LIGHT_TILE`, `VERDICT_TILE`, `HISTORY_VALUE`, `HISTORY_CHART`, `CHIP`, `RANGE`, `LIGHT_WELL`  | constants | In `miasma.pages`. The kinds of region                                                                                                                                                                                                                        |
| `HEADER_RECT`, `HISTORY_VALUE_RECT`, `HISTORY_CHART_AREA`, `HISTORY_CHART_RECT`, `LIGHT_WELL_RECT`, `RANGE_LABELS`                           | constants | In `miasma.pages`. The rectangles of the header, of the History page's value and chart, and of the Light page's well, and the range control's labels `1 h` and `24 h`                                                                                         |
| `Navigator(started_ms)`                                                                                                                      | class     | In `miasma.navigation`. The page on show (`page`), whether the engineering screen covers it (`engineering`), and History's `history_quantity` and `history_range`. Every time it takes is a `time.ticks_ms()` value.                                          |
| `Navigator.handle(event, now_ms, notice_shown=False)`                                                                                        | method    | Acts on one gesture. Returns True when the screen changed and must be drawn again in full. `notice_shown` says that Home's bottom row is a notice.                                                                                                            |
| `Navigator.tick(now_ms)`                                                                                                                     | method    | Goes back to Home after `IDLE_RETURN_MS` untouched, unless the engineering screen is open. Returns True when the page changed.                                                                                                                                |
| `target_at(page, x, y, notice_shown=False)`                                                                                                  | function  | In `miasma.navigation`. What a tap at (x, y) lands on, as a `(kind, value)` pair, or None for blank space                                                                                                                                                     |
| `HOME`, `VERDICTS`, `HISTORY`, `LIGHT`, `PAGES`, `PAGE_NAMES`                                                                                | constants | In `miasma.navigation`. The pages as numbers 0 to 3, all four in order, and their names                                                                                                                                                                       |
| `HOUR`, `DAY`, `RANGES`                                                                                                                      | constants | In `miasma.navigation`. History's ranges, `hour` and `day`, and both                                                                                                                                                                                          |
| `OPENS_PAGE`, `OPENS_HISTORY`, `PICKS_QUANTITY`, `PICKS_RANGE`                                                                               | constants | In `miasma.navigation`. What a tap can land on                                                                                                                                                                                                                |
| `IDLE_RETURN_MS`, `HEADER_TAP_GAP_MS`, `HEADER_TAPS_FOR_ENGINEERING`, `ENGINEERING_EXIT_GRACE_MS`                                            | constants | In `miasma.navigation`. `120_000`, `1500`, `3`, and `1000`                                                                                                                                                                                                    |
| `TouchGestures()`                                                                                                                            | class     | In `miasma.touch_gestures`. Follows one contact at a time across polls of the panel.                                                                                                                                                                          |
| `TouchGestures.update(touched, x, y, now_ms)`                                                                                                | method    | Takes one poll: whether a finger is down, where, and when. Returns the `TouchEvent` that the poll completes, or None.                                                                                                                                         |
| `TouchEvent(kind, x, y)`                                                                                                                     | class     | One gesture, and the point where its contact landed, in screen pixels                                                                                                                                                                                         |
| `PRESS`, `SLIDE`, `TAP`, `SWIPE_LEFT`, `SWIPE_RIGHT`, `LIFT`, `GESTURES`                                                                     | constants | In `miasma.touch_gestures`. The gestures. A press comes at the first poll of a contact that counts, and a slide once, when the finger passes `TAP_SLOP_PX`. The rest come at the lift.                                                                        |
| `TAP_SLOP_PX`, `SWIPE_MIN_DISTANCE_PX`                                                                                                       | constants | In `miasma.touch_gestures`. `30` and `80`                                                                                                                                                                                                                     |
| `SCREEN`, `MARGIN`, `HEADER_HEIGHT`, `HEADER_CENTRE_Y`, `CONTENT_WIDTH`                                                                      | constants | In `miasma.layout`. The 480 px square, the 24 px margin, the 60 px header strip and its centre line, and the 432 px between the margins                                                                                                                       |
| `CARD`, `NOTICE`, `HISTORY_RANGE_CONTROL`                                                                                                    | constants | In `miasma.layout`. The rectangles of the verdict card, of Home's bottom-row notice, and of History's range control, which starts at x 240                                                                                                                    |
| `HOME_TILES`, `HOME_LIGHT_TILE`, `VERDICT_QUANTITIES`, `HISTORY_QUANTITIES`                                                                  | constants | In `miasma.layout`. Home's tiles as (quantity, column, row), the light tile's column and row, the Verdicts page's four quantities, and History's six                                                                                                          |
| `TILE_WIDTH`, `TILE_HEIGHT`, `TILE_GUTTER`, `TILES_TOP`, `VERDICT_TILE_HEIGHT`, `CARD_TOP`, `CARD_HEIGHT`                                    | constants | In `miasma.layout`. The sizes and places of the tiles and the card                                                                                                                                                                                            |
| `DOT_SIZE`, `DOT_GAP`, `PAGE_COUNT`, `DOTS_WIDTH`                                                                                            | constants | In `miasma.layout`. The page dots                                                                                                                                                                                                                             |
| `RANGE_CONTROL_WIDTH`, `RANGE_CONTROL_GAP`, `TOUCH_MIN`, `CHIP_GAP`, `CHIP_HEIGHT`, `CHIP_WIDTH`, `CHIPS_TOP`, `SIDE_THIRD_WIDTH`            | constants | In `miasma.layout`. History's control and chips, the 48 px minimum touch target, and the 160 px side thirds                                                                                                                                                   |
| `contains(rect, x, y)`                                                                                                                       | function  | In `miasma.layout`. Whether a point lies inside a rectangle                                                                                                                                                                                                   |
| `home_tile_rect(column, row)`, `home_light_tile_rect()`, `verdict_tile_rect(index)`, `history_chip_rect(index)`, `range_segment_rect(index)` | functions | In `miasma.layout`. The rectangle of each tile, chip and control segment                                                                                                                                                                                      |
| `EngineeringScreen(display, pens, screen_width, rows)`                                                                                       | class     | In `miasma.engineering_screen`. Works out where each row's panel, name and lines go. `draw_all()` clears the screen and draws the title, the version and every row, and `draw_row(row_index)` draws one row and returns its rectangle for `partial_update()`. |
| `TITLE`, `MARGIN`, `ROWS_TOP`, `ROW_PADDING`, `ROW_GAP`, `NAME_GAP`                                                                          | constants | In `miasma.engineering_screen`. `Engineering`, and the screen's 12 px margin, row positions and gaps                                                                                                                                                          |
| `draw_verdict_card()`, `draw_verdict_scale()`, `draw_verdict_tile()`                                                                         | functions | In `miasma.components`. The `VerdictCard`, `VerdictScale` and `VerdictTile` recipes                                                                                                                                                                           |
| `draw_metric_tile()`, `draw_settling_meter()`, `draw_light_tile()`                                                                           | functions | In `miasma.components`. The `MetricTile`, `SettlingMeter` and `LightTile` recipes                                                                                                                                                                             |
| `draw_screen_header()`, `draw_paw_dots()`, `draw_notice()`                                                                                   | functions | In `miasma.components`. The `ScreenHeader`, `PawDots` and `Notice` recipes                                                                                                                                                                                    |
| `draw_segmented_control()`, `draw_quantity_picker()`, `draw_quantity_chip()`                                                                 | functions | In `miasma.components`. The `SegmentedControl` and `QuantityPicker` recipes. The pages draw each chip alone, as `draw_quantity_chip()`.                                                                                                                       |
| `draw_history_chart()`, `draw_spectrum_chart()`                                                                                              | functions | In `miasma.components`. The `HistoryChart` and `SpectrumChart` recipes                                                                                                                                                                                        |
| `draw_status_badge()`, `badge_width()`, `draw_readout_panel()`                                                                               | functions | In `miasma.components`. The `StatusBadge` and `ReadoutRow` recipes, and the width that fits the widest of some badge labels                                                                                                                                   |
| `pen_named()`, `capitals_top()`, `count_prose_lines()`                                                                                       | functions | In `miasma.components`. The pen for a token named with underscores, the y that centres bitmap6 capitals on a line, and how many lines some prose wraps to                                                                                                     |
| `NO_WRAP_WIDTH`, `LEVELS`, `VERDICT_WORDS`                                                                                                   | constants | In `miasma.components`. `4096`, a wrap width wider than the screen, the five verdict levels, and their words                                                                                                                                                  |

### Conditions and history

The pages show numbers, not the text of the rows, so each probe publishes what it reads. `miasma.conditions` keeps the latest reading of each quantity from each sensor, in display units. `miasma.history` keeps the last hour and the last day of each quantity. `miasma.monitor` joins the two with the clock that places the history in time, and `miasma.views` works out what each tile, chart and notice shows.

#### Conditions

Three sensors measure temperature, and two measure pressure and humidity, so each quantity has a list of sources, best first:

| Quantity    | Unit  | Sources, best first       | Why                                                              |
| ----------- | ----- | ------------------------- | ---------------------------------------------------------------- |
| pressure    | hPa   | ICP-10125, BME690         | The ICP-10125 is the barometer                                   |
| temperature | `°C`  | BME690, SCD-41, ICP-10125 | The BME690 reads the air. The others report it for compensation. |
| humidity    | %RH   | BME690, SCD-41            | The same                                                         |
| co2         | ppm   | SCD-41                    | The only source                                                  |
| particles   | ug/m3 | PMSA003I                  | The atmospheric PM2.5, the figure for room air                   |
| gas         | kohm  | BME690                    | The gas plate's resistance, and only a reading that is valid     |

A reading is fresh for `STALE_AFTER_MS` of its source, which is about three or four read intervals and at least 10 s: 10 s for the ICP-10125, 15 s for the BME690, 20 s for the SCD-41, and 40 s for the PMSA003I. A quantity takes the first source in its list with a fresh reading. Failing that, it takes the newest reading of any source, which then shows as stale. A reading older than `MISSING_AFTER_MS`, 120 s, is gone, so a sensor that stops answering turns its tile to `--` two minutes later.

Each value from the best source also goes to `record(quantity, value)`, which the application points at the history, so the history of one quantity never mixes two sensors while both work. The PMSA003I's readings stay out of the history while the sensor settles, for 30 s after it starts. `Conditions` also keeps the latest AS7343 reading, the latest strike, the times of up to 200 recent disturbers, and the storm distance, and `take_changes()` returns what changed since the last call.

#### History

`History` keeps six quantities, `QUANTITIES`, each in two rings of means. The minute ring holds the last hour as 60 one-minute means, and the quarter ring holds the last day as 96 quarter-hour means. Both end on the current bucket, whose mean is still running. The buckets line up with the clock, so a minute bucket is `now_s // 60` and a quarter bucket `now_s // 900`.

A quarter's mean is the mean of every reading in it, not of its minute means. A minute with no reading is a missing sample, which a caller sees as None. The rings are `array("f")` with NaN for a missing sample, so a sample costs 4 bytes. A gap of any length costs at most one ring's length of work, and a reading from a clock that stepped back is ignored.

Nothing in `miasma.history` reads a clock. The caller passes `now_s`, which `Monitor` supplies as follows:

- While the clock is not set, `now_s` is the seconds since Miasma started. The header shows `--:--`, the history runs on that time, nothing is saved, and blue light is not judged because Miasma does not know the hour. The reason, `clock not set`, shows on the engineering screen's DS3231 row, because a status never goes in the header.
- When the DS3231's row first copies a good time into the Presto's clock, `Monitor.clock_restored()` switches `now_s` to UTC seconds, empties the history, and loads the history file from the microSD card if it exists, so that the charts and the pressure trend survive a power cut. It logs `history: loaded /sd/miasma-history.json` only when a file existed, and `history: could not load ...` with the reason when the file was bad, which leaves the history empty. The row copies the time at every build, but `clock_restored()` acts only the first time.
- From then on, `Monitor.tick()` saves the history to the card each time a quarter hour closes, and logs `history: saved /sd/miasma-history.json in N ms`. It logs `history: could not save ...` with the reason when the save raises.

The history file is JSON, 6.9 KB with every slot of every quantity full and 6.2 KB when empty. `HistoryStore` is the one place that reads and writes it, and `HISTORY_PATH`, `/sd/miasma-history.json`, the one place that names it. The file lives on the microSD card, never on the flash, because a flash write while the display runs hangs the Presto. The store is disabled unless the application enables it, which `run()` does only once the card has mounted. A disabled store saves nothing and loads nothing, so with no card the history lives in RAM and a restart loses it. A reboot or a power cut loses at most the 15 minutes since the last save. The file goes through `replace_file_text()`, so a power cut during the write leaves the old file or the new. Loading rejects another format, bad JSON, rings of the wrong length, unknown quantities, and buckets ahead of the clock, and leaves the history empty, not half loaded.

The history first went to the flash, as `/history.json`, and the first save hung the Presto, as "Storage and the flash" below describes. The development Presto had no card fitted on 2026-12-17, so its history lives in RAM, and no save to a card has been timed yet.

#### Time

The DS3231 keeps UTC. `miasma.local_time` turns UTC seconds into UK civil time: GMT in winter and British Summer Time, an hour ahead, from 01:00 UTC on the last Sunday of March to 01:00 UTC on the last Sunday of October. That needs no network and no time zone database. The module does its own calendar arithmetic, Howard Hinnant's `days_from_civil` and `civil_from_days`, so it depends on no port's `time.gmtime()`, and the tests run it on the fake clock. `time.time()` holds UTC seconds since 1970 after the DS3231 restore, which the Presto showed on 2026-12-16.

#### What the pages show

Home's precision follows the design system's "Content" rules. A tile's trend compares the latest value with an earlier mean from the history, and shows flat when the change is smaller than a dead band, a figure a little wider than the sensor's own noise.

| Quantity    | Home and History show | Trend compares with                                                            | Flat inside                                     |
| ----------- | --------------------- | ------------------------------------------------------------------------------ | ----------------------------------------------- |
| pressure    | whole hPa             | the quarter-hour mean 3 h ago (`PRESSURE_TREND_QUARTERS`), shown signed to 0.1 | 0.1 hPa                                         |
| temperature | 0.1 `°C`              | the minute mean 15 min ago (`TREND_MINUTES`)                                   | 0.3                                             |
| humidity    | whole %RH             | the same                                                                       | 2                                               |
| co2         | whole ppm             | the same                                                                       | 50                                              |
| particles   | whole ug/m3           | the same                                                                       | 3, or 15% of the earlier mean if that is larger |
| gas         | 0.1 kohm              | the same, on History only                                                      | 5                                               |

The pressure's change sits beside its trend arrow, as `+0.4`. Pressure compares with three hours ago, as forecasters do, and flat starts at the 0.1 hPa where the Met Office's "rising slowly" and "falling slowly" begin.

Home shows one notice at most, in place of its bottom row. It reads `Lots of interference. Move the sensor box away from the Presto.` once the AS3935 reports `INTERFERENCE_DISTURBERS` (30) disturbers within `INTERFERENCE_WINDOW_MS` (10 min), and otherwise, for `LIGHTNING_NOTICE_MS` (15 min) after a strike, `Lightning 12 km away.`, with the strike's own distance, `Lightning overhead.` or `Lightning detected, too far to place.` The interference notice comes first. With the sensor right against the Presto, the AS3935 saw about 4.5 disturbers a second, as "Live readout" above describes.

History's charts keep a fixed scale for each quantity, so the same height always means the same reading. Temperature runs from 10 to 30 °C, humidity from 0 to 100 %RH, CO2 from 400 to 2000 ppm, and PM2.5 from 0 to 50 ug/m3. Pressure varies too little for one scale to suit every day. Its chart keeps a span of `PRESSURE_SPAN_HPA` (30 hPa) on a `PRESSURE_GRID_HPA` (5 hPa) grid, placed to hold the window. It doubles the span when the window is wider than the span less one grid step. Gas resistance has no fixed meaning, so its scale runs from 0 to the next of `GAS_SCALE_STEPS` above the window's highest value. The chart's ends read `-60 min` and `now`, or `-24 h` and `now`, and the line under the value reads `min 996  max 1004  last hour`, or `no readings yet`.

#### Names

| Name                                                                                                                                                                                                                                   | Kind      | Meaning                                                                                                                                                                                                                                                                                                                      |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Conditions(record=None)`                                                                                                                                                                                                              | class     | In `miasma.conditions`. The latest value of each quantity, per source. `record(quantity, value)` gets every value that comes from the best source at the time.                                                                                                                                                               |
| `Conditions.note(quantity, source, value, record=True)`                                                                                                                                                                                | method    | Keeps `value` as `source`'s latest reading, and passes it to the history when it comes from the best source and `record` is True                                                                                                                                                                                             |
| `Conditions.note_icp10125(reading)`, `note_bme690(reading)`, `note_scd41(reading)`                                                                                                                                                     | methods   | Keep a wrapper's reading in display units. The BME690's gas resistance counts only when valid.                                                                                                                                                                                                                               |
| `Conditions.note_pmsa003i(reading, settling_seconds_left)`                                                                                                                                                                             | method    | Keeps the atmospheric PM2.5, and how long the sensor has left to settle. A settling value stays out of the history.                                                                                                                                                                                                          |
| `Conditions.note_as7343(reading)`, `note_as3935_event(event)`, `note_storm_distance(distance_km)`                                                                                                                                      | methods   | Keep the latest light reading, a strike or a disturber, and the storm distance                                                                                                                                                                                                                                               |
| `Conditions.latest(quantity)`, `latest_value(quantity)`                                                                                                                                                                                | methods   | The value to show, as a `Latest` with `value`, `source`, `age_ms` and `stale`, or just its number. None when every reading is older than `MISSING_AFTER_MS`.                                                                                                                                                                 |
| `Conditions.source_readings(quantity)`                                                                                                                                                                                                 | method    | Every source's latest reading of `quantity` as `(source, value, age_ms)`, best source first, leaving out readings older than `MISSING_AFTER_MS`. The telemetry sends them all                                                                                                                                                |
| `Conditions.first_reading_age_ms(quantity)`                                                                                                                                                                                            | method    | How long ago the first reading of `quantity` since start-up arrived, or None before any has. The gas verdict uses it to wait for the plate to settle.                                                                                                                                                                        |
| `Conditions.particles_settling_seconds()`                                                                                                                                                                                              | method    | Whole seconds, rounded up, until the PMSA003I's readings settle, or 0 once they have                                                                                                                                                                                                                                         |
| `Conditions.latest_light()`, `light_is_stale()`                                                                                                                                                                                        | methods   | The latest AS7343 reading, or None after `MISSING_AFTER_MS`, and whether it is older than `LIGHT_STALE_AFTER_MS` (10 s)                                                                                                                                                                                                      |
| `Conditions.latest_strike()`, `latest_strike_age_ms()`, `disturbers_within(window_ms)`, `storm_distance_km()`                                                                                                                          | methods   | What the notices need from the AS3935                                                                                                                                                                                                                                                                                        |
| `Conditions.take_changes()`                                                                                                                                                                                                            | method    | The quantities that changed since the last call, plus `light` and `lightning` for those readings                                                                                                                                                                                                                             |
| `SOURCES`, `STALE_AFTER_MS`, `LIGHT_STALE_AFTER_MS`, `MISSING_AFTER_MS`, `DISTURBER_MEMORY_COUNT`, `LIGHT`                                                                                                                             | constants | In `miasma.conditions`. Each quantity's sources, each source's freshness in ms, the light's, `120_000`, `200`, and `"light"`                                                                                                                                                                                                 |
| `History(quantities=QUANTITIES)`                                                                                                                                                                                                       | class     | In `miasma.history`. Raises ValueError for a quantity it cannot save, a repeat, or none at all.                                                                                                                                                                                                                              |
| `History.add(quantity, value, now_s)`                                                                                                                                                                                                  | method    | Counts a reading in the minute and the quarter that `now_s` falls in. Raises ValueError for an unknown quantity or a value that is not finite.                                                                                                                                                                               |
| `History.advance(now_s)`                                                                                                                                                                                                               | method    | Rolls every quantity forward to `now_s` with no data, so that the time without readings becomes missing samples                                                                                                                                                                                                              |
| `History.hour_samples(quantity, now_s)`, `day_samples(quantity, now_s)`                                                                                                                                                                | methods   | The last 60 minute means, or the last 96 quarter-hour means, oldest first, with None for a missing sample                                                                                                                                                                                                                    |
| `History.minute_mean(quantity, minutes_ago, now_s)`, `quarter_mean(quantity, quarters_ago, now_s)`                                                                                                                                     | methods   | The mean of one earlier minute or quarter, where 0 is the current one so far, or None                                                                                                                                                                                                                                        |
| `History.take_quarter_closed()`                                                                                                                                                                                                        | method    | True once after any roll that closed a quarter, then False until the next. The first reading of a new history, `clear()` and `load_text()` close none.                                                                                                                                                                       |
| `History.clear()`                                                                                                                                                                                                                      | method    | Forgets everything, including the time base                                                                                                                                                                                                                                                                                  |
| `History.to_text()`, `load_text(text, now_s)`                                                                                                                                                                                          | methods   | The whole history as JSON, and back. `load_text()` raises ValueError and leaves the history empty for a file that is not a saved history.                                                                                                                                                                                    |
| `HistoryStore(path=HISTORY_PATH, enabled=False)`                                                                                                                                                                                       | class     | In `miasma.history`. The file that keeps a history across a reboot, on the microSD card. A store is disabled unless the caller enables it, and `run()` enables it once the card has mounted. `save(history)` writes it, and `load(history, now_s)` returns True when it loaded one. A disabled store does neither.           |
| `QUANTITIES`, `MINUTE_S`, `QUARTER_S`, `MINUTE_SLOTS`, `QUARTER_SLOTS`, `HISTORY_PATH`, `SAVE_FORMAT`, `SAVE_DECIMALS`                                                                                                                 | constants | In `miasma.history`. The six quantities, `60`, `900`, `60`, `96`, `/sd/miasma-history.json`, `1`, and the decimals that the file keeps for each quantity                                                                                                                                                                     |
| `Monitor(store=None, wall_clock=None, report=log)`                                                                                                                                                                                     | class     | In `miasma.monitor`. The conditions (`conditions`), their `history`, the clock that places it in time, and the `verdict_memory` that keeps each reading's last level for the verdicts. `store` defaults to a disabled `HistoryStore`. `wall_clock()` defaults to `time.time`. `clock_set` is False until `clock_restored()`. |
| `Monitor.now_s()`                                                                                                                                                                                                                      | method    | UTC seconds once the clock is set, and seconds since start-up until then                                                                                                                                                                                                                                                     |
| `Monitor.clock_restored()`                                                                                                                                                                                                             | method    | Switches the history to UTC, starts it afresh, and loads what was saved before the restart. Passed to `live_readout_rows()` as `on_clock_set`.                                                                                                                                                                               |
| `Monitor.tick()`                                                                                                                                                                                                                       | method    | Moves the history on to now, and saves it to the card when a quarter has closed, the clock is set and the store is enabled. Returns True when it saved. A save that raises is logged, not raised.                                                                                                                            |
| `reading_verdicts(conditions, history, now_s, clock_set, memory)`                                                                                                                                                                      | function  | In `miasma.verdicts`. Every reading's `ReadingVerdict`, in the order of `VERDICT_QUANTITIES`: CO2, PM2.5, gas, light. `now_s` is the history's time, which is UTC when `clock_set` is True.                                                                                                                                  |
| `worst(verdicts)`, `card_view(verdicts)`                                                                                                                                                                                               | functions | In `miasma.verdicts`. The verdict with the worst level, the first of them in a tie, or None. The card that Home and the Verdicts page show for it, or a `Waiting` card while nothing can be judged.                                                                                                                          |
| `light_card(conditions, now_s, clock_set, memory)`, `light_well(conditions)`                                                                                                                                                           | functions | In `miasma.verdicts`. The Light page's card, which keeps all five levels, or a notice when the light cannot be judged, and its well                                                                                                                                                                                          |
| `level_for(value, limits)`                                                                                                                                                                                                             | function  | In `miasma.verdicts`. The first level whose limit holds `value`, or `foul` above them all                                                                                                                                                                                                                                    |
| `ReadingVerdict(quantity, reading, level=None, advice=None, reason="")`, `CardView(level, reason, advice=None)`, `LightWellView(...)`                                                                                                  | classes   | In `miasma.verdicts`. One reading's verdict, a card's contents, and the Light page's well                                                                                                                                                                                                                                    |
| `VerdictMemory()`                                                                                                                                                                                                                      | class     | In `miasma.verdicts`. Keeps each reading's last level, so that `settle(key, level, value, limits, margin_for_limit)` improves a level only once the value is a margin inside the better limit. `forget(key)` drops a reading that has gone. `Monitor.verdict_memory` is the one that the pages use.                          |
| `CO2_LIMITS_PPM`, `PARTICLES_LIMITS_UG_PER_M3`, `CO2_AVERAGE_MINUTES`, `CO2_PERSIST_MINUTES`, `CO2_MARGIN_PPM`, `PARTICLES_AVERAGE_MINUTES`, `PARTICLES_CONFIRM_MINUTES`, `PARTICLES_CONFIRM_MIN_MINUTES`, `PARTICLES_MARGIN_FRACTION` | constants | In `miasma.verdicts`. The limits, averaging windows, confirming windows and margins in the table under "Verdicts"                                                                                                                                                                                                            |
| `LIGHT_FLOOR_MW_PER_M2`, `LIGHT_MARGIN`, `LIGHT_LEVEL_CAP`, `GAS_SETTLE_MS`, `STALE_RANK`, `LEVELS`                                                                                                                                    | constants | In `miasma.verdicts`. The light's floor of 70 mW/m2, its margin of one point, its cap of `stale` on Home and Verdicts, the 30 minutes that the gas plate settles, the rank of `stale`, and the five levels                                                                                                                   |
| `ADVICE`, `LIGHT_CARD_ADVICE`, `LABELS`                                                                                                                                                                                                | constants | In `miasma.verdicts`. The advice for `stale` and worse, the light card's lines at `fresh` and `fair`, and the readings' names                                                                                                                                                                                                |
| `in_blue_light_window(epoch_s)`                                                                                                                                                                                                        | function  | In `miasma.twilight`. Whether blue light counts at this UTC moment. Never without a clock, so None gives False.                                                                                                                                                                                                              |
| `blue_light_window(epoch_s)`                                                                                                                                                                                                           | function  | In `miasma.twilight`. The minutes of the UK day when the window opens and closes, for the day of `epoch_s`                                                                                                                                                                                                                   |
| `civil_twilight_utc_minutes(epoch_s)`                                                                                                                                                                                                  | function  | In `miasma.twilight`. Civil dawn and dusk in minutes after midnight UTC on that day, from NOAA's solar equations. Either is None when the sun never gets 6 degrees below the horizon that day.                                                                                                                               |
| `BLUE_LIGHT_OPENS_FROM_MINUTE`, `BLUE_LIGHT_CLOSES_BY_MINUTE`, `MINUTES_PER_DAY`                                                                                                                                                       | constants | In `miasma.twilight`. `20 * 60 + 30`, `6 * 60`, and `1440`                                                                                                                                                                                                                                                                   |
| `LATITUDE_DEGREES`, `LONGITUDE_DEGREES`, `CIVIL_ZENITH_DEGREES`                                                                                                                                                                        | constants | In `miasma.twilight`. `54.0`, `-2.5`, the nominal point in the middle of Britain, and `96.0`, the sun's zenith angle at civil dusk and dawn                                                                                                                                                                                  |
| `home_header(clock_set, epoch_s)`                                                                                                                                                                                                      | function  | In `miasma.views`. Home's header: the UK time and date, or `--:--` while the clock is not set                                                                                                                                                                                                                                |
| `metric_tile(quantity, conditions, history, now_s)`, `light_tile(conditions)`                                                                                                                                                          | functions | In `miasma.views`. A reading tile, with its trend and whether it is stale or settling, and the light's tile. The light's tile is missing, bright, dark, or unmeasured, because Miasma has no matrix yet.                                                                                                                     |
| `home_notice(conditions)`                                                                                                                                                                                                              | function  | In `miasma.views`. The one notice Home shows in place of its bottom row, or None                                                                                                                                                                                                                                             |
| `history_view(quantity, range_name, conditions, history, now_s)`                                                                                                                                                                       | function  | In `miasma.views`. The History page for one quantity over `hour` or `day`                                                                                                                                                                                                                                                    |
| `chart_scale(quantity, samples)`, `chart_gridlines(quantity, minimum, maximum)`                                                                                                                                                        | functions | In `miasma.views`. The (minimum, maximum) a chart covers, and up to three round values to read off it                                                                                                                                                                                                                        |
| `format_value(quantity, value)`                                                                                                                                                                                                        | function  | In `miasma.views`. A value at its quantity's precision                                                                                                                                                                                                                                                                       |
| `HeaderView`, `TileView`, `LightTileView`, `NoticeView`, `HistoryView`                                                                                                                                                                 | classes   | In `miasma.views`. What each part draws. Two views of the same part compare equal when they would draw the same pixels, so the screen draws a part again only when its view changes.                                                                                                                                         |
| `LABELS`, `UNITS`, `DECIMALS`                                                                                                                                                                                                          | constants | In `miasma.views`. Each quantity's name, unit and decimal places                                                                                                                                                                                                                                                             |
| `PRESSURE_TREND_QUARTERS`, `PRESSURE_FLAT_BELOW_HPA`, `TREND_MINUTES`, `TREND_DEAD_BANDS`, `PARTICLES_DEAD_BAND_FRACTION`                                                                                                              | constants | In `miasma.views`. The trend's windows and dead bands, as the table lists them, and `0.15`, the fraction of the earlier mean that the PM2.5 dead band grows to                                                                                                                                                               |
| `INTERFERENCE_DISTURBERS`, `INTERFERENCE_WINDOW_MS`, `LIGHTNING_NOTICE_MS`                                                                                                                                                             | constants | In `miasma.views`. `30`, `600_000` and `900_000`                                                                                                                                                                                                                                                                             |
| `FIXED_CHART_SCALES`, `CHART_GRIDLINES`, `PRESSURE_SPAN_HPA`, `PRESSURE_GRID_HPA`, `GAS_SCALE_STEPS`                                                                                                                                   | constants | In `miasma.views`. The charts' scales and gridlines                                                                                                                                                                                                                                                                          |
| `uk_local(epoch_s)`, `uk_offset_s(epoch_s)`                                                                                                                                                                                            | functions | In `miasma.local_time`. UK civil time for UTC seconds, as `(year, month, day, hour, minute, second, weekday)` with Monday as 0, and the UK's offset from UTC at that moment                                                                                                                                                  |
| `time_text(local)`, `date_text(local)`                                                                                                                                                                                                 | functions | In `miasma.local_time`. The header's time, `14:32`, and date, `Wed 16 Dec`                                                                                                                                                                                                                                                   |
| `utc_stamp(epoch_s)`, `UNKNOWN_UTC_STAMP`                                                                                                                                                                                              | function  | In `miasma.local_time`. An ISO 8601 UTC time to the second, `2026-12-17T03:15:44Z`, as the card log and the MQTT log relay stamp each line, and what stands in for it before the clock is set                                                                                                                                |
| `epoch_from_civil(year, month, day, hour=0, minute=0, second=0)`, `civil_from_epoch(epoch_s)`, `last_sunday(year, month)`                                                                                                              | functions | In `miasma.local_time`. The calendar arithmetic                                                                                                                                                                                                                                                                              |
| `SECONDS_PER_DAY`, `BST_OFFSET_S`, `SUMMER_TIME_CHANGE_HOUR_UTC`, `SUMMER_TIME_START_MONTH`, `SUMMER_TIME_END_MONTH`, `DAY_NAMES`, `MONTH_NAMES`                                                                                       | constants | In `miasma.local_time`. `86_400`, `3600`, `1`, `3`, `10`, and the names                                                                                                                                                                                                                                                      |

### Verdicts

Home's verdict card shows the worst of four readings' levels, and the Verdicts page shows each reading's own. Each reading takes one of five levels, from `fresh` through `fair`, `stale` and `poor` to `foul`. A reading at `stale` or worse brings one line of advice. Some readings have no level and stay out of the worst: a missing sensor, the PMSA003I while it settles, the gas resistance, light under 10 lux, and the blue share outside the evening and the night. When two readings share the worst level, the first in tile order names it: CO2, PM2.5, gas, then light.

syn delegated the numbers on 2026-12-16, on condition that each rests on a citable source. A research pass with structured reasoning chose them, and the text below says where a figure is Miasma's own choice. The numbers in brackets point to the sources at the end of this section.

| Reading | `fresh` up to | `fair` up to | `stale` up to | `poor` up to | Judged on                                 |
| ------- | ------------- | ------------ | ------------- | ------------ | ----------------------------------------- |
| CO2     | 800 ppm       | 1000 ppm     | 1500 ppm      | 2000 ppm     | the mean of the last 5 one-minute means   |
| PM2.5   | 15 ug/m3      | 49 ug/m3     | 73 ug/m3      | 100 ug/m3    | the mean of the last 15 one-minute means  |
| Light   | 21.7% blue    | 27.4% blue   | 29.2% blue    | 31.9% blue   | the latest reading, in the evening window |

#### CO2

Approved Document F, the SAGE environmental modelling group and SAMHE all take 800 ppm to show a well-ventilated room [2] [3] [4]. Germany's Umweltbundesamt calls under 1000 ppm harmless and over 2000 ppm unacceptable [5], and the Air Quality Expert Group's report for Defra calls under 1000 good [6]. HSE says a room "consistently higher than 1500ppm" has poor ventilation [1]. For naturally ventilated schools, Building Bulletin 101 asks for a daily mean under 1500 ppm and no more than 20 consecutive minutes over 2000 ppm [7].

`poor` and `foul` need every one of the last 20 minutes over the limit, after Building Bulletin 101's 20 minutes and HSE's "consistently". The 5-minute mean follows the Department for Education's advice to wait 5 minutes for a reading to settle [8].

#### PM2.5

15 ug/m3 is the WHO's 2021 24-hour guideline, which covers indoor air too [10]. The other limits are Defra's hourly triggers for a Moderate, High and Very High day in the Daily Air Quality Index: "under 50", "under 74" and "under 101", in whole ug/m3 [11]. Defra's triggers need two hours in a row "to avoid false triggers from short term measurement spikes". Here `poor` and `foul` need the hour's mean, over at least 45 minutes of readings, to reach the same level as the 15-minute mean. Until an hour of history exists, PM2.5 stops at `stale`.

The 15-minute window is Miasma's own choice. An event in the soak log of 2026-12-16 peaked at 271 ug/m3. Its highest 5-minute mean was 143, which reads `foul`. Its highest 15-minute mean was 65, which reads `stale`, and its highest hourly mean was 31, which reads `fair`.

#### Gas

The gas resistance has no level. No source maps a raw metal-oxide resistance to a level. Bosch says the raw signal "is influenced by parameters other than VOC concentration (e.g. humidity level)" [13]. Bosch offers its index only through the closed BSEC library, which Miasma cannot run. The Verdicts tile shows the resistance in kohm, or `settling` for 30 minutes after the first reading while the plate settles. A baseline that learns the room's clean air, as syn suggested in TODO.md, can promote gas later. Logs must first show that it catches real events and stays quiet through showers and cooking.

#### Light

The blue share's limits mark 3300 K, 5300 K, 6500 K and 10000 K, as `frontend/design-system/components/LightScreen/README.md` explains. On 2026-12-17 syn chose to calibrate them on one of their tunable LED lamps, which read 18.3% blue at its warmest, taken as 2700 K, and 29.2% at its coolest, taken as 6500 K. The limits interpolate between the two in mired. The first design's limits, 9%, 17%, 20% and 24% from ideal blackbodies, judged that lamp's warmest light `stale`. syn plans a calibration from the engineering screen, with the curves stored on the card. Brown and others' 2022 consensus wants bright, blue-rich light by day [14]. From at least three hours before bedtime, it wants dim light "depleted in short wavelengths".

The share therefore counts only in an evening window, which `miasma.twilight` works out for each day. The window opens at civil dusk or at 20:30, whichever comes later, and closes at civil dawn or at 06:00, whichever comes earlier, in UK time. Civil dusk and dawn come from NOAA's solar equations at a nominal 54 N, 2.5 W, so the repository names no location. In winter the window runs from 20:30 to 06:00, and in mid-June from about 22:37 to 03:43. 20:30 and 06:00 are Miasma's own choices, from UK Biobank's average sleep onset of 23:45 [15].

Below 10 lux, or 70 mW/m2 over the visible bands, there is no light verdict. Daylight-like light that dim is under the consensus's limit of 10 lux of melanopic equivalent daylight illuminance by definition [16]. On Home and the Verdicts page the light counts as `stale` at worst because no source sets a harm threshold for a blue share. The Light page keeps all five levels at any hour. Outside the window its advice says when the share starts to count, as in `Counts from 20:30`.

#### Margins

A level worsens at once. It improves only once the value is a margin inside the better level's limit, so that a reading on a boundary cannot make the card flicker. The margin is 50 ppm for CO2, 10% of the limit for PM2.5 and one point for the blue share. The margins are Miasma's own choice, the CO2 margin five times the SCD-41's repeatability [9]. `VerdictMemory` keeps each reading's last level.

#### Advice

| Reading | `stale`                  | `poor`                     | `foul`                     |
| ------- | ------------------------ | -------------------------- | -------------------------- |
| CO2     | `Open a window`          | `Open windows wide`        | `Air the whole room now`   |
| PM2.5   | `Find the smoke or dust` | `Find and stop the source` | `Stop the source, air out` |
| Light   | `Use a warmer lamp`      | `Switch to a warm lamp`    | `Dim or warm the lights`   |

The PM2.5 advice names the source first because opening a window is wrong when the smoke is outdoors. NICE's guideline NG149 on indoor air at home backs extractor fans and ventilation for indoor sources [18].

#### Caveats

- The SCD-41 is good to about ±75 ppm at 1000 ppm, mostly as a fixed offset [9]. Its automatic self-calibration assumes that the room sees 400 ppm once a week. A room that is never aired therefore reads low, and the verdict is too kind.
- The PMSA003I read about 40% high outdoors in Barkjohn and others' 2021 comparison [12], and its units differ from one another by ±10 ug/m3 [17]. The US EPA's correction is proven only outdoors on 24-hour means, so Miasma applies none.
- The AS7343 sits on a desk, not at the eye, and its irradiance estimates are good to about a third.
- The PM2.5 figures above come from one room on one day. No log yet holds the gas, CO2, temperature or humidity values over time.

#### Sources

1. HSE, "Using CO2 monitors". <https://www.hse.gov.uk/ventilation/using-co2-monitors.htm>
2. Approved Document F, volume 2, appendix C, 2021. <https://assets.publishing.service.gov.uk/government/uploads/system/uploads/attachment_data/file/1082450/ADF2_revised.pdf>
3. SAGE EMG and SPI-B, "Application of CO2 monitoring", 2021. <https://assets.publishing.service.gov.uk/media/60c2348be90e0743a7a70a2c/S1256_EMG_SPI-B_Application_of_CO2_monitoring_as_an_approach_to_managing_ventilation_to_mitigate_SARS-CoV-2_transmission.pdf>
4. SAMHE, "Interpreting the SAMHE Monitor Readings". <https://samhe.org.uk/resources/monitor-leds>
5. Umweltbundesamt, "Gesundheitliche Bewertung von Kohlendioxid in der Innenraumluft", 2008. <https://www.umweltbundesamt.de/system/files/medien/pdfs/kohlendioxid_2008.pdf>
6. Air Quality Expert Group for Defra, "Indoor Air Quality", 2022. <https://naei.energysecurity.gov.uk/sites/default/files/cat09/2211011000_15062022_Indoor_Air_Quality_Report_Final.pdf>
7. Building Bulletin 101, section 2.4, 2018. <https://www.gov.uk/government/publications/building-bulletin-101-ventilation-for-school-buildings>
8. Department for Education, CO2 monitors how-to guide, 2023. <https://dfecomms.blob.core.windows.net/guidance/CO2HowToGuide2023.pdf>
9. Sensirion, SCD4x datasheet, version 1.7, 2025. <https://sensirion.com/media/documents/48C4B7FB/67FE0194/CD_DS_SCD4x_Datasheet_D1.pdf>
10. WHO, global air quality guidelines, 2021. <https://iris.who.int/server/api/core/bitstreams/b729bbc4-7032-4799-898e-d112faa16f22/content>
11. Defra, "Update on Implementation of the Daily Air Quality Index", table 2, 2013. <https://uk-air.defra.gov.uk/assets/documents/reports/cat14/1304251155_Update_on_Implementation_of_the_DAQI_April_2013_Final.pdf>
12. Barkjohn, Gantt and Clements, Atmospheric Measurement Techniques 14, 4617, 2021. <https://amt.copernicus.org/articles/14/4617/2021/amt-14-4617-2021.html>
13. Bosch Sensortec, BME690 datasheet. <https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme690-ds001.pdf>
14. Brown and others, PLOS Biology 20(3) e3001571, 2022. <https://journals.plos.org/plosbiology/article?id=10.1371/journal.pbio.3001571>
15. UK Biobank actigraphy and sleep timing, SLEEP 47(3), 2024. <https://doi.org/10.1093/sleep/zsad312>
16. CIE, position statement PS 001:2024. <https://files.cie.co.at/Pubs/PS/CIE%20PS%20001_2024%20CIE%20Position%20Statement%20-%20Recommending%20Proper%20Light%20at%20the%20Proper%20Time-3rd%20ed.pdf>
17. Plantower, PMSA003I data manual, version 2.6, 2018. <https://cdn-shop.adafruit.com/product-files/4505/4505_PMSA003I_series_data_manual_English_V2.6.pdf>
18. NICE, NG149, "Indoor air quality at home", 2020. <https://www.nice.org.uk/guidance/ng149/chapter/recommendations>

### Storage and the flash

**Never write to the flash while the display runs.** On 2026-12-17 the first history save to `/history.json` hung the Presto, deployed from flash, at the first quarter-hour boundary, about 10 minutes after boot. Ctrl-C, mpremote and a 1200-baud touch could not reach it, and only a power cycle brought it back.

The cause is the display driver. It runs on the RP2350's second core, and after every frame it calls flash-resident code that drives the ambient LEDs' WS2812 chips, whatever the LEDs are set to (`update_backlight_leds` in [pimoroni/presto's `presto.cpp`](https://github.com/pimoroni/presto)). A flash write while the display runs deadlocks. The log of the first hang, `logs/20261216T235043.log`, ends on a no-timeout call into the SCD-41's driver, which a stuck bus would also explain, so the cause was reproduced the same night. A scratch script under `just run` built a `Presto`, armed the watchdog with `machine.WDT(timeout=8000)`, and wrote a small file to the flash. The first write never returned, and 8 s later the watchdog reset the chip. No file reached the flash.

Two cases stay safe. `count_boot()` writes `/RESTARTS.txt` before `Presto()` builds the display. mpremote's writes, which `just deploy` and `just zero-restarts` make, soft-reset MicroPython first, and that stops the second core.

`miasma.app.run()` therefore calls `mount_sd_card()` and then `forbid_flash_writes()` before it builds the `Presto`. From then on `replace_file_text()` raises `FlashWriteForbiddenError` for any path that is not under `/sd/`, so a mistake raises an error and does not hang the Presto. Everything that Miasma saves while the display runs goes to the microSD card, and the history is the first thing that does.

The card sits on SPI0, with GPIO 34 as SCK, 35 as MOSI, 36 as MISO and 39 as chip select, and that bus never touches the flash. `mount_sd_card()` mounts it at `/sd` through the firmware's frozen `sdcard` driver, as Pimoroni's examples do. It logs `storage: microSD card mounted at /sd` when the card mounts, and otherwise logs why not and returns False: the driver is missing, or the mount failed. A card that is already mounted counts. With no card, `run()` leaves the history store disabled and logs `history: kept in RAM only, because no microSD card is mounted`, so the history lives in RAM and a restart loses it. The development Presto had no card fitted on 2026-12-17: `mount_sd_card()` logged `storage: no microSD card mounted at /sd: OSError: no SD card`. Its history therefore lives in RAM until a card goes in, and no save to a card has been timed yet.

| Name                                                                                            | Kind      | Meaning                                                                                                                                                                     |
| ----------------------------------------------------------------------------------------------- | --------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `mount_sd_card(report=log)`                                                                     | function  | Mounts the microSD card at `SD_MOUNT_POINT` and returns True, or reports why not and returns False. Call it before `forbid_flash_writes()`.                                 |
| `forbid_flash_writes()`                                                                         | function  | Makes `replace_file_text()` refuse every path off the card from now on. Call it before `presto.Presto()`.                                                                   |
| `allow_flash_writes()`                                                                          | function  | Allows flash writes again. Only the tests need it, because nothing stops the display once it runs.                                                                          |
| `flash_writes_forbidden()`                                                                      | function  | Whether `forbid_flash_writes()` has run                                                                                                                                     |
| `on_sd_card(path)`                                                                              | function  | Whether `path` lies under `SD_MOUNT_POINT`                                                                                                                                  |
| `FlashWriteForbiddenError`                                                                      | class     | A `RuntimeError`, raised for a write to the flash while the display runs                                                                                                    |
| `SD_MOUNT_POINT`, `SD_SPI_ID`, `SD_SCK_PIN`, `SD_MOSI_PIN`, `SD_MISO_PIN`, `SD_CHIP_SELECT_PIN` | constants | `/sd`, `0`, `34`, `35`, `36` and `39`                                                                                                                                       |
| `replace_file_text(path, text)`                                                                 | function  | Writes `text` to `path` + `TEMPORARY_SUFFIX`, then renames that file over `path`. The boot count and the history go through it. Raises `FlashWriteForbiddenError` as above. |
| `read_saved_text(path)`                                                                         | function  | Returns what `path` holds, stripped, or None when the file does not exist                                                                                                   |
| `running_from_flash(working_directory=None)`                                                    | function  | True when the working directory is `FLASH_ROOT`. Under `just run` it is `/remote`, a mount of the computer's `src/`, so this is False and nothing may write there.          |
| `FLASH_ROOT`, `TEMPORARY_SUFFIX`                                                                | constants | In `miasma.storage`. `/` and `.new`                                                                                                                                         |

### Boot count

Every boot from flash adds one to a count in `/RESTARTS.txt` on the Presto's flash before the splash screen appears. A brownout, a dip in the supply voltage deep enough to reset the RP2350, shows up as an extra boot, even when nobody saw the screen go blank. A shallower dip leaves the count alone. The RP2350's brown-out detector watches only the chip's 1.1 V core supply and trips at a nominal 0.946 V, according to the [RP2350 datasheet](https://pip-assets.raspberrypi.com/categories/1214-rp2350/documents/RP-008373-DS-4-rp2350-datasheet.pdf). The chip's own regulator makes that supply. Raspberry Pi specifies the regulator for inputs from 2.7 V to 5.5 V. So the 3.3 V rail can fall under the 3.0 V that the PMSA003I's charge pump needs, as "Power" describes, while the RP2350 runs on and counts nothing. Note the count before a soak test and compare it afterwards. `just restarts` prints it. Reading the file stops Miasma, so the recipe then resets the Presto, and that reset counts one more boot.

Power-on, `just reset`, `just deploy`, and a soft reset at the REPL each add one too. Under `just run`, `main.py` runs from the `/remote` mount, and `just run` writes nothing to flash, so those runs are not counted. Each boot reports its count on the serial console.

`count_boot()` writes to the flash, which is safe only because it runs before `Presto()` builds the display, as "Storage and the flash" explains. The new count goes to `/RESTARTS.txt.new` first, and a rename then puts that file in place of the old one. `miasma.storage` does the writing, as "Conditions and history" below describes, because the history's file works the same way. The flash holds a littlefs file system, whose rename replaces a file in one step, so a power cut during the write leaves the previous count. Apart from the word `reset`, which the next paragraph explains, a file that holds anything but a whole number of 0 or more stays as it is. Miasma reports the problem on the serial console and starts anyway, because the count must never stop it from starting.

`just zero-restarts` sets the count to 0 before a soak test. It runs `request_count_reset()` on the Presto, which writes the word `reset` in place of the count, the same way, then resets the Presto. The boot that follows finds the word, writes 0, and reports `boot count in /RESTARTS.txt reset to 0, as requested; this boot is not counted`. The Presto then runs from flash with a count of 0, and its next boot counts 1. The word goes in through the Presto's own code, so a Presto running code from before the recipe fails with `ImportError` and keeps its count. A word left in the file, by a reset that never came, waits for the next boot from flash. `just run` leaves it there. `just restarts` prints `reset` while a reset waits.

The design in "Over-the-air updates" moves the count into its boot stage, because a release there no longer runs from `/`.

| Name                                                                 | Kind      | Meaning                                                                                                                                                                                                                                                                                                               |
| -------------------------------------------------------------------- | --------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `count_boot(path=RESTARTS_PATH, working_directory=None, report=log)` | function  | Counts this boot when the working directory is `FLASH_ROOT`, and reports the result. When `path` holds `RESET_REQUEST`, writes 0 instead, does not count this boot, and returns 0. Otherwise, it returns the new count, or None if nothing was counted. Reports a bad file or a file system error instead of raising. |
| `count_restart(path=RESTARTS_PATH)`                                  | function  | Adds one to the count in `path` and returns it. Raises ValueError for a bad file and OSError when the file system fails.                                                                                                                                                                                              |
| `read_restart_count(path)`                                           | function  | Returns the saved count, or 0 when the file does not exist. Raises ValueError for a file that holds anything but a whole number of 0 or more, a waiting reset request included, and OSError when the file system fails.                                                                                               |
| `request_count_reset(path=RESTARTS_PATH)`                            | function  | Puts `RESET_REQUEST` in `path`, so the next boot from flash sets the count to 0 and does not count itself. `just zero-restarts` calls it.                                                                                                                                                                             |
| `RESTARTS_PATH`, `RESET_REQUEST`                                     | constants | `/RESTARTS.txt`, and `reset`                                                                                                                                                                                                                                                                                          |

### Network

Miasma joins the Wi-Fi network named in `secrets.py`, checks a config file on syn.horse every 10 minutes, and publishes its telemetry and a copy of every console line to the MQTT broker that the config file names. All of it runs from the live readout's loop, in small steps between the sensor rows, so the screen and the sensors keep going while the network waits. Without Wi-Fi credentials in `secrets.py`, `run()` logs `network: off, because secrets.py has no WIFI_SSID and WIFI_PASSWORD`, and the rest runs as before.

#### How it shares the loop

`run_live_readout()` calls `NetworkService.tick()` from its background hook. The hook runs after the screen's idle hook, and only while no row is due. Each tick polls the Wi-Fi link, which never waits, and then takes one step of the network operation in progress or starts the next one that is due. An operation is a Python generator that yields wherever it would wait for the network, so one step lasts only as long as the work in it. The heartbeat counts that work as `network`, and `run()` logs a line of its own after each heartbeat:

```plaintext
Miasma [    173.550] network: wifi up -81 dBm, config checked 1 min ago, mqtt over TLS to test.mosquitto.org for 1 min, 530 messages, telemetry 4 sent, 0 skipped, 526 log lines sent
```

One kind of step still blocks, because nothing can split it: mbedtls does each step of a TLS handshake's arithmetic in one call. With the certificates that Miasma trusts, the longest measured step took 738 ms, and the longest network tick in a run of the whole application took 918 ms.

Name lookups once blocked too. `socket.getaddrinfo()` waits inside lwIP until the name server answers, about 100 ms on 2026-12-17, but at about −85 dBm two lookups of syn.horse failed after 6.4 s each and held the loop for all of it. So `miasma.dns` sends each query itself, from a non-blocking UDP socket to the name server that DHCP gave the Presto, and waits in steps: three tries of 2 s each, with a fresh random query identifier each time. `AddressCache` keeps each server's address for an hour. When a lookup fails, it uses the last good address and asks again after 10 minutes, and a connection that fails marks its address for a fresh lookup but keeps it for that fallback.

syn agreed on 2026-12-17 that a stall of about 2 s every 10 minutes is acceptable, and the stepped design stays inside that. A blocking handshake would not have: it held the loop for up to 5.3 s on the same day, most of it spent waiting for the radio.

A thread is no way round it. MicroPython's `_thread` runs its one extra thread on the RP2350's second core, and the Presto's display driver already runs there. asyncio does not help either because it switches tasks only between calls, and the arithmetic happens inside one.

`NetworkService` abandons an operation that is still running when the Wi-Fi link drops, or after `OPERATION_TIMEOUT_MS`. Closing the operation's generator closes its connection, and the operation counts as failed.

#### Measurements

The development Presto took these figures on 2026-12-17, at about −84 dBm, with nothing else on the radio.

| What                                                               | Time                                                                            |
| ------------------------------------------------------------------ | ------------------------------------------------------------------------------- |
| Joining the Wi-Fi network                                          | 0.5 s to 3 s, then up to 20 s more for DHCP. One attempt found no access point. |
| A name lookup with `socket.getaddrinfo()`, blocking                | About 100 ms, and 6.4 s to 7 s when no answer came                              |
| A blocking TLS handshake to syn.horse                              | 0.9 s to 5.3 s                                                                  |
| The longest step of a stepped handshake to syn.horse               | 628 ms with WE1 trusted, and 1460 ms with the roots alone                       |
| The longest step of a stepped handshake to test.mosquitto.org      | 347 ms to its MQTT port, and 603 ms to its web server                           |
| The first config check, a GET                                      | 1.6 s in 35 steps, the longest 738 ms                                           |
| A later config check, a HEAD                                       | 1.2 s in 22 steps, the longest 701 ms                                           |
| Building the TLS context of 12 certificates                        | 60 ms to 80 ms, and about 27 KB of heap                                         |
| An MQTT connection over TLS, blocking, from name lookup to CONNACK | 2.2 s                                                                           |

Three calls of `ntptime.settime()` timed out on syn's network that evening, although one had worked an hour before.

#### Wi-Fi

`WifiLink` joins the network and keeps the link up. The firmware's `ezwifi.connect()` would do the join, but it runs asyncio to completion with up to 10 attempts of up to 60 s each, so it could hold the loop for minutes. `WifiLink` calls the station interface's `connect()`, which returns at once, and then reads `status()` from the loop, at most every `STATUS_POLL_INTERVAL_MS`, until the link comes up or the join fails. It takes the network's name and password from `secrets.py`, as `ezwifi` does.

A failed join waits `RETRY_DELAYS_MS` before the next attempt, from 5 s up to 5 minutes, and a successful one resets the delay. A join that has not finished after `JOIN_TIMEOUT_MS`, 60 s, counts as failed. A lost link is joined again 5 s later. The log names each failure's reason and each join's signal strength and address, never the network's name or password.

#### HTTPS

The firmware has two HTTP clients, and neither fits. `urllib.urequest` throws the response headers away, and the config check needs the ETag. Both it and `requests` set `tls.CERT_NONE`, so neither checks who answered. `miasma.http_client` sends HTTP/1.1 HEAD and GET requests over `miasma.connection`'s stepped connections, and verifies every https server's certificate.

`miasma.trust` holds the certificates that Miasma trusts. syn.horse sits behind Cloudflare, whose Universal SSL certificates come from Let's Encrypt, Google Trust Services or SSL.com, with Sectigo for backup certificates. Cloudflare picks the authority and may change it at any renewal, so `WEB_TRUST_ANCHORS_PEM` holds the root certificates of all four. Each came from its authority's own site, or from crt.sh, looked up by its SHA-256 fingerprint, and `tests/test_trust.py` checks every certificate against the fingerprints that `TRUST_ANCHOR_FINGERPRINTS` records. None comes from Mozilla's bundle, whose collection is under the Mozilla Public License.

The bundle also holds WE1, the intermediate certificate that issues syn.horse's certificate today. mbedtls then trusts WE1 directly and skips checking its P-384 signature from GTS Root R4, which was the slowest single step of a handshake, at 1460 ms. Anything that WE1 signs, GTS Root R4 already vouches for, so WE1 adds speed and no trust. When syn.horse moves to another issuer, the roots still verify it, more slowly. WE1 expires on 2029-02-20.

mbedtls checks every certificate's dates against the Presto's clock, which reads 2021-01-01 after power-up until the DS3231's row sets it. So `NetworkService` makes no HTTPS request until `Monitor.clock_set` is True and logs `network: waiting for the clock, ...` once while it waits. Without a working DS3231 the network stops there, until network time arrives, as the TODO under "DS3231" says. The firmware's TLS speaks TLS 1.2 only, and has the P-256 curve but not X25519. Both servers offer what it needs.

#### The config file

syn publishes the config file at `https://syn.horse/miasma/config.json`. It is JSON because the firmware parses JSON in C and has no YAML parser:

```json
{
  "mqtt": {
    "topic": {
      "toplevel": "syn.horse/miasma",
      "subtopics": {
        "out": { "telemetry": "telemetry", "logs": "logs" },
        "in": { "commands": "commands" }
      }
    },
    "host": "test.mosquitto.org",
    "ca": "https://test.mosquitto.org/ssl/mosquitto.org.crt",
    "ports": {
      "tcp": { "plaintext": 1883, "tls": 8883 },
      "ws": { "plaintext": 8080, "tls": 8081 }
    }
  }
}
```

`remote/config.example.json` in this repository holds the same file. The `ws` ports are unused because Miasma's MQTT client speaks plain TCP. Miasma ignores keys it does not know, so the file can grow before the code does, and it reads the file the same whether it is pretty or minified.

The first check after start-up fetches the file with a GET. After that, every `CHECK_INTERVAL_MS`, 10 minutes, a HEAD asks for its ETag, the tag that the server gives each version of the file, and only a new ETag brings another GET. The ETag that Miasma keeps is the GET's, because Cloudflare's edge may answer the HEAD and the GET from different copies. A new ETag on the same settings changes nothing.

Each request sends `Cache-Control: no-cache` and `Pragma: no-cache`. On 2026-12-17 Cloudflare still answered such requests from its cache, as `cf-cache-status: HIT` showed, and so it did for a URL with an added query string. The file's own `cache-control: public, max-age=0, must-revalidate` is what makes the edge check with the origin.

A check that fails keeps the settings in use and tries again after `RETRY_DELAYS_MS`, from 30 s up to 10 minutes. A file that does not parse counts as a failure, and so does any status but 200. MicroPython's `json` is looser than the standard: it reads `{"host": }` as `{}` and accepts a trailing comma. So `parse_config()` checks every setting it uses and names the first bad one by its path, such as `mqtt.ports.tcp.tls`.

New settings apply without a restart. New MQTT settings end the session in use, and Miasma connects again with them, as "MQTT" below describes.

#### MQTT

Once the config file names a broker, Miasma keeps an MQTT session with it and publishes two kinds of message, both at QoS 0, which MQTT delivers at most once with no reply:

- The telemetry goes to `<toplevel>/out/telemetry` every `TELEMETRY_INTERVAL_MS`, 30 s, as one compact JSON message, with the first straight after each connection. "Telemetry" below describes it.
- Every console line goes to `<toplevel>/out/logs` as its own message, with the UTC time in front once the clock is set. The serial console and the card log get every line as before, so MQTT is an extra copy.

With the published config file, those topics are `syn.horse/miasma/out/telemetry` and `syn.horse/miasma/out/logs`. The client identifier is `miasma-` and the RP2350's unique ID in hexadecimal, so no two Prestos share one.

The firmware's `umqtt.simple` does not fit inside the loop. Its `connect()` does the whole TLS handshake in one call, which took 2.2 s on 2026-12-17. After every `check_msg()` it puts the socket back into blocking mode with no timeout, so a later publish on a dead link could hold the loop for good, with nothing to reset the Presto. Its callback also never sees a message's retain flag, which the commands need. So `miasma.mqtt` sends and reads MQTT 3.1.1's few packets itself, over `miasma.connection`'s connections. It speaks plain TCP, so the config file's `ws` ports are unused.

`publish()` only adds a packet to the session's outgoing buffer of 16 KB. Each tick of the network service sends what the socket takes, reads what has arrived, and keeps the session alive. MQTT's keepalive asks the client to send something at least every `KEEPALIVE_S`, 60 s. So the session sends a PINGREQ once it has sent nothing for 30 s, and ends when no answer comes within 20 s. A dead link can also fill the socket, which leaves no room for a ping, so the session also ends when queued bytes wait `STALL_TIMEOUT_MS`, 60 s, with none sent.

A TLS write that would block has already built its record, and mbedtls then needs the same bytes again on the next write. It sends the waiting record and reports as written the length it was given, whatever the record held. The first version offered the whole outgoing buffer each time, which had grown in between, and on 2026-12-17 that corrupted the stream: test.mosquitto.org closed the session within seconds of each connection. So the session offers exactly the bytes that blocked until they go.

`miasma.mqtt_link` decides how to connect. syn asked on 2026-12-17 for TLS first and plaintext when TLS fails, because the data is not secret:

1. When the config file gives `mqtt.ca`, fetch that certificate over verified HTTPS, and check that it parses. Without `mqtt.ca`, the broker's certificate must come from one of the authorities in `miasma.trust`.
2. Connect to the TLS port, verifying the broker against that certificate and its name.
3. When the CA cannot be fetched, or the TLS connection fails, connect to the plaintext port at once.
4. When that fails too, wait `RECONNECT_DELAYS_MS`, from 15 s up to 5 minutes, and start again at step 2, keeping the CA.

A session that ends is replaced after 15 s. MicroPython aborts a TCP connection that has not finished closing 10 s after `close()`, and until then a stalled connection's unsent data can fill most of lwIP's packet memory: 8000 bytes in all, of which one connection's send buffer may take 6400. On 2026-12-17 every new socket, TLS, plaintext and DNS alike, failed with `ENOMEM` for those 10 s, so the first delay outlasts them. A plaintext session tries TLS again after `TLS_RETRY_INTERVAL_MS`, an hour, so that one bad moment for TLS does not leave the Presto on plaintext for good. New MQTT settings from the config file end the session, and the link connects with them at once, keeping the CA unless its URL changed. A lost Wi-Fi link ends the session too.

The log relay holds 200 lines while no session is up, which covers start-up and a short outage, and drops the oldest past that. The next batch it publishes starts with a line that counts the dropped ones. The network service publishes up to `LOG_LINES_PER_TICK`, 20, a tick, and none while the session has 4 KB or more waiting to go, so the telemetry always finds room. The AS3935 near a computer reports a disturber every 250 ms or so, and each one is a console line, so the logs topic can carry several lines a second.

On 2026-12-17, at about −85 dBm, the CA fetch took 1.3 s to 10 s and the TLS connection to test.mosquitto.org 0.7 s to 8 s, most of it waiting for the radio. Their longest single steps, measured apart from the application, were 603 ms and 347 ms. One session passed 457 messages in two minutes, then sent nothing for over 30 s while TCP waited out lost packets. The 60 s stall limit lets TCP's retry at about 30 s land. The next run kept one session for its whole two minutes and 530 messages, and from its second minute on, the AS7343's 194 ms read was the slowest thing in the loop.

#### Telemetry

One telemetry message holds everything that `miasma.conditions` knows. For each quantity it gives the value the screen shows, with its unit, source, age in seconds and staleness, and every source's own reading beside it. A quantity with no reading in the last two minutes is null.

The message also holds the AS7343's light, the AS3935's lightning, Miasma's version, the UTC time, which is null until the DS3231 sets the clock, and the seconds since start-up. Values are rounded to each sensor's resolution. MicroPython's `json.dumps()` writes NaN as `nan`, which no JSON reader accepts, so a value that JSON cannot hold becomes null. MicroPython's dictionaries keep no order, so the keys arrive in any order. Here is a message from the development Presto, captured at 20:46 UTC on 2026-12-17 and trimmed to three quantities and six light channels:

```json
{
  "device": "miasma",
  "version": "0.1.0",
  "time": "2026-12-17T20:46:06Z",
  "uptime_s": 90,
  "quantities": {
    "temperature": {
      "value": 27.66,
      "unit": "°C",
      "source": "BME690",
      "age_s": 1,
      "stale": false,
      "sources": {
        "BME690": { "value": 27.66, "age_s": 1 },
        "SCD-41": { "value": 29.47, "age_s": 0 },
        "ICP-10125": { "value": 28.48, "age_s": 0 }
      }
    },
    "co2": {
      "value": 1085,
      "unit": "ppm",
      "source": "SCD-41",
      "age_s": 0,
      "stale": false,
      "sources": { "SCD-41": { "value": 1085, "age_s": 0 } }
    },
    "particles": {
      "value": 0,
      "unit": "ug/m3",
      "source": "PMSA003I",
      "age_s": 4,
      "stale": false,
      "sources": { "PMSA003I": { "value": 0, "age_s": 4 } }
    }
  },
  "particles_settling_s": 0,
  "light": {
    "saturated": false,
    "stale": false,
    "visible_mw_per_m2": 37.007,
    "blue_share": 0.1613,
    "irradiance_mw_per_m2": {
      "F1": 0.564,
      "F2": 1.82,
      "FZ": 3.127,
      "F3": 2.841,
      "F4": 3.298,
      "F5": 1.819
    },
    "gain": 256,
    "integration_time_ms": 50.04
  },
  "lightning": {
    "storm_distance_km": null,
    "disturbers_last_minute": 112,
    "last_strike": null
  }
}
```

`light` is null until the AS7343 has a reading. Its three irradiance figures are null for a saturated reading. `lightning.last_strike` is null until a strike, and then holds `distance_km`, `energy`, `overhead` and `age_s`. The 112 disturbers in a minute came from the AS3935 sitting near a computer, as "Strikes with no storm" explains.

#### Names

| Name                                                                                                                                                                                   | Kind     | Meaning                                                                                                                                                                                                                                                                                                                                     |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `WifiLink(wlan, ssid, password, report=log)`                                                                                                                                           | class    | In `miasma.wifi`. `poll(now_ms)` joins, follows a join, and notices a lost link, never waiting. `connected`, `state`, `joins`, `drops`, `last_failure`, and `status_text()` describe the link                                                                                                                                               |
| `read_credentials(module_name="secrets")`, `open_station()`                                                                                                                            | function | In `miasma.wifi`. The network's name and password, or None when either is missing or empty, and the Presto's station interface                                                                                                                                                                                                              |
| `DOWN`, `JOINING`, `UP`                                                                                                                                                                | constant | In `miasma.wifi`. The link's states                                                                                                                                                                                                                                                                                                         |
| `STATUS_POLL_INTERVAL_MS`, `JOIN_TIMEOUT_MS`, `RETRY_DELAYS_MS`                                                                                                                        | constant | In `miasma.wifi`. `500`, `60_000`, and the delays from 5 s to 5 minutes between failed joins                                                                                                                                                                                                                                                |
| `STAT_IDLE`, `STAT_CONNECTING`, `LINK_NO_ADDRESS`, `STAT_GOT_IP`, `STAT_CONNECT_FAIL`, `STAT_NO_AP_FOUND`, `STAT_WRONG_PASSWORD`, `FAILURE_REASONS`                                    | constant | In `miasma.wifi`. The CYW43's link states, as `status()` returns them, and the words for each failure. The firmware names all but 2, joined but waiting for DHCP                                                                                                                                                                            |
| `NetworkError`                                                                                                                                                                         | class    | In `miasma.connection`. An `OSError` whose message names what failed                                                                                                                                                                                                                                                                        |
| `AddressCache(resolve=resolve_steps, name_server=name_server, report=log)`                                                                                                             | class    | In `miasma.dns`. `address_steps(host, port)` and `ip_steps(host)` look a server up in steps and keep its address for `ADDRESS_LIFETIME_MS`, an hour. A failed lookup falls back on the last address and asks again after `FAILED_LOOKUP_RETRY_MS`, 10 minutes. `expire(host)` marks an address for a fresh lookup after a failed connection |
| `resolve_steps(host, server, port=DNS_PORT, new_socket=None, random_bytes=os.urandom)`                                                                                                 | function | In `miasma.dns`. A generator that asks `server` for `host`'s IPv4 address over UDP, `ATTEMPTS` times of `ATTEMPT_TIMEOUT_MS` each, and returns the first address. An address needs no lookup                                                                                                                                                |
| `build_query(query_id, host)`, `parse_response(data, query_id, host)`, `name_server()`, `is_ipv4_address(host)`                                                                        | function | In `miasma.dns`. RFC 1035's query and answer, kept apart for the tests, and the name server that DHCP gave the Presto. The parser follows compressed names, and refuses one that points round in a loop                                                                                                                                     |
| `DnsError`, `DNS_PORT`, `ATTEMPTS`, `ATTEMPT_TIMEOUT_MS`, `ADDRESS_LIFETIME_MS`, `FAILED_LOOKUP_RETRY_MS`                                                                              | class    | In `miasma.dns`. A name that did not resolve, `53`, `3`, `2_000`, `3_600_000`, and `600_000`                                                                                                                                                                                                                                                |
| `open_connection(host, port, tls_context=None, addresses=None, new_socket=None, new_poll=None)`                                                                                        | function | In `miasma.connection`. A generator that looks the host up through `miasma.dns`, opens a non-blocking TCP connection within `CONNECT_TIMEOUT_MS`, and wraps it in TLS for `host` when given a context. It returns a `Connection`                                                                                                            |
| `Connection`                                                                                                                                                                           | class    | In `miasma.connection`. `write_some(data)` returns how many bytes went, 0 while full or handshaking. `read_some(size)` returns None while nothing has arrived, and b"" at the end. `close()`                                                                                                                                                |
| `send_all(connection, data, timeout_ms=SEND_TIMEOUT_MS)`                                                                                                                               | function | In `miasma.connection`. A generator that sends every byte, within 20 s                                                                                                                                                                                                                                                                      |
| `run_steps(steps, limit)`                                                                                                                                                              | function | In `miasma.connection`. Runs an operation to its end, for scripts and tests. Never call it from the loop                                                                                                                                                                                                                                    |
| `http_request(method, url, tls_context=None, max_body_bytes=MAX_BODY_BYTES, addresses=None, connect=open_connection)`                                                                  | function | In `miasma.http_client`. A generator that sends one HEAD or GET and returns an `HttpResponse`, waiting up to `RESPONSE_TIMEOUT_MS`, 20 s, for the answer. It always closes the connection                                                                                                                                                   |
| `HttpResponse`                                                                                                                                                                         | class    | In `miasma.http_client`. `status`, `reason`, `headers` by lower-case name, `body`, and `header(name)` in any case                                                                                                                                                                                                                           |
| `ResponseReader(method, max_body_bytes)`, `parse_url(url)`, `build_request(method, host, port, target, scheme)`                                                                        | class    | In `miasma.http_client`. The parts of a request, kept apart so the tests can check them. The reader handles a Content-Length, chunks, and a body that runs to the end of the connection                                                                                                                                                     |
| `HttpError`, `MAX_HEADER_BYTES`, `MAX_BODY_BYTES`                                                                                                                                      | class    | In `miasma.http_client`. A response that breaks HTTP/1.1 or runs past `8_192` bytes of headers or `16_384` of body                                                                                                                                                                                                                          |
| `tls_context(certificates_pem)`, `web_tls_context()`                                                                                                                                   | function | In `miasma.trust`. A context that requires a verified chain and checks the server's name, and the one for the web, built once from `WEB_TRUST_ANCHORS_PEM`                                                                                                                                                                                  |
| `WEB_TRUST_ANCHORS_PEM`, `TRUST_ANCHOR_FINGERPRINTS`                                                                                                                                   | constant | In `miasma.trust`. WE1 and 11 roots, and each one's name and SHA-256                                                                                                                                                                                                                                                                        |
| `parse_config(text)`                                                                                                                                                                   | function | In `miasma.remote_config`. Returns a `RemoteConfig`, or raises `ConfigError` naming the first bad setting                                                                                                                                                                                                                                   |
| `RemoteConfig`, `MqttSettings`                                                                                                                                                         | class    | In `miasma.remote_config`. The settings, compared by value. `MqttSettings` holds `host`, `plaintext_port`, `tls_port`, `ca_url`, which is None when the file has no `ca`, and the three full topics                                                                                                                                         |
| `ConfigPoller(url=CONFIG_URL, report=log)`                                                                                                                                             | class    | In `miasma.remote_config`. `config` and `etag` in use, `due()`, `check_steps(request=http_request)`, which returns new settings or None, `check_succeeded()`, and `check_failed()`                                                                                                                                                          |
| `CONFIG_URL`, `CHECK_INTERVAL_MS`, `RETRY_DELAYS_MS`, `MAX_CONFIG_BYTES`                                                                                                               | constant | In `miasma.remote_config`. The file's address, `600_000`, the delays from 30 s to 10 minutes after a failed check, and `16_384`                                                                                                                                                                                                             |
| `NetworkService(wifi, clock_ready, poller=None, request=http_request, on_config=None, report=log, mqtt=None, telemetry=None, log_relay=None)`                                          | class    | In `miasma.network_service`. `tick()` runs one step of the network's work and serves the MQTT session, `status_text()` sums it up for the heartbeat with the slowest tick since the last one, and `operation_name` names the operation in progress. `telemetry()` returns the telemetry's bytes, and `log_relay` holds the console's lines  |
| `OPERATION_TIMEOUT_MS`, `describe_error(error)`                                                                                                                                        | constant | In `miasma.network_service`. `60_000`, and an error's type and message on one line                                                                                                                                                                                                                                                          |
| `LOG_LINES_PER_TICK`, `LOG_HIGH_WATER_BYTES`                                                                                                                                           | constant | In `miasma.network_service`. `20` log lines at most a tick, and none while the session has `4_096` bytes or more waiting                                                                                                                                                                                                                    |
| `MqttSession(connection, client_id, keepalive_s=KEEPALIVE_S)`                                                                                                                          | class    | In `miasma.mqtt`. `establish_steps()` sends CONNECT and waits for CONNACK. `publish(topic, payload, retain=False)` queues a QoS 0 message and returns False when the buffer is full. `service()` sends, reads, pings, and returns the other packets that arrived. `pending_bytes`, `published`, `is_open`, and `close()`                    |
| `connect_packet(client_id, keepalive_s)`, `publish_packet(topic, payload, retain=False)`, `pingreq_packet()`, `disconnect_packet()`, `encode_remaining_length(length)`, `PacketReader` | function | In `miasma.mqtt`. MQTT 3.1.1's packets, and a reader that hands out whole packets as `(first byte, body)` however the bytes arrive                                                                                                                                                                                                          |
| `MqttError`                                                                                                                                                                            | class    | In `miasma.mqtt`. A `NetworkError` for a broker that refused the session, broke the protocol, stopped answering, or let nothing be sent                                                                                                                                                                                                     |
| `KEEPALIVE_S`, `CONNACK_TIMEOUT_MS`, `PING_TIMEOUT_MS`, `STALL_TIMEOUT_MS`, `OUTGOING_LIMIT_BYTES`, `MAX_PACKET_BYTES`, `WRITE_CHUNK_BYTES`, `CONNACK_REFUSALS`                        | constant | In `miasma.mqtt`. `60`, `15_000`, `20_000`, `60_000`, `16_384`, `16_384`, `1_024`, and the words for CONNACK's refusals                                                                                                                                                                                                                     |
| `MqttLink(client_id, report=log, request=http_request, connect=open_connection, make_tls_context=tls_context, web_context=web_tls_context)`                                            | class    | In `miasma.mqtt_link`. `apply_settings(settings)`, `next_operation()`, which returns `(name, steps, finished, failed)` or None, `publish(topic, payload)`, `service()`, `drop(reason, reconnect_delay_ms)`, `status_text()`, and `settings`, `session`, `transport`, `connects` and `drops`                                                 |
| `RECONNECT_DELAYS_MS`, `TLS_RETRY_INTERVAL_MS`, `MAX_CA_BYTES`                                                                                                                         | constant | In `miasma.mqtt_link`. The delays from 15 s to 5 minutes after a session or a round that failed, an hour on plaintext before trying TLS again, and `8_192`                                                                                                                                                                                  |
| `LogRelay(wall_clock=None)`                                                                                                                                                            | class    | In `miasma.log_relay`. A console sink: `add(line)` keeps a stamped line, `take(count)` hands lines out, oldest first, after a count of dropped ones, and `give_back(lines)` puts back what the session had no room for. `clock_set` and `waiting`                                                                                           |
| `BUFFER_LINES`                                                                                                                                                                         | constant | In `miasma.log_relay`. `200`, the lines kept while no session is up                                                                                                                                                                                                                                                                         |
| `telemetry_document(conditions, uptime_s, epoch_s)`, `telemetry_payload(conditions, uptime_s, epoch_s)`                                                                                | function | In `miasma.telemetry`. The telemetry message as a dictionary, and as compact JSON in UTF-8                                                                                                                                                                                                                                                  |
| `TELEMETRY_INTERVAL_MS`, `TELEMETRY_DECIMALS`                                                                                                                                          | constant | In `miasma.telemetry`. `30_000`, and the decimal places for each quantity                                                                                                                                                                                                                                                                   |

## Over-the-air updates

The finished Presto goes to Mog, half a country away from syn, so a bug fix has to reach it over Wi-Fi. This section is the design for that. Nothing in it is built. Miasma has no update code, no release recipe, and no server, and "Open decisions" lists what syn still has to choose.

In outline, the Presto asks a web server for a signed list of the files in the newest release. It downloads the files it lacks into a new directory, and it never touches the release it is running. A small boot stage, which no update ever replaces, starts the new release on trial and returns to the last good one if the trial fails.

### What MicroPython already has

MicroPython has three mechanisms of its own, and none of them fits.

- The package installer, [`mip`](https://docs.micropython.org/en/latest/reference/packages.html), comes closest. A package index names each file by a shortened SHA-256 hash, and `mip` skips a file whose hash already matches, so it fetches only what changed. Its [source](https://github.com/micropython/micropython-lib/blob/ee4bb8ff139e24c42b739935fbd8ec7c4d061e02/micropython/mip/mip/__init__.py) shows the rest. It writes each file straight over the old one, never checks what it downloaded, and reports a failure as "Package may be partially installed".
- WebREPL copies files to a device over Wi-Fi, so the computer has to open a connection to the Presto. A home router refuses that from outside unless someone forwards a port or sets up a VPN.
- The ESP32 port can replace its own firmware over the air, through [`esp32.Partition`](https://docs.micropython.org/en/latest/library/esp32.html). The rp2 port, which the Presto runs, has nothing like it. The RP2350's boot ROM does have the idea built in. It can hold two firmware partitions, and its "try before you buy" boot reverts unless the new firmware confirms itself within 16.7 seconds, as Raspberry Pi's [update example](https://github.com/raspberrypi/pico-examples/blob/master/pico_w/wifi/ota_update/README.md) shows. MicroPython cannot use it. [Issue 16307](https://github.com/micropython/micropython/issues/16307), which asks for it, was still open on 2026-12-15. A [Raspberry Pi forum thread](https://forums.raspberrypi.com/viewtopic.php?t=387146) got MicroPython to boot from a partition only by patching `rp2_flash.c` and building its own firmware, and Pimoroni's image is not built that way.

Five community libraries update a device's Python files. The table comes from reading each one's source on 2026-12-15.

| Library                                                                        | How it updates                                                                                                                                                 | Why it does not fit                                                      |
| ------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| [Senko](https://github.com/RangerDigital/senko)                                | Fetches each listed file from GitHub, compares SHA-1 hashes, and overwrites the local files that differ                                                        | It replaces the running files one at a time                              |
| [micropython-ota-updater](https://github.com/rdehuyss/micropython-ota-updater) | Reads the newest release tag from GitHub, downloads that tag into `next/`, deletes `main/`, then renames `next/` to `main/`                                    | A power cut between the delete and the rename leaves no application      |
| [ugit](https://github.com/turfptax/ugit)                                       | Compares the hash of every file with a GitHub branch, downloads each changed file to a temporary name and swaps it in, and deletes files that the branch lacks | Each file is safe but the set is not, and every push to the branch ships |
| [micropython_ota](https://github.com/olivergregorius/micropython_ota)          | Reads a version file from a web server, downloads a fixed list of files into `tmp/`, then copies each over the original                                        | It checks no hashes, and a power cut during the copy leaves a mixed set  |
| [kevinmcaleer/ota](https://github.com/kevinmcaleer/ota)                        | Reads a version number from GitHub and replaces one file                                                                                                       | It updates a single file                                                 |

None of the five goes back by itself when new code fails, and none checks who published an update. ugit alone keeps the old files. Its `safe_pull_all()` copies them into one backup file first, which leaves out binary files such as PNGs, and someone has to call `restore()` at the REPL. Two of their ideas are worth keeping. `mip` and ugit both work from a list of hashes and fetch only the files that differ. micropython-ota-updater notices an update while the application runs and installs it at the next boot, before the application starts.

MQTT, which the block diagram plans for reporting, can tell the Presto to check now and can carry its status back, but the files still have to come from a web server. A small computer on the Presto's USB port, running mpremote, can do everything that syn's desk can, a firmware flash included. It also brings back the Linux box and the SD card that "Background" set out to remove.

### What the design has to survive

Seven facts about this build decide the design.

1. The power can go at any moment, because the build has no battery, as "Power" says. An update that replaces the running files one by one leaves a mixed set after a power cut, so the release that is running must never change.
2. A crash freezes Miasma. It prints a traceback and stops, as "Device workflow" says, and nothing restarts it. An updater inside the application stops with it.
3. The Presto has to get itself out of a bad release without a USB cable, because syn is not on site.
4. The Presto sits behind a home router. It can open connections and cannot receive them, so it has to ask for updates, as syn first proposed.
5. HTTPS proves nothing here. The firmware's frozen `requests` module [turns certificate checking off](https://github.com/micropython/micropython-lib/blob/ee4bb8ff139e24c42b739935fbd8ec7c4d061e02/python-ecosys/requests/requests/__init__.py), and `mip` downloads through it. An update is code that runs on Mog's home network, so the Presto has to check who published it some other way.
6. A network call blocks the main loop. SparkFun's library gives the host only about 1 s to read a lightning event, so the live readout polls the AS3935 every 250 ms. "Network" describes how the config check shares the loop, in steps of up to about 740 ms. A release of about 480 KB is many times the size of the config file, so its download would hold the loop for far longer. Wi-Fi also adds load to the 3.3 V rail, which the TODO in "Power" has yet to measure.
7. A write to the flash while the display runs hangs the Presto, as "Storage and the flash" explains. An install writes files, so it must run before `Presto()` starts the display, or after something has stopped it. The updater cannot write to the flash from the monitor's loop.

### Releases and the boot stage

The flash holds whole releases side by side, and a boot stage chooses one.

```plaintext
/main.py                the boot stage, which chooses a release and starts it
/secrets.py             Wi-Fi credentials, the update address, and the update key
/RESTARTS.txt           the boot count
/factory/               the release that `just deploy` wrote over USB
/releases/14/           a release installed over the air
/releases/15.partial/   a release that is still downloading
```

A release holds everything the application needs. That is the `miasma` package, `images/`, and a `lib/` directory with the four third-party drivers. Those drivers come from `stubs/drivers/`, which already holds the commits that the logic tests run, so `just mip` drops out of setting up a device. A release is about 480 KB with the pages, 63 KB of it the splash PNG. The flash had about 14 MB free on 2026-12-15, so several releases fit.

A release directory is complete or it does not count. An install builds the release under a name that ends in `.partial`. It reads every file back and checks its hash, and only then gives the directory its real name, with one rename. The boot stage ignores a `.partial` directory. Nothing ever changes a file inside a finished release.

The boot stage is the device's `/main.py`. No update replaces it, because a bad copy leaves nothing to recover with, so it has to stay small enough to test in full. It does four jobs:

1. It counts the boot. `count_boot()` moves here, because the boot stage is the only code that still runs from `/`.
2. It chooses a release. A release on trial comes first if one is waiting, then the last confirmed release, then the release confirmed before it, then the factory release.
3. It starts the watchdog, a hardware timer that resets the RP2350 unless code keeps restarting its count.
4. It makes the release's directory the working directory, starts the release, and catches any exception that the release raises. It then saves the last line of the traceback and resets the Presto, which turns today's frozen screen into a reboot. `KeyboardInterrupt` is the exception to that. mpremote stops a running program with Ctrl-C, which raises it, so the boot stage lets it through to the REPL. A boot stage that resets on Ctrl-C locks every recipe out.

The boot stage keeps its state in one small file. The file records which release is confirmed, which is on trial, and which sequences the boot stage has rejected. The boot stage replaces that file the way `count_boot()` replaces `/RESTARTS.txt`, by writing a new file and renaming it over the old one. Only the boot stage reads or writes the file. A release asks the boot stage to record a change, so the two share a few function calls and no file format. That interface can never change once a device has left, so keep it as small as it can be.

Today's code depends on the working directory in three ways. `miasma.app` opens `images/splash.png` relative to it, so the boot stage has to change into the release's directory. `ezwifi` imports `secrets`, which stays in `/`. On the Presto, `sys.path` is `['', '.frozen', '/lib']`, and its first entry means the working directory, so the boot stage has to add `/` behind the release. It also has to add the release's own `lib/` ahead of `/lib`, so that a driver left by `just mip` cannot shadow the release's copy.

### The manifest

The server holds one small text file for each device, the manifest, and every file of every release under its SHA-256 hash.

```plaintext
https://updates.example/mog/manifest      the newest release for Mog's Presto
https://updates.example/blobs/<sha256>    one file's contents, named by its hash
```

The manifest's first line is its signature, which "Authenticity" explains, and the rest is JSON:

```json
{
  "sequence": 15,
  "version": "0.2.0",
  "commit": "7ad1652",
  "firmware": "b96a8cbe3ff0b22213141e3d3810e8217a288b89",
  "files": [
    { "path": "miasma/app.py", "size": 1462, "sha256": "…" },
    { "path": "images/splash.png", "size": 63050, "sha256": "…" },
    { "path": "lib/ds3231_gen.py", "size": 4902, "sha256": "…" }
  ]
}
```

| Field               | Meaning                                                                                                                                                                                                                                                          |
| ------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sequence`          | A whole number that only goes up. The Presto installs a manifest only when its sequence is higher than any it has run or rejected. To go back to older code, publish it again under a new sequence.                                                              |
| `version`, `commit` | `miasma.VERSION` and the git commit that the release was built from, for the report and the screen                                                                                                                                                               |
| `firmware`          | The firmware that the release was tested on, as the value of its `version.PIMORONI_PICO_SHA`. "The Presto" explains that this constant holds the Presto repository's commit, so it names the firmware release. The Presto refuses a manifest that names another. |
| `files`             | Every file in the release, with its size and its SHA-256 hash                                                                                                                                                                                                    |

A change in the sequence is the flag that syn first proposed, and the file list does the rest. The list names every file in the release, never the changes since the release before. The Presto compares it with the release it is running, copies the files whose hashes it already holds, and downloads the others. The comparison works from any release to any other, and it carries on from where a power cut stopped it. A list of changes from one version to the next breaks the first time the Presto skips a version.

The Presto refuses an absolute path, a path that contains `..`, and a path that names `secrets.py`.

Publish the blobs first and the manifest last, so that the Presto never reads a manifest whose files are not there yet.

### Authenticity

The manifest's first line is an [HMAC-SHA256](https://www.rfc-editor.org/rfc/rfc2104) of every byte after it, in hexadecimal. The key is a long random string that exists in two places, the device's `secrets.py` and syn's own key store. This repository is public, so the key never goes into it.

The Presto computes the same HMAC and refuses the manifest when the two differ. The manifest carries the hash of every file, so a manifest that passes vouches for all of them. The Presto checks each file's hash twice, as it downloads the file and again when it reads the file back from flash. The rule that the sequence must rise stops anyone from replaying an older signed manifest.

The firmware has what the check needs. `hashlib.sha256` is built in, and HMAC is a dozen lines on top of it, with test vectors in [RFC 4231](https://www.rfc-editor.org/rfc/rfc4231). A public-key signature has no such support, because `cryptolib` offers only AES. syn holds both ends of each device's key, so a shared key protects as much as a signature does.

Signing the content also removes the need to trust the connection. Certificate checking brings two ways to lock the device out for good. MicroPython 1.29.0's [TLS configuration](https://github.com/micropython/micropython/blob/v1.29.0/extmod/mbedtls/mbedtls_config_common.h) checks a certificate's dates against the Presto's clock, which reads 2021-01-01 until the DS3231 or `ntptime` sets it. A certificate authority pinned on the device can also expire or change while the device is out of reach. Whether `tls` can verify a certificate at all on this firmware is untested.

### Checks and installs

A release checks for an update in two places.

- At every boot, before the sensors start, it joins Wi-Fi, fetches the manifest, and installs a newer release if there is one. Nothing else runs yet, so the install costs no readings. A release whose monitor crashes still reaches this check on its next boot, where a fix can replace it. If Wi-Fi does not come up within a set time, the monitor starts without the check.
- While the monitor runs, it fetches the manifest every few hours. If the sequence has risen, it resets the Presto, once for that sequence, and the check at boot does the install. The fetch blocks the main loop, and the AS3935 can lose an event in that time, which is why the interval is hours.

The install writes the flash, so it has to run before `miasma.app.run()` builds the `Presto`, or after the display has stopped. The manifest fetch in the monitor's loop writes nothing, so it is safe there. The updater is part of the release, so an update can fix it. The install runs in this order:

1. Fetch the manifest, and check its signature, its sequence, its firmware, and its paths. Check that the flash has room.
2. Create `/releases/<sequence>.partial/`, or carry on with one that a power cut left behind.
3. For each file, keep a copy that is already there with the right hash, or copy it from the running release, or download its blob. Hash the bytes as they arrive, and feed the watchdog between chunks.
4. Read every file back from flash, and check its size and its hash.
5. Rename the directory to `/releases/<sequence>/`.
6. Ask the boot stage to put the release on trial, then reset.

A power cut before the rename leaves a `.partial` directory, and the next boot carries on from it. A cut after the rename leaves a finished release that nothing has chosen, and the next check chooses it without a download. A cut while the boot stage records the trial leaves either the old state file or the new one. The release that was running is intact in every case.

### Trial boots and rollback

A new release has to prove itself before the Presto relies on it.

1. A release that has just been installed starts on trial with three boots. The boot stage uses one up, on flash, before each start.
2. The boot stage confirms a release on trial once two things are true. The release has run for ten minutes. The release has also told the boot stage that it fetched a manifest and checked its signature, with its own code.
3. A confirmed release is the one that boots from then on. The release confirmed before it stays on flash as the fallback.
4. The boot stage rejects a release on trial that uses up its three boots, or that runs for 24 hours without being confirmed. It resets and starts the last confirmed release.
5. The boot stage also rejects a confirmed release that fails to stay up for ten minutes on three boots in a row. It then starts the release confirmed before that one, and after that the factory release.
6. A rejected sequence never runs again. The fix is always a new sequence.
7. The factory release is never rejected, because nothing sits below it.

The manifest fetch in the second rule matters most. A release whose networking is broken can read every sensor and still never receive another update, so no later release can reach it with a fix. The previous release did reach the server, which is how the new one arrived, so going back restores the way in.

The boot stage measures the ten minutes and the 24 hours with a timer of its own, so that a release cannot skip them by mistake. The three boots, the ten minutes, and the 24 hours are first guesses.

These rules can reject a good release. Three power cuts inside ten minutes do it, and so does a day without the internet during a trial. The cost is small. The Presto keeps running the release before, and syn publishes the same files under a new sequence.

After a release is confirmed, the updater deletes every release except the factory release, the confirmed release, and the one confirmed before it.

### The watchdog

A crash raises an exception, which the boot stage catches. A hang raises nothing, so the boot stage also starts the RP2350's watchdog with `machine.WDT`. The release feeds the watchdog, which restarts its count, from its main loop and from every wait before the loop starts. Today the splash screen waits up to 10 s, and the sensor check screen holds for up to 10 s after its checks, so start-up alone outlasts the timeout unless those waits feed it. The watchdog resets the Presto when a release stops feeding it.

The longest timeout on the RP2350 is [16,777 ms](https://github.com/pimoroni/micropython/blob/feature/presto-wireless-august-2026/ports/rp2/machine_wdt.c). No stretch between two feeds may outlast that timeout, so every long wait has to feed the watchdog as it goes. `ezwifi`'s `connect()` can wait 60 seconds ten times over, and a download can outlast the timeout too. The updater therefore feeds the watchdog between its polls of the connection and between chunks, and gives every socket a timeout shorter than the watchdog's.

Nothing can stop the watchdog once it runs. If it keeps counting through mpremote's interrupt and soft reset, which is untested, it cuts off every recipe that talks to a Presto booted this way after 16.7 seconds. Those recipes include `just backup`, `just restarts`, `just deploy`, and `just run`. The boot stage therefore needs a service setting that leaves the watchdog off. The bench Presto keeps the service setting on, so its watchdog stays off, and Mog's Presto leaves with the setting off and its watchdog running. Someone who visits Mog's Presto with a USB cable turns the setting on first, and that one write has to fit inside the 16.7 seconds.

`machine.reset_cause()` cannot tell a hang from a crash. On MicroPython 1.29.0's rp2 port, [`machine.reset()` reboots through the watchdog](https://github.com/micropython/micropython/blob/v1.29.0/ports/rp2/modmachine.c), and the port reports only two causes, power-on and watchdog. A hang, a crash that the boot stage caught, the updater's own reset, and `just reset` therefore all read as a watchdog reset. A power cut is the one case that ought to read differently, and nobody has checked that on the Presto.

### Reporting

syn cannot see the screen or the serial console, so the Presto has to say what it is running. Each request for the manifest carries a report in its query string. The report gives the sequence that is running, and whether that release is the factory release, on trial, or confirmed. It also gives the boot count, and the last rejected sequence with its saved traceback line. Whatever serves the manifest has to keep those requests where syn can read them, which is a requirement on the hosting.

The sensor check screen shows the version and the sequence too, so that Mog can read them out. The MQTT link in the block diagram can carry the same report once it exists.

### What an update cannot fix

- The firmware. "Update the firmware" needs the **BOOT** button and a computer on the USB port, so the Presto stays on the firmware it left with until someone visits it.
- The boot stage and the factory release. Nothing sits below them, so nobody can fix a fault in either from a distance.
- `secrets.py`. No release contains it, so no update can change the Wi-Fi name or password. If Mog's network changes, the Presto drops off it, and only a USB cable brings it back. "Open decisions" lists ways round that.
- Hardware and power.

### What changes in the workflow

| Recipe               | Change                                                                                                                                                                                                                                                                                                                                                            |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `just deploy`        | Writes the boot stage to `/main.py`, `src/secrets.py` to `/secrets.py`, and the rest of `src/` with the drivers to `/factory/`. It stays a USB job that needs `just backup` first.                                                                                                                                                                                |
| `just run`           | None. It runs `src/main.py` from `/remote` without the boot stage, so it never starts the watchdog. On a Presto that the boot stage started with the service setting off, the watchdog that is already running may still cut it off, as "The watchdog" explains. The update checks are part of the release, so the release has to keep them off under `just run`. |
| `just release`       | New. It runs `just check`, refuses a checkout with uncommitted changes, builds and signs the manifest, uploads the blobs, and uploads the manifest last. Its script lives in `host/`.                                                                                                                                                                             |
| `just zero-restarts` | Has to change. mpremote soft-resets the Presto and runs the recipe's import of `miasma.restarts` from `/`, and no release lives there. The boot stage also takes over the count, and with it the code that reads `RESET_REQUEST`. `just soak` runs this recipe.                                                                                                   |
| `just mip`           | No longer part of setting up a device, because each release carries its drivers                                                                                                                                                                                                                                                                                   |

Publishing a release writes to the flash of a device that nobody can reach, so it needs more care than `just deploy`.

### Before the Presto leaves

Build the design in this order, because each step is useful without the next.

1. Wi-Fi and network time, the TODO under "DS3231". Nothing can check for an update without them.
2. The boot stage, the release directories, and the new `just deploy`. This step alone turns a crash into a reboot.
3. The updater, `just release`, and the hosting.
4. Fire drills on the bench. Publish each of these faults on purpose, and check that the Presto ends up on a good release with nobody touching it:
   - a syntax error in `miasma/app.py`
   - an exception at import, and another a minute after the monitor starts
   - a loop that never feeds the watchdog
   - a release that cannot join Wi-Fi
   - a manifest with a wrong signature, and a blob with a wrong hash
   - a download that stops half-way
   - the power pulled at each step of an install
   - `just backup` run against a Presto that the boot stage started, with the watchdog on and with it off
5. A soak test of the boot stage and the factory release, the kind that "Device workflow" describes, because no update can replace either.

### Open decisions

These decisions are syn's. Each has a recommendation, apart from the three marked undecided.

| Decision                                                     | Recommendation                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Where the releases live                                      | Any host that serves static files works. Use a hostname on a domain that syn owns, so that the hosting can move without touching the device. Pick a host that keeps a request log, because "Reporting" depends on it.                                                                                                                                                                                                                                                                           |
| Whether a second Presto stays on syn's desk                  | Yes. Give each Presto its own manifest and its own key. Publish every release to the bench Presto first, and to Mog's only after the bench one has confirmed it.                                                                                                                                                                                                                                                                                                                                |
| HTTPS or plain HTTP                                          | HTTPS, now that it is timed. The signature protects the update either way, but the config check already runs over verified HTTPS, in steps of up to about 740 ms, as "Network" describes.                                                                                                                                                                                                                                                                                                       |
| A shared key or a public-key signature                       | The shared key, HMAC-SHA256, with one key for each device                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| How often the monitor checks                                 | Every few hours, once the fetch has been timed. The alternative is no check in the main loop and one restart a day, which checks at boot and costs the AS3935 nothing in between.                                                                                                                                                                                                                                                                                                               |
| How the service setting is stored                            | A marker file on flash that one short mpremote command creates or removes. A visit can then switch a deployed Presto over inside the watchdog's 16.7 seconds.                                                                                                                                                                                                                                                                                                                                   |
| Where the boot stage's source lives                          | A new directory beside `src/`, which the gate checks as device code, because `src/` becomes the release. The boot stage calls `miasma.app.run()`, and `src/main.py` stays the thin entry point that `just run` runs.                                                                                                                                                                                                                                                                            |
| What Mog can do on site                                      | Ask Mog. Pulling the plug is enough for everything in this design, and "Update the firmware" needs someone to copy a `.uf2` file from a computer.                                                                                                                                                                                                                                                                                                                                               |
| How the Presto learns new Wi-Fi details                      | Undecided. The candidates are a second network in `secrets.py`, a form on the touchscreen, and a file on a microSD card.                                                                                                                                                                                                                                                                                                                                                                        |
| Whether the update key may sit in the backups                | Undecided. `just backup` copies the whole file system, `secrets.py` included, into an age-encrypted archive that this public repository tracks. Once the key lives in `secrets.py`, every archive carries it, which breaks the rule under "Authenticity" that the key never goes into the repository. The candidates are to accept the encrypted copies, to keep the key in a file of its own that `just backup` leaves out, which the recipe cannot do yet, and to stop tracking the archives. |
| How the boot stage records that a trial release is confirmed | Undecided. The boot stage confirms a release after ten minutes, which writes its state file while the display runs. The rule above forbids that, and nothing in the design covers it yet.                                                                                                                                                                                                                                                                                                       |
| `.py` files or compiled `.mpy` files                         | `.py`, as `just deploy` copies today. A whole release is about 480 KB, so the smaller download buys little.                                                                                                                                                                                                                                                                                                                                                                                     |

### Untested

Nobody has tried any of these on the Presto. Test each one before the code that relies on it.

- Whether the watchdog keeps running through mpremote's interrupt and soft reset.
- Whether `machine.reset_cause()` reads `PWRON_RESET` after a power cut. If it does, the boot stage can leave those boots out of its counts, and three power cuts no longer reject a good release.
- How long a manifest fetch blocks when the server does not answer. "Network" has the figures for HTTPS when it works. The name lookup, the connection, and the handshake each have to finish inside the watchdog's timeout.
- Whether a timer that the boot stage starts keeps firing under a release's main loop.
- Whether littlefs renames a directory in one step, as it does a file.
- Whether `WifiLink` rejoins Wi-Fi after the access point restarts. Its tests cover a lost link, but no access point has restarted under it yet.
- How the 3.3 V rail holds up with Wi-Fi transmitting beside the PMSA003I. That test belongs with the measurement that "Power" asks for.

## Project layout

```plaintext
.
├── src/                       # the Presto's filesystem root: everything here is device code
│   ├── main.py                # entry point; MicroPython runs /main.py at boot
│   ├── miasma/                # the application package
│   │   ├── __init__.py        # VERSION
│   │   ├── app.py             # the application: splash, sensor check, then the four pages
│   │   ├── bus.py             # opens the Qw/ST I2C bus, and frees it when a board holds a wire low
│   │   ├── card_log.py        # copies the console's lines to a file a day on the microSD card
│   │   ├── components.py      # the design system's components, drawn with PicoGraphics (see The application)
│   │   ├── conditions.py      # the latest reading of each quantity, from the best sensor (see The application)
│   │   ├── connection.py      # non-blocking TCP and TLS connections, opened in steps (see Network)
│   │   ├── console.py         # stamps every line that goes to the serial console
│   │   ├── dns.py             # name lookups over UDP in steps, and the address cache (see Network)
│   │   ├── draw.py            # the design system's icons and rounded rectangles, generated by frontend/tools
│   │   ├── engineering_screen.py  # draws the engineering screen, the hidden live readout
│   │   ├── history.py         # an hour and a day of readings, saved to the microSD card
│   │   ├── http_client.py     # HTTP/1.1 HEAD and GET over a stepped connection (see Network)
│   │   ├── layout.py          # where everything sits on the four pages
│   │   ├── light.py           # colour temperature, the colour of light, and the blue share
│   │   ├── log_relay.py       # keeps the console's lines until MQTT takes them (see Network)
│   │   ├── live_readout.py    # runs each live readout row on its own schedule (see The application)
│   │   ├── local_time.py      # UK time from UTC seconds, and the header's time and date
│   │   ├── monitor.py         # the conditions, their history, and the clock that places it in time
│   │   ├── mqtt.py            # MQTT 3.1.1 packets and a session that never blocks (see Network)
│   │   ├── mqtt_link.py       # the MQTT session's life: CA, TLS, plaintext, connecting again (see Network)
│   │   ├── multiplexer.py     # the PCA9548, the channel map, and routes to each board
│   │   ├── navigation.py      # which page shows, and what each gesture does
│   │   ├── network_service.py # Wi-Fi and the config file, run in steps from the loop (see Network)
│   │   ├── pages.py           # the four pages as regions, and how to draw each
│   │   ├── readout_probes.py  # what each live readout row reads, how often, its text, and what it publishes
│   │   ├── remote_config.py   # the config file on syn.horse, checked by ETag and parsed (see Network)
│   │   ├── restarts.py        # counts each boot from flash in /RESTARTS.txt
│   │   ├── screen.py          # what every screen shares: the splash PNG, touch waits, font
│   │   ├── sensor_check.py    # the start-up check of each module (see The application)
│   │   ├── sensor_check_screen.py  # draws the sensor check screen
│   │   ├── sensors/           # one wrapper module per sensor, plus common.py (see Sensor modules)
│   │   ├── storage.py         # writes a file by replacing it, mounts the microSD card, and refuses flash writes while the display runs
│   │   ├── telemetry.py       # the telemetry message's JSON (see Network)
│   │   ├── theme.py           # the design system's colours, scales and sizes, generated by frontend/tools
│   │   ├── touch_gestures.py  # turns touch panel polls into presses, taps and swipes
│   │   ├── trust.py           # the certificates trusted for HTTPS (see Network)
│   │   ├── twilight.py        # civil dusk and dawn, which set when blue light counts against the verdict
│   │   ├── ui.py              # the screen after the sensor check: pages, engineering screen, touches
│   │   ├── verdicts.py        # each reading's level and advice, and the worst of them
│   │   ├── views.py           # what each tile, chart and notice shows
│   │   └── wifi.py            # joins the Wi-Fi network in secrets.py and keeps the link up
│   ├── images/                # the splash screen PNG that the app draws
│   └── secrets.example.py     # template for src/secrets.py (Wi-Fi credentials, gitignored)
├── tests/
│   ├── run_tests.py           # runs the logic tests on the MicroPython Unix port
│   ├── fake_i2c.py            # a fake Qw/ST bus, multiplexer, and boards
│   ├── fake_bus_lines.py      # the bus's two wires, and models of a board that holds one low
│   ├── fake_<chip>.py         # a model of one sensor chip, such as fake_scd41.py
│   ├── fake_boards.py         # the PCA9548 and every sensor behind it as wired, for tests that run every module
│   ├── fake_clock.py          # moves the fake clock
│   ├── fake_canvas.py         # a fake display that records drawing calls, and a fake Presto with a scripted touch panel
│   ├── fake_display.py        # a fake display that fills pixels as PicoGraphics does, for the design system's drawing helpers
│   ├── scratch_files.py       # empties a folder under the system's temporary folder, for the tests that write real files
│   ├── assertions.py          # expect_error and close_to, shared by the tests
│   ├── missing_module.py      # hides a driver module or package, to test DriverMissingError
│   ├── fake_wlan.py           # the Presto's Wi-Fi station interface, with scripted joins
│   ├── fake_connection.py     # a scripted network connection, and a connector that hands it out
│   ├── fake_http_server.py    # scripted answers to HTTP requests
│   ├── sample_config.py       # the config file as syn published it
│   ├── sample_readings.py     # sensor readings built by hand, for the conditions and the telemetry
│   ├── fake_wifi_secrets.py   # Wi-Fi credentials for the tests, with fake_empty_wifi_secrets.py, so they never read src/secrets.py
│   ├── fakes/                 # stand-ins for firmware modules (machine, time, the breakout drivers) and C conversions
│   ├── test_*.py              # logic tests, such as test_twilight.py for civil dusk and dawn and the blue-light window
│   └── typecheck_environment.py   # self-test for the type-checking setup (see below)
├── frontend/                  # the design system for the screens (see frontend/README.md)
│   ├── design-system/         # the brand book, the tokens, and a README and live preview for each component
│   └── tools/                 # the generators for src/miasma/theme.py and draw.py, and for the previews' bundle
├── tools/
│   └── describe_modules.py    # runs on the Presto to generate stubs/device
├── host/                      # scripts that run on this computer under CPython, never on the Presto
│   ├── presto_port.py         # picks the first USB serial port in mpremote's order, without opening it
│   ├── serial_logger.py       # copies the serial console to logs/ with timestamps (`just logger`)
│   ├── set_clock.py           # sets the DS3231 to this computer's clock (`just set-clock`)
│   ├── test_*.py              # their tests, which `just test-host` runs
│   └── pyrightconfig.json     # type-checks host/ against CPython, not the MicroPython stubs
├── remote/                    # config.example.json, a copy of the config file on syn.horse (see Network)
├── stubs/                     # committed type information for the Presto firmware and its drivers
│   ├── frozen/                # real source of the firmware's frozen Python modules
│   ├── pimoroni/              # Pimoroni's hand-written stubs that still match the firmware
│   ├── device/                # names-only stubs generated from the Presto's C modules
│   ├── drivers/               # real source of the third-party sensor drivers that `just mip` installs
│   ├── no-host-packages/      # an empty environment that keeps host packages out of type checks
│   └── README.md              # where each folder comes from, and the 2024 stub audit
├── typings/                   # MicroPython stubs from PyPI (gitignored; `just stubs` rebuilds it)
├── backups/                   # age-encrypted device backups, safe to commit (see Device workflow)
├── logs/                      # serial console logs from `just logger` (gitignored)
├── .vscode/                   # Visual Studio Code workspace settings and recommended extensions
├── .zed/                      # Zed settings
├── .gitignore                 # keeps .venv/, typings/, src/secrets.py, logs/, and unencrypted backups out of git
├── .micropico                 # activates the MicroPico extension in VS Code
├── .python-version            # the host Python that uv uses, 3.15
├── .slopcop.toml              # turns off two slop-cop rules that enforce US conventions
├── AGENTS.md                  # context and rules for AI coding agents
├── CLAUDE.md                  # a symlink to AGENTS.md, for Claude Code
├── LICENSE                    # MIT
├── README.md                  # this file
├── TODO.md                    # syn's roadmap, which only humans write
├── justfile                   # every task
├── pyproject.toml             # host tooling, stub versions, basedpyright and ruff configuration
└── uv.lock                    # pins the host tooling
```

Application code lives in the `src/miasma/` package, not in `src/lib/`. On the Presto, `sys.path` is `['', '.frozen', '/lib']`. While `just run` mounts `src/` at `/remote`, the current directory is `/remote`, so `/remote/miasma` imports and `/remote/lib` does not. Keep `/lib` for packages that `mip` installs.

## Device workflow

| Recipe                    | Effect                                                                                                     | Writes to flash? |
| ------------------------- | ---------------------------------------------------------------------------------------------------------- | ---------------- |
| `just devices`            | Lists the serial ports mpremote can see                                                                    | no               |
| `just repl`               | Opens a REPL; leave it with Ctrl-] or Ctrl-x                                                               | no               |
| `just ls [path]`          | Shows the device file system as a tree                                                                     | no               |
| `just run [script]`       | Mounts `src/` at `/remote` and runs `src/main.py`, or another script                                       | no               |
| `just set-clock`          | Sets the DS3231 to this computer's clock, in UTC, checks it, then resets the device                        | no               |
| `just backup`             | Copies the whole device file system, then compresses it with zstd and encrypts it with age into `backups/` | no               |
| `just deploy`             | Copies `src/` to the device root, then resets the device, without asking first                             | **yes**          |
| `just cycle`              | Runs `just backup`, then `just deploy`                                                                     | **yes**          |
| `just reset`              | Hard-resets the device, which runs `boot.py` then `main.py`                                                | no               |
| `just restarts`           | Prints the boot count in `/RESTARTS.txt`, then resets the device, which counts one more boot               | no               |
| `just zero-restarts`      | Sets the boot count in `/RESTARTS.txt` to 0, then resets the device, which leaves the count at 0           | **yes**          |
| `just soak`               | Backs up, deploys, clears the boot count, then logs a soak test until Ctrl-C                               | **yes**          |
| `just logger [--hours N]` | Copies the serial console, with timestamps, to `logs/<start time>.log` until Ctrl-C or for N hours         | no               |
| `just mip <package>`      | Installs a micropython-lib or GitHub package into `/lib`                                                   | **yes**          |

The last column shows what the recipe itself writes. Every reset also boots `main.py` from flash, which writes the new boot count to `/RESTARTS.txt`. While Miasma runs, it writes the history to the microSD card every 15 minutes, and nothing to the flash, as "Storage and the flash" describes. Under `just run` the boot count is not written either.

Every recipe that runs code on the Presto stops Miasma first. `just deploy`, `just cycle`, `just set-clock`, `just restarts`, and `just zero-restarts` reset the Presto at the end, so Miasma starts again. After `just ls`, `just backup`, `just run`, `just mip`, or `just stubs-device`, run `just reset`, or Miasma stays stopped.

`just run` is the normal edit-and-test loop. The Presto reads files from your computer over USB, so it always runs the code in your editor, and the flash never wears.

`just set-clock` sets the DS3231 by hand, from this computer's clock, so check that the computer's clock is right first. It writes UTC to within about 10 ms, then watches the chip tick for four seconds and fails if the clock ended up more than 100 ms out. It writes the clock chip, not the flash, and resets the Presto at the end, even after a failure, so that the application runs again. `host/set_clock.py` explains how it times the write.

`just logger` copies the Presto's serial console to `logs/<start time>.log`, such as `logs/20261215T002921.log`, and puts the date and time, to the millisecond, at the start of each line. It shows each line in the terminal too. It runs until Ctrl-C, or for a set time with `just logger --hours 10`. It reads the port and never sends a byte, so Miasma keeps running. `.gitignore` keeps `logs/` out of the repository.

Use it to watch a soak test, a long unattended run that looks for crashes and resets. A crash does not reboot the Presto. Miasma prints a traceback and stops, so the screen freezes, and only the console shows why. The boot stage in "Over-the-air updates" turns a crash into a reboot, once it is built.

`just soak` prepares that test in one command. It runs `just backup`, `just deploy`, and `just zero-restarts` in that order, then starts `just logger`. The backup runs before either flash write, the deploy leaves the current `src/` running from flash, and the boot-count reset makes the first unattended run start at 0. The logger then runs until Ctrl-C. Because the recipe deploys code and erases the previous boot-count evidence, run it only when ready to start a fresh soak test.

A reboot, such as one after a brownout, a dip in the supply voltage, makes the Presto's USB port disappear for a moment. The log shows `PORT LOST`, then `PORT OPEN` when the port returns, then the new boot's count and its sensor check. Miasma's own stamp starts again from zero there, as "Serial console" above describes. On 2026-12-15 a reset during a trial run showed that sequence, with `PORT OPEN` about a second after `PORT LOST`. The logger tries the port once a second, so the gap is never much shorter than that. If the port is missing when the logger starts, it writes one `WAITING for the Presto` line and tries again every second. If another program holds the port when the logger tries it, it writes one `PORT HELD by another program` line instead, after `PORT LOST` too. The logger tries only once a second, so a recipe that takes the port while the Presto reboots and lets it go before the next try, as `just reset` can, leaves no line. The log has gaps while this computer sleeps, and the boot count in `/RESTARTS.txt` still counts any reboot during them.

A Presto that hangs can stop in the middle of a line, because MicroPython sends a line's text and its ending separately. When the Presto then sends nothing for a second, the logger writes the text it holds as a line that ends with `[line unfinished: the Presto then sent nothing for a second]`.

The logger locks the port, as mpremote does, so while the logger runs, every recipe that talks to the Presto fails to connect instead of stopping Miasma. Stop the logger before any such recipe. The lock is advisory, so a program that opens the port without one, such as `screen`, still gets in. It lasts only while the port is open, so a recipe started while the Presto reboots can still connect. Before the logger took the lock, a reset through mpremote got through during the trial above, and the REPL's reply to it never reached the log.

`just deploy` makes the Presto run Miasma at boot. It replaces the device's `main.py`. The development Presto already boots Miasma from an earlier deploy, so a deploy there updates it. **Run `just backup` first.** mpremote compares SHA-256 hashes and skips unchanged files, so a repeat deploy writes only what changed. Deploy copies `src/secrets.py` when it exists and never copies the template. mpremote never deletes, so a file that leaves `src/` stays on the Presto, unused. The development Presto still holds `images/bg.png` and `miasma/live_readout_screen.py`, which the pages replaced.

`just cycle` runs that backup before the deploy. Use it for the normal deploy workflow so the backup cannot be forgotten.

`just backup` encrypts each archive to the single age recipient that the `justfile` names, so an archive holds no plaintext secrets, including `secrets.py`, and the repository tracks it. Only the holder of the matching age identity can decrypt it. A `just backup` that fails can leave `backups/miasma-<time>/`, a `.tar`, or a `.tar.zst` behind, unencrypted and with `secrets.py` inside. `.gitignore` ignores everything in `backups/` except `.tar.zst.age` files, so `git add` leaves them out, but they stay on disk in plain text, so delete them.

mpremote picks the first USB serial device that it can open. To choose another, set `PRESTO_PORT`, for example `PRESTO_PORT=/dev/cu.usbmodem211201 just repl`.

mpremote opens the serial port exclusively, as `just logger` and the MicroPico extension in Visual Studio Code do. All three take the same advisory `flock()` lock, which MicroPico 4.6.2's serial library takes by default. Only one of them can talk to the Presto at a time, so stop the logger and disconnect MicroPico before you run a recipe. With `PRESTO_PORT` unset, mpremote skips a port that another program holds and takes the next USB serial device. With only the Presto connected, it reports `no device found`. With a second device connected, a recipe reaches that device instead.

### Secrets

Miasma reads `WIFI_SSID` and `WIFI_PASSWORD` from a `secrets` module, as the firmware's `ezwifi` module does, and joins that network, as "Network" describes. Copy `src/secrets.example.py` to `src/secrets.py` and fill it in. Git ignores the copy. `just run` serves it to the Presto from your disk, and `just deploy` copies it to flash.

The design in "Over-the-air updates" adds the update address and the update key to this file. No release contains the file, so no update can change it.

## Quality checks

`just check` runs every check, and it must pass before each commit. `just fix` applies ruff's autofixes and formatting.

| Recipe           | What it checks                                                                                                                                                                                          |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `just lint`      | `ruff check` and `ruff format --check`. ruff also bans module-level imports of `typing`, `abc`, `enum`, `types`, `typing_extensions`, and `__future__`, which the stubs include and the firmware lacks. |
| `just typecheck` | basedpyright, against the MicroPython and Presto stubs, then `host/` against CPython                                                                                                                    |
| `just compile`   | Every device-side file compiles with `mpy-cross` 1.29, the compiler the firmware uses                                                                                                                   |
| `just test`      | The logic tests in `tests/test_*.py` pass on the MicroPython 1.29 Unix port                                                                                                                             |
| `just test-host` | The tests for `host/` pass under the CPython in `.venv`                                                                                                                                                 |

`just compile` exists because Pyright parses the code as Python 3.9. Syntax that Python 3.9 allows and MicroPython lacks passes the type check and fails the compile. Positional-only parameters, as in `def split(first, /, second)`, are one example.

Device code imports names that only annotations use inside `if TYPE_CHECKING:`, with `TYPE_CHECKING = False` defined first, because the firmware has no `typing` module. Quote every annotation that names such an import, as in `value: "Optional[int]"`. ruff's TC004 rule follows CPython, which evaluates annotations, and rejects the unquoted form. Quote unions such as `"int | None"` too, because basedpyright checks the code as Python 3.9. Use `micropython.const()` for integer constants. MicroPython has no `contextlib`, so write `try`/`except`/`pass` where CPython code uses `contextlib.suppress`.

The logic tests run on the MicroPython 1.29 Unix port, the Presto's interpreter built for the host. `tests/run_tests.py` puts four folders on `sys.path`, in this order: `tests/fakes`, where stand-ins shadow firmware modules such as `machine`, then `src`, then `stubs/drivers`, so the tests run the real third-party drivers, and then `tests`.

`tests/fake_i2c.py` models the bus, the PCA9548, and each board at register level, so every wrapper runs against the bus it expects. `tests/fakes/time.py` replaces `time` with a clock that moves only when code sleeps or a test calls `fake_clock.advance()`, so a 5 s measurement takes no time. It counts microseconds, and `fake_clock.with_sleep_ms_returning_early()` runs a test while `sleep_ms()` returns as early as it can on the Presto. `tests/missing_module.py` hides a driver module or package, to test `DriverMissingError`. While it runs, MicroPython imports only built-in modules and ignores even those already in `sys.modules`, so build only the sensor whose driver it hides.

A test proves the logic and the driver calls, not the hardware. Hardware tests need the device, through `just run`.

`host/` holds the scripts that run on this computer instead of the Presto. `host/presto_port.py` holds `AUTO_PORT`, `BAUD_RATE`, the `Port` protocol, `PortNotFoundError`, `choose_port(requested, ports)`, and `list_ports()`, which every host script that opens the port uses. They pick the first USB serial device, unless `--port` names one. `mpremote connect auto` tries the ports in the same order, but skips one that another program holds, and these scripts do not: `just set-clock` fails on the held port, and `just logger` waits for it. `host/pyrightconfig.json` checks them against the CPython and the packages in `.venv`, and their tests use the standard library's `unittest`, so they need nothing beyond `just setup`. ruff lets them import `typing`, because CPython has it.

## Type checking and editor setup

### How imports resolve

Code in `src/` runs on MicroPython, so the editor must judge it against MicroPython's library, not CPython's. basedpyright resolves imports from five sources, and the first match wins.

1. `typings/` holds the PyPI stubs for MicroPython 1.29 on the RP2350, covering `machine`, `rp2`, `network`, `time`, and the rest of the core. `stubPath` gives these priority over everything. `typeshedPath` swaps CPython's standard library stubs for MicroPython's, so `time.ticks_ms()` resolves and `time.perf_counter()` is an error.
2. `stubs/frozen/` holds the real source of ten of the frozen modules, the ones that the PyPI stubs lack, taken from the exact commits used to build the firmware. Go to definition opens the code the Presto runs. The PyPI stubs in `typings/` cover others, such as `aioble`, `requests`, and `ntptime`.
3. `stubs/pimoroni/` holds 23 modules from Pimoroni's [pimoroni-pico-stubs](https://github.com/pimoroni/pimoroni-pico-stubs), with real signatures.
4. `stubs/device/` holds names-only stubs for every Pimoroni C module, generated from the Presto by `just stubs-device`. They give completion and catch misspelt names, but every signature is `(*args, **kwargs) -> Any`.
5. `stubs/drivers/` holds the real source of the third-party sensor drivers that `just mip` installs, at the commits pinned in the `justfile`. `just vendor-drivers` refreshes it. The logic tests run these drivers against the fake bus.

`extraPaths` also starts with `src`, so the logic tests in `tests/` resolve the `miasma` package the way the Unix port does.

`stubs/no-host-packages/` closes a leak. Without it, the type checker asks the host's Python interpreter for its search paths, and then `import subprocess`, or `import serial` from the dev tools, resolves as if it existed on the Presto. The `venvPath` and `venv` settings point the checker at this empty environment instead.

### The environment self-test

`tests/typecheck_environment.py` imports something from every stub source and must type-check cleanly. It also contains lines that must fail, such as `import subprocess`, each marked with a `# pyright: ignore[...]` comment. `reportUnnecessaryTypeIgnoreComment` is an error, so if a configuration change lets one of those lines pass, `just typecheck` fails. MicroPython never runs this file.

### Editors

basedpyright and ruff read their settings from `pyproject.toml`, so every editor agrees with `just check`. Run `just setup` before you open the project, so that `.venv` and `typings/` exist.

The settings in `pyproject.toml` ignore `host/`, which runs under CPython, so an editor shows no type errors there. `just typecheck` checks it against CPython through `host/pyrightconfig.json`.

#### Visual Studio Code

`.vscode/extensions.json` recommends the basedpyright, Ruff, Python, and MicroPico extensions. The workspace settings switch Pylance off, because Pylance ignores `venvPath` and so resolves CPython-only modules. They also tell basedpyright and Ruff to use the versions in `.venv`.

[MicroPico](https://github.com/paulober/MicroPico) connects to the Presto from the editor, with a REPL terminal, a run button, and file transfer. The committed `.micropico` file activates it, and the workspace settings fit it to this project.

- `micropico.syncFolder` is `src`, so **MicroPico: Upload Project to Board** copies `src/` to the device root, as `just deploy` does. Like deploy, it writes to flash and replaces the device's `main.py`, so run `just backup` first. It skips unchanged files and never deletes files from the device.
- `micropico.pyIgnore` adds `__pycache__` and `secrets.example.py` to MicroPico's defaults, the same entries that `just deploy` skips.
- MicroPico's **Run** command sends only the open file, so its imports resolve against the files already on the device. To test the whole app from `src/`, use `just run`.
- MicroPico connects automatically when it finds the Presto, which has USB ID `2e8a:0005`. To connect only on request, add `"micropico.autoConnect": false` to your user settings.

Never run **MicroPico: Initialize MicroPico Project** in this repository. Its JSON reader rejects the comments in `.vscode/settings.json` and `.vscode/extensions.json`, so the command replaces both files with its own defaults, including `"python.languageServer": "Pylance"`. If that happens, restore them with `git checkout -- .vscode`. MicroPico's own Pico stubs live in your home folder and do not affect this project, because basedpyright reads `pyproject.toml`.

#### Zed

`.zed/settings.json` runs basedpyright and ruff from `.venv`. basedpyright is already Zed's default Python language server.

#### Neovim

nvim-lspconfig's basedpyright configuration runs `basedpyright-langserver` from `PATH`. Start Neovim with `uv run nvim` from the project root, so that `PATH` begins with `.venv/bin` and Neovim runs the pinned copy, and enable the configuration in your Neovim config.

```lua
vim.lsp.enable("basedpyright")
```

## Update the firmware

Pimoroni publishes firmware on the [Presto releases page](https://github.com/pimoroni/presto/releases). Each release has two images. Flash the plain `presto-vX.Y.Z-micropython.uf2`, which keeps your files. The `-with-filesystem` image replaces the whole file system with Pimoroni's examples.

The firmware changes only over USB. "Over-the-air updates" covers Miasma's own files, and it explains why the firmware stays out of its reach.

1. Run `just backup`.
2. Hold the **BOOT** button while you tap **RESET**, and the Presto mounts as a drive named `RP2350`.
3. Copy the `.uf2` file to the `RP2350` drive.
4. If the MicroPython version changed, update the `~=1.29.0` pins for `mpremote`, `mpy-cross`, and the stubs package in `pyproject.toml`. Dependabot never moves these three pins past 1.29 because `.github/dependabot.yml` ignores their minor and major releases. Change the version in the `justfile`'s `test` recipe too, in its comment, its error message, and its version check, and in the docstring of `tests/run_tests.py`. Install the matching MicroPython Unix port.
5. Run `uv lock` and then `just setup`.
6. In the `justfile`, set `presto_ref` to the release tag.
7. In the `justfile`, set `micropython_lib_ref` to the `lib/micropython-lib` submodule commit of the pimoroni/micropython branch that `MICROPYTHON_VERSION` names in the release's `ci/micropython.sh`.
8. Find the pimoroni-pico source, which `PIMORONI_PICO_VERSION` names in the same file. If Pimoroni has since merged and deleted that branch, use the tag that merged it. Ignore `version.PIMORONI_PICO_SHA`, which holds the Presto repository's commit.
9. Compare `presto_frozen_modules` in the `justfile` with the release's `modules/py_frozen/`, leaving out `boot.py`, and `PIMORONI_C_MODULES` in `tools/describe_modules.py` with the release's `boards/usermod-common.cmake`, keeping the firmware's `version` module, which that file does not list. Add or remove modules to match. If the frozen modules change, update the count of them in "How imports resolve" and under "Type stubs" in `AGENTS.md`, and the list of them in `stubs/README.md`. If the C modules change, update the list in `stubs/README.md` of modules that have no 2024 stub. Check that the micropython-lib paths in the `vendor-frozen` recipe still exist at the new `micropython_lib_ref`.
10. Record the new release, the MicroPython version, the pimoroni/micropython branch, the micropython-lib commit, the pimoroni-pico source, and the device's `version.PIMORONI_PICO_SHA` in these places: "The Presto" and its table of modules; the firmware details in `AGENTS.md` and the pimoroni-pico tag under its "Device code rules" and "Type stubs"; the source table in `stubs/README.md`; and the comment above `PIMORONI_C_MODULES`. Search README.md, AGENTS.md, `stubs/README.md`, `tools/`, and `tests/` for the old values, such as `v2.0.0`, `1.29`, `ee4bb8ff`, `b96a8cbe`, and `v1.29.0`. A dated finding names the version it was checked against, such as the driver defects under "Sensor modules", the `requests` link under "Over-the-air updates", and the bindings that the fakes in `tests/fakes/` copy. Leave the version in each until someone checks it against the new source.
11. Run `just vendor-frozen`.
12. Run `just vendor-drivers`. The LSM6DSOX driver comes from `micropython_lib_ref`. Set the LSM6DSOX install command under "Drivers for the bill of materials" to the new commit. If `stubs/drivers/lsm6dsox.py` changed, run `just check`, then `just backup`, and install the driver again with that command.
13. Run `just stubs-device` to regenerate `stubs/device` from the new firmware.
14. Repeat the stub audit: for each module in `pimoroni_stub_modules`, compare the names in its `stubs/pimoroni` stub with the names in its regenerated `stubs/device` stub, at module level and on each class.
15. Remove every module whose names differ from `pimoroni_stub_modules`, and run `just vendor-pimoroni-stubs`. Update the module count in "How imports resolve", in `AGENTS.md`, and in `stubs/README.md`, and the table of differences in `stubs/README.md`.
16. Run `just check`.

## Troubleshooting

| Symptom                                                                                                                             | Fix                                                                                                                                                                                                                                                 |
| ----------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| mpremote reports `failed to access` the port, `(it may be in use by another program)`                                               | Another program probably holds the port: `just logger`, or MicroPico in Visual Studio Code. Stop the logger with Ctrl-C, or run **MicroPico: Disconnect**, and retry. If a recipe has just reset the Presto, wait instead, as a later row explains. |
| mpremote reports `no device found` while the Presto is plugged in                                                                   | With `PRESTO_PORT` unset, mpremote skips a port that it cannot open, such as one that another program holds or one that is still coming back after a reset. Stop that program, as in the row above, or wait, and retry.                             |
| mpremote reports `could not enter raw repl`                                                                                         | The running program is ignoring Ctrl-C, perhaps in a tight loop. Press **RESET** on the Presto and retry.                                                                                                                                           |
| More than one serial device is connected                                                                                            | Set `PRESTO_PORT`, as described in [Device workflow](#device-workflow).                                                                                                                                                                             |
| The editor accepts `import subprocess`                                                                                              | The editor is running Pylance, `.venv` is missing, or `typings/` is missing. Without `typings/`, basedpyright falls back to its own CPython stubs. Run `just setup` and use basedpyright.                                                           |
| The editor cannot resolve `machine` or `rp2`                                                                                        | `typings/` is missing. Run `just stubs`.                                                                                                                                                                                                            |
| A recipe run straight after one that resets the Presto, such as `just reset`, `just deploy`, or `just set-clock`, fails to reach it | The Presto is still reconnecting over USB after its reset. Wait a few seconds and retry.                                                                                                                                                            |
| `just run` stops with `UnicodeDecodeError: 'utf-8' codec can't decode byte 0x89`                                                    | Code on the Presto opened a binary file in text mode over the `/remote` mount. Open it with `"rb"`, as `draw_centred_png()` does.                                                                                                                   |
| Every sensor row is red, and the console shows `bus: clear ... still stuck`                                                         | A board holds the I2C bus. Keep the log, then unplug the Presto's USB-C power and plug it back in. The reset button does not help.                                                                                                                  |
| The log stops, and mpremote cannot reach the Presto, even after a 1200-baud touch                                                   | Something wrote to the flash while the display ran, which hangs the Presto, as "Storage and the flash" explains. Unplug the Presto's USB-C power and plug it back in, as for a stuck bus, and look for the write.                                   |

## Licence

The MIT licence in [LICENSE](LICENSE) covers Miasma. The vendored files in `stubs/` keep their upstream licences, which [stubs/README.md](stubs/README.md) lists.

### Data under other licences

Miasma takes no code from GPL projects, because distributing it combined with Miasma would put the whole program under the GPL. It can use their data, kept in a folder that carries its own licence.

ESPHome's table that turns the AS7343's bands into CIE XYZ colour coordinates is planned for `src/miasma/data/esphome/`, under its original GPL-3.0-only licence. The folder holds the JSON, a REUSE `.license` file beside it, a `LICENSE` with the GPL's text, and a `README.md` that says the root MIT licence does not cover the folder. `just deploy` copies the folder to the Presto with the rest of `src/`, so the licence travels with the data.

Two rules keep the rest of Miasma under MIT: the file stays data, never imported as code or compiled in, and Miasma works without the folder, falling back to a matrix of its own in `src/miasma/data/`. Nothing in the repository works this way yet. [frontend/HANDOFF.md](frontend/HANDOFF.md) plans the first case.
