# Hardware

Miasma replaces the barometer with a [Pimoroni Presto](https://thepihut.com/products/pimoroni-presto?variant=54278362956161) and a set of sensors. The Presto is built around the [Raspberry Pi RP2350 microcontroller](https://pip-assets.raspberrypi.com/categories/1214-rp2350/documents/RP-008373-DS-4-rp2350-datasheet.pdf) and has a square 4-inch touchscreen of 480×480 pixels. The touchscreen is the only input. The design also calls for an 8 Ω mono speaker. The bill of materials does not list one yet, and "Microphone and speaker" explains why connecting it needs more hardware.

The software must keep working when any or all of the sensors, and the PCA9548 I2C multiplexer, are missing, so the code must treat every part as optional. The development Presto has had every I2C board attached since 2026-12-14, so the fakes in `tests/` are what exercise the missing cases.

## Bill of materials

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

## Block diagram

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

## Power

The Presto runs from a 5 V supply plugged into its own USB-C port. The build has no battery. In the [Presto schematic](https://cdn-shop.adafruit.com/product-files/6469/P6469+pico_presto_schematic.pdf), a Schottky diode takes USB power to the system rail, which feeds the backlight driver and the ambient LEDs. `miasma.app` builds `Presto(ambient_light=True)`, which turns the ambient LEDs on, so they count in the USB supply's total. An NCP115 regulator makes the 3.3 V rail from the system rail.

The backlight, which `Presto.set_backlight()` controls, draws from the system rail too. The ambient LEDs stay off unless something builds `Presto(ambient_light=True)`, which `miasma.app` does.

The 3.3 V rail has the tighter budget. It feeds the RP2350, the wireless module, the flash and PSRAM chips, the display logic, the microSD slot, and the Qw/ST port, so every I2C board shares it. Building a `Presto` activates the wireless module on every run, because its constructor builds an `EzWiFi`, which calls `network.WLAN(network.STA_IF).active(True)`, and Miasma then joins the Wi-Fi network in `secrets.py`, as [Network](network.md#network) describes, so the module transmits whenever Miasma runs. onsemi rates the [NCP115](https://www.onsemi.com/download/data-sheet/pdf/ncp115-d.pdf) for 300 mA.

Two sensors take a large share of that rail. The [PMSA003I](https://www.adafruit.com/product/4632) draws up to 100 mA at 5 V while active. Adafruit's board makes that 5 V from the 3.3 V rail with an [AP3602A](https://www.diodes.com/datasheet/download/AP3602A.pdf) charge pump, which doubles the voltage and so draws about twice its output current, so the sensor can take about 200 mA from the rail. The [SCD-41](https://sensirion.com/media/documents/48C4B7FB/64C134E7/Sensirion_SCD4x_Datasheet.pdf) averages 15 mA in its default periodic mode, and the low-power periodic mode that `Scd41.start_low_power_periodic()` starts brings the average down to 3.2 mA. Each measurement draws a typical 175 mA at 3.3 V and at most 205 mA, and Sensirion counts that as a sustained current.

Together, those two sensors can pass the regulator's 300 mA rating before the RP2350 and the wireless module draw anything. Up to its rating, the NCP115's output moves by 45 mV at most. Past it, onsemi specifies only the current limit, which is typically 600 mA and at least 300 mA. onsemi measures that limit at the point where the output has fallen to 90% of its voltage, about 2.97 V for the 3.3 V part. A typical NCP115 therefore holds the rail up through the overload. One near the minimum lets the rail fall to about 2.97 V, or lower, for as long as the overload lasts. Nobody knows where the Presto's regulator sits, so the TODO below asks for a measurement.

The PMSA003I would feel such a dip first. Diodes promises the AP3602A's 100 mA output only from an input of 3.0 V, and 50 mA from 2.7 V. Plantower's [datasheet](https://cdn-shop.adafruit.com/product-files/4505/4505_PMSA003I_series_data_manual_English_V2.6.pdf) asks for 4.5 V to 5.5 V at the module. So below 3.0 V at the board's connector, the charge pump no longer promises the module's full current at 5 V. The cables and connectors between the Presto and that board add their own drop, which nobody has measured either. A dip like that does not reset the RP2350, as [Boot count](storage.md#boot-count) explains, and [A stuck bus](bus.md#a-stuck-bus) under [Bus](bus.md#bus) lists it as one possible cause of the fault of 2026-12-15.

The only published figure for the Presto comes from [Elektronik-Kompendium](https://www.elektronik-kompendium.de/sites/raspberry-pi/3005051.htm), which measured a bare board at 225 mA on average and 255 mA at peak from USB. Their reading covers the whole board, so it does not show the 3.3 V rail's share.

TODO: measure the assembled build. A USB-C power meter between the supply and the Presto gives the total. A current meter in the 3.3 V wire of the Qw/ST cable gives the share that the I2C boards take from the regulator. Use the meter's amp range there. On its milliamp range, a typical multimeter drops a millivolt or more for each milliamp it measures, so at 350 mA the meter alone could pull the boards' supply down by a third of a volt.

The voltage answers the question in [A stuck bus](bus.md#a-stuck-bus). A multimeter shows an average, which can hide a short dip, so this needs an oscilloscope. Probe V+ at the PMSA003I board's connector, and trigger below 3.0 V while the SCD-41 measures, which it does every 5 s in the live readout. Where a probe can reach the charge pump's output, a reading under 4.5 V while the module runs puts the module's supply out of its specification.

Without an oscilloscope, soak tests can compare failure rates. Count the PMSA003I's `no answer` and `torn` and the guard's `freed` in the heartbeats for each hour, and compare a soak that changes one thing with one that changes nothing. One test powers the PMSA003I board from its own 3.3 V supply through its VIN header pin. Its Qw/ST cable then needs its power wire cut, and the supply's ground joined to the Presto's. That supply must stay on whenever the Presto is on, or the board's pull-ups, with no supply behind them, drag the bus down whenever its channel is open. Another changes the SCD-41's row to `start_low_power_periodic()`, which measures every 30 s, not every 5 s. Fewer failures with the separate supply point at the rail. The SCD-41 test is weaker evidence, because it changes the traffic on the bus as well as the load.

The Presto's 2-pin JST-PH battery connector stays empty. The schematic joins it to the system rail through a P-channel MOSFET whose gate USB power controls. Raspberry Pi recommends that circuit for a second supply in section 4.5 of the [Pico datasheet](https://datasheets.raspberrypi.com/pico/pico-datasheet.pdf). The MOSFET switches off while USB power is present, and the Schottky diode stops the battery connector from feeding the USB port, so the circuit is built for a supply on both connectors. A second supply helps only if it is independent of the first, such as a backup that takes over when USB power fails. Nobody has tried one on this build.

### PMSA003I sleep mode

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

## I2C addresses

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

## Microphone and speaker

Neither the SPH0645LM4H microphone nor the 8 Ω speaker is connected because the Presto has no free pins for them. The [Presto schematic](https://cdn-shop.adafruit.com/product-files/6469/P6469+pico_presto_schematic.pdf) assigns every RP2350 pin to the display, the wireless module, the touch panel, the ambient LEDs, the microSD slot, the piezo, or the Qw/ST port. GPIO 0 is the one exception, and [forum users](https://forums.pimoroni.com/t/pimoroni-presto-feedback/26951) found that it reaches only a bare test pad. Pimoroni [confirmed](https://forums.pimoroni.com/t/pimeroni-presto-debug/26824) that the other test pads carry the SWD debug pins, the wireless module's GPIO pins, and the end of the LED chain. None of them gives the three dedicated pins that an I2S microphone needs. The piezo on GPIO 43 still plays tones, as [Pimoroni's buzzer example](https://github.com/pimoroni/presto/blob/main/examples/buzzer.py) shows.

No Qw/ST connector is free for a new I2C board, as "I2C addresses" explains, and its address must differ from every other board's. Any of three routes can measure sound over I2C, and the choice is still open.

1. An analogue sound level meter, read by an I2C analogue-to-digital converter (ADC). DFRobot's [Gravity: Analog Sound Level Meter](https://thepihut.com/products/gravity-analog-sound-level-meter) (SEN0232) measures 30 to 130 dBA to within 1.5 dB, and its output voltage multiplied by 50 gives dBA without calibration. It draws 22 mA at 3.3 V, and its three-wire analogue lead needs jumper wires to an ADC's header pins. Adafruit's [ADS1115 ADC](https://www.adafruit.com/product/1085) has STEMMA QT connectors and an address from `0x48` to `0x4B`, and [robert-hh/ads1x15](https://github.com/robert-hh/ads1x15) is an MIT-licensed MicroPython driver for it. Pimoroni's [IO Expander](https://shop.pimoroni.com/products/io-expander) at `0x18` also has an ADC, and the firmware already includes its driver, `breakout_ioexpander`. It has a 5-pin header in place of a Qw/ST connector, so it needs an adapter cable. Its spare pins could also drive the PMSA003I's SET pin, which puts the sensor to sleep, and "PMSA003I sleep mode" covers a STEMMA QT board that could do both jobs.
2. A self-contained I2C sound level meter. PCB Artists' [I2C Decibel Sound Level Meter Module](https://pcbartists.com/product/i2c-decibel-sound-level-meter-module/) has its own MEMS microphone and reports A-weighted decibels at `0x48`, to within 2 dB for the Regular version. It has [MicroPython example code](https://pcbartists.com/product-documentation/pi-pico-sound-level-sensor/) and runs from 3.3 V. Its connector is a 0.1-inch header or a JST-XH socket, so it needs an adapter cable too.
3. A small co-processor. A microcontroller board with a STEMMA QT port, such as Adafruit's [QT Py RP2040](https://www.adafruit.com/product/4900), reads the SPH0645LM4H over I2S, works out the sound level, and answers on I2C as a target device. MicroPython 1.29 supports `machine.I2CTarget` on its rp2 port, which covers the RP2040. The same board could drive the speaker through an I2S amplifier. In exchange, it adds a second firmware to maintain, and someone has to calibrate the sound level by hand. Because it answers on I2C, it is also a board that can hold the bus, and if it sits ahead of the multiplexer, no PCA9548 reset can cut it off, as [A co-processor that resets the bus](bus.md#a-co-processor-that-resets-the-bus) explains.

The first two routes report a sound level and no audio. Only the third keeps the microphone that the bill of materials lists.

The microSD slot holds the only Presto pins that could be freed, GPIO 34 to 39, and a microSD breakout adapter could reach them. That route gives up the card, which Miasma now uses for its history. MicroPython 1.29's I2S driver also never sets the PIO pin window that the RP2350B needs for GPIO 32 and above, so the route may need a firmware change. That point comes from reading the source, and nobody has tested it.
