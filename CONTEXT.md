> [!summary]
> An ambient conditions monitor for Mog, with some additional features not initially disclosed to surprise and delight.

## Prior Art

Mog currently has a barometer which is a [Raspberry Pi Zero](https://www.raspberrypi.com/products/raspberry-pi-zero) with a [segment display](https://en.wikipedia.org/wiki/Segment_display) and barometer (probably a [BMP580](https://cdn-shop.adafruit.com/product-files/6411/BMP580.pdf) or similar). It's built into a cardboard box.

There are issues with this.

The first is SD card wear; the device stays up all day and the Pi constantly writes to the SD card. This has burned through two SD cards already. A broken SD card means a total failure of the system.

The second is the over-complication; running a full-fledged Linux OS means there are many opportunities for things to go wrong.

The third is the lack of information. The pressure is correctly reported from the pressure sensor, but it's not especially precise. The device is unable to display anything other than a single numeric value.

## New Design

### Rationale

We're going to build a new device around the [Pimoroni Presto](https://thepihut.com/products/pimoroni-presto) and a bunch of sensors.

We will also add a 8Ω mono speaker.

The Presto is built around the [Raspberry Pi RP2350 MCU](https://pip-assets.raspberrypi.com/categories/1214-rp2350/documents/RP-008373-DS-4-rp2350-datasheet.pdf).

The Presto has a square (1:1 aspect ratio) 4in touchscreen. We are also using the [Qw/ST Pad](https://thepihut.com/products/qw-st-pad-i2c-game-controller) to provide more physical controls.

We will write our code in Micropython.

It should function if any or all of the sensors are missing so that I can develop the code on a local Presto, which doesn't have any of the sensors (or the I2C multiplexer) attached.

### Bill of Materials

```csv
2000mAh 3.7V LiPo Battery - JST-PH Connector - The Pi Hut,https://thepihut.com/products/2000mah-3-7v-lipo-battery?variant=42143258050755
Gravity: Lightning Distance Sensor - The Pi Hut,https://thepihut.com/products/gravity-lightning-distance-sensor?variant=42071740973251
Adafruit DS3231 Precision RTC - STEMMA QT - The Pi Hut,https://thepihut.com/products/adafruit-ds3231-precision-rtc-stemma-qt?variant=40339115114691
"Qwiic to Gravity Cable - JST-SH to JST-PH (200mm, 28 AWG)",https://thepihut.com/products/qwiic-to-gravity-cable-jst-sh-to-jst-ph-200mm-28-awg?variant=54814425383297
Grove to Gravity Cable - The Pi Hut,https://thepihut.com/products/grove-to-gravity-cable?variant=55636039238017
CR1220 3V Lithium Coin Cell Battery - The Pi Hut,https://thepihut.com/products/cr1220-12mm-diameter-3v-lithium-coin-cell-battery?variant=27740417809
Adafruit I2S MEMS Microphone Breakout - SPH0645LM4H,https://thepihut.com/products/adafruit-i2s-mems-microphone-breakout-sph0645lm4h?variant=31955951377
Pimoroni Presto - The Pi Hut,https://thepihut.com/products/pimoroni-presto?variant=54278362956161
Adafruit PCA9548 8-Channel STEMMA QT/Qwiic I2C Multiplexer - TCA9548A Compatible,https://thepihut.com/products/adafruit-pca9548-8-channel-stemma-qt-qwiic-i2c-multiplexer-tca9548a-compatible?variant=42201042354371
Adafruit PMSA003I Air Quality Breakout - STEMMA QT / Qwiic,https://thepihut.com/products/adafruit-pmsa003i-air-quality-breakout-stemma-qt-qwiic?variant=42951823458499
Adafruit SCD-41 - True CO2 Temperature and Humidity Sensor - STEMMA QT / Qwiic,https://thepihut.com/products/adafruit-scd-41-ndir-co2-temperature-and-humidity-sensor-stemma-qt-qwiic?variant=40602800586947
Adafruit AS7343 14-Channel Light / Colour Sensor Breakout,https://thepihut.com/products/adafruit-as7343-14-channel-light-colour-sensor-breakout?variant=55437755875713
ICP-10125 Air Pressure Sensor Breakout - High Accuracy,https://thepihut.com/products/icp-10125-air-pressure-sensor-breakout-high-accuracy-pressure-altitude?variant=41359034056899
"BME690 4-in-1 Air Quality Breakout (Gas, Temperature, Pressure, Humidity)",https://thepihut.com/products/bme690-4-in-1-air-quality-breakout-gas-temperature-pressure-humidity?variant=54382484128129
STEMMA QT/Qwiic JST-SH 4-Pin Cable (200mm) - The Pi Hut,https://thepihut.com/products/stemma-qt-qwiic-jst-sh-4-pin-cable-200mm-long?variant=31257708855358
Qw/ST Pad (I2C Game Controller) - The Pi Hut,https://thepihut.com/products/qw-st-pad-i2c-game-controller
"Adafruit Monochrome 0.91"" 128x32 I2C OLED Display - The Pi Hut",https://thepihut.com/products/adafruit-monochrome-0-91-128x32-i2c-oled-display?variant=31257707151422
Adafruit LSM6DSOX + LIS3MDL - Precision 9 DoF IMU (STEMMA QT / Qwiic) - The Pi Hut,https://thepihut.com/products/adafruit-lsm6dsox-lis3mdl-precision-9-dof-imu?variant=31618642182206
Adafruit MAX17048 LiPoly / LiIon Fuel Gauge and Battery Monitor - STEMMA JST PH & QT / Qwiic - Pimoroni,https://shop.pimoroni.com/products/adafruit-max17048-lipoly-liion-fuel-gauge-and-battery-monitor-stemma-jst-ph-qt-qwiic?variant=40263977467987
LiPo Amigo Pro - Pimoroni,https://shop.pimoroni.com/products/lipo-amigo?variant=39779302506579
```

### Block Diagram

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
    n2["Presto (RP2350)"] -- I2C --- n19["Passive I2C hub"]
    n19 --- n3["PCA9548"] & n16["Qw/ST Pad"] & n20["SSD1306 OLED"] & n21["MAX17048"]
    n3 --- n5["BME690"] & n6["ICP-10125"] & n7["AS7343"] & n8["SCD-41"] & n9["PMSA003I"] & n10["DS3231"] & n22["LSM6DSOX + LIS3MDL"]
    n3 -- Qw/ST to Gravity --- n11["AS3935"]
    n10 --- n14["CR1220 3V battery"]
    n23["2000mAh LiPo battery"] -- JST-PH --- n21
    n21 -- JST-PH --- n24["LiPo Amigo Pro (charger and power button)"]
    n25["USB-C power"] --- n24
    n24 -- power --- n2
    n2 -- I2S --- n15["SPH0645LM4H"]
    n2 -- SD --- n17["Onboard µSD"]
    n2 -- MQTT --- n18["Remote reporting and analysis"]
```
