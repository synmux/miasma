# Sensor co-processor: findings

This document reviews the idea in syn's TODO notes, "ESP32-P4 sensor acquisition over the Presto Qw/ST port", against datasheets, schematics, source code and the soak logs, as of 2026-12-21. That day syn ordered two Pimoroni Pico LiPo 2 XL W boards to be the co-processor, and several level-shifter boards to protect the link. Nothing is built yet. Every decision below is syn's, and [AGENTS.md](AGENTS.md) still governs: no flashing, rewiring, deploys or pushes without syn's approval.

## The short version

- **The link works on paper.** The RP2350 can route UART1 to GPIO 40 and 41, the pins behind the Presto's Qw/ST socket. MicroPython 1.29 accepts them for UART1, and the Presto's schematic shows nothing else on those nets except two 10 kΩ pull-ups, which a UART tolerates.
- **The stated reason is real but small.** In the overnight soak of 2026-12-20, a network step overran the loop's 350 ms budget in 80 of 795 minutes. The longest took 763 ms. A step that long can stretch the gap between two AS3935 polls to about 1.01 s, right at the 1 s that SparkFun's library allows for a lightning event. The bus guard freed SDA 29 times and the bus never stuck.
- **The better reasons are ones the TODO doesn't give.** A co-processor takes up to about 400 mA of sensor load off the Presto's 300 mA regulator. It also brings free pins, which the Presto lacks: an AS3935 IRQ line, a PCA9548 reset and the PMSA003I's SET pin all become possible. Wiring any of them is syn's choice.
- **The ESP32-P4 is the wrong co-processor for this job.** Neither P4 board has the Pimoroni C drivers that Miasma's BME690 and SCD-41 wrappers call. MicroPython runs Python on one P4 core. Neither board's pins can safely take a signal while the board is unpowered. The silicon is mid-transition too: the Stamp-P4 carries a v1.3 chip that Espressif is retiring, and the Waveshare board may arrive with either revision.
- **A Pimoroni RP2350B board is the right one, and syn has ordered the Pico LiPo 2 XL W.** It is the Pico Plus 2 W's design made 24 mm longer, with LiPo charging and a power button. Both boards use the RP2350B, the same chip family as the Presto, so today's wrappers, bus guard and test fakes carry over. Each has a Qw/ST socket that takes the PCA9548 cable as it is and a regulator rated 600 mA, and MicroPython on either can run a second thread on the second core. One catch: Pimoroni's only XL W firmware is MicroPython 1.26.1, whose SCD-41 driver predates the API Miasma calls. The Pico Plus 2 W's 1.29.0 build is the likely fix ([Firmware for the XL W](#firmware-for-the-xl-w)). The boards in hand stay in stock.
- **Leave the network on the Presto.** Once sensors move off the Presto, its TLS steps no longer threaten acquisition. A C5 for 5 GHz is worth pursuing only if a measurement shows 5 GHz beats 2.4 GHz where the Presto sits; physics says it often won't. The XIAO ESP32-C5 can take that measurement on its own, without touching Miasma.

## What the idea is

The Presto gives its Qw/ST pins to a UART. A co-processor becomes the only controller of the PCA9548 and the eight sensor boards behind it. It polls them on its own schedule and sends readings and events to the Presto over the UART. The Presto keeps the screen, touch, history, the card log and the network.

```mermaid
flowchart LR
    subgraph presto["Presto (RP2350B)"]
        ui["Screens, touch, history, card log"]
        net["Wi-Fi, NTP, HTTPS, MQTT"]
    end
    subgraph copro["Co-processor"]
        acq["Sensor loop, bus guard, event queue"]
    end
    mux["PCA9548 at 0x70"]
    boards["Eight sensor boards"]
    presto -- "UART1 on GPIO 40/41 (the Qw/ST wires) + GND" --- copro
    copro -- "I2C at 50 kHz + 3V3 + GND" --- mux
    mux --- boards
```

## Is there a problem to solve?

Measured, not assumed. The figures come from the serial log of the soak that started at 2026-12-20 03:17 and ran 13 hours 16 minutes, unless the table says otherwise.

| Problem                     | Evidence                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | Does a co-processor fix it?                                                                                                                                              |
| --------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| AS3935 poll gaps            | The AS3935 row runs every 250 ms and must poll within `POLL_INTERVAL_MS`, 600 ms, because SparkFun's library gives the host about 1 s to read a lightning event and 1.5 s for a disturber ([`src/miasma/sensors/as3935.py`](src/miasma/sensors/as3935.py)). The heartbeat's slowest run passed `RUN_BUDGET_MS` (350 ms) in 80 of 795 minutes, every time in `network`, with a maximum of 763 ms. A step that starts just before the AS3935 falls due delays the poll to about 250 + 763 = 1013 ms. | Yes. The co-processor's loop has no network steps in it.                                                                                                                 |
| A stuck bus                 | 29 clears, each after a PMSA003I `EIO` that left SDA low, each freed by one clock pulse. Zero stuck-bus reports.                                                                                                                                                                                                                                                                                                                                                                                   | No. The PMSA003I can hold SDA whichever controller reads it, though new edges may change how often. The guard already copes, and it moves with the sensors.              |
| The 3.3 V budget            | The Presto's NCP115 is rated 300 mA. The PMSA003I can take about 200 mA through its charge pump and the SCD-41 175 to 205 mA per measurement, before the RP2350 and Wi-Fi draw anything ([Hardware](https://github.com/synmux/miasma/wiki/Hardware#power)). Nobody has measured the rail.                                                                                                                                                                                                          | Yes, if the co-processor's own supply carries the sensors.                                                                                                               |
| No free pins                | Every RP2350 pin on the Presto but the bare GPIO 0 pad is taken (AGENTS.md, Hardware).                                                                                                                                                                                                                                                                                                                                                                                                             | Yes. Any of the candidates has spare GPIO for the AS3935's IRQ, the PCA9548's RST and the PMSA003I's SET. Each is syn's choice, and the TODO keeps the IRQ out of scope. |
| A sensor fault stops the UI | `breakout_bme69x` and `breakout_scd41` can block forever mid-transfer, which the guard announces but cannot prevent ([The I2C bus](https://github.com/synmux/miasma/wiki/The-I2C-bus#a-stuck-bus)).                                                                                                                                                                                                                                                                                                | Partly. A hang moves to the co-processor, where a watchdog can reset it without taking the screen down.                                                                  |

The "up to 650 ms" for one TLS step in [`src/miasma/network_service.py`](src/miasma/network_service.py) predates this soak, in which whole network ticks reached 763 ms. Before Miasma trusted the WE1 intermediate directly, one TLS step took 1460 ms.

## The link

### What checks out

- **Pin functions.** The RP2350 datasheet's Table 3 (section 1.2.3) gives GPIO 40 F2 as `UART1 TX` and GPIO 41 F2 as `UART1 RX`. The same pins are I2C0 SDA and SCL, which is how Miasma uses them today ([`src/miasma/bus.py`](src/miasma/bus.py)).
- **MicroPython accepts them.** In v1.29.0's [`ports/rp2/machine_uart.c`](https://github.com/micropython/micropython/blob/v1.29.0/ports/rp2/machine_uart.c), an RP2350 TX pin must be even and an RX pin odd, in the pin group that belongs to the UART: `IS_VALID_PERIPH(uart, pin) (((((pin) + 4) & 8) >> 3) == (uart))`. Both 40 and 41 give UART1. The Presto runs Pimoroni's fork of MicroPython, so a bench check on the Presto still has the last word.
- **Nothing else shares the nets.** Sheet 1 of the [Presto schematic](https://cdn-shop.adafruit.com/product-files/6469/P6469+pico_presto_schematic.pdf) runs `I2C_SDA` and `I2C_SCL` from the Qw/ST socket J2 to RP2350 pins 49 and 52. On the QFN-80 package those are GPIO 40 and 41. Each net has a 10 kΩ pull-up (RN1) to 3V3. A UART line idles high, so the pull-ups do no harm. The touch controller has its own nets, `TOUCH_SDA` and `TOUCH_SCL`, on GPIO 30 and 31.
- **UART is the right protocol for two wires.** Two-way SPI needs at least three signals. Making the co-processor an I2C target on its own bus would bring back the failure this project already fights: a target can hold the bus, as [The I2C bus](https://github.com/synmux/miasma/wiki/The-I2C-bus) explains. A UART receiver cannot hold its peer's line.
- **The TODO's arithmetic is right.** CRC-16/CCITT-FALSE over `123456789` gives `0x29B1`. At 115200 baud 8N1, 8 KiB lasts 0.711 s of continuous traffic, and at 460800 baud 0.178 s. The largest decoded frame is 16 + 512 + 2 = 530 bytes. COBS (consistent overhead byte stuffing) adds at most three bytes to it, plus the delimiter, so the 540-byte cap holds.

### What the TODO missed

#### A powered board can feed an unpowered one

GPIO 40 and 41 are ADC pins. The RP2350 datasheet's pin list (Table 1674) gives them the type "Digital IO / Analogue", not the "(FT)" fault-tolerant type of most other GPIO. Table 1680 then limits the voltage on such a pin to IOVDD + 0.5 V. With the Presto unplugged, IOVDD is 0 V, so a co-processor's idle-high TX line on GPIO 41 breaks the absolute maximum rating. The Pico 2 W datasheet says what happens: "If the RP2350 is unpowered, applying a voltage to these GPIO pins will 'leak' through the diode into the IOVDD rail."

With an ESP32 co-processor, neither end of the link is fail-safe, meaning safe to drive while its chip has no power. The ESP32-P4 datasheet (Table 5-4) caps a high input at VDD + 0.3 V. An RP2350 co-processor using GPIO 0 to 25 has no such problem on its own side. The Pico 2 W datasheet says those pins take up to 3.3 V while the chip is unpowered.

Only one wire needs protecting. The Presto cannot harm an unpowered Pico LiPo 2 XL W or Pico Plus 2 W: on both, GP0 and GP1 are FT pads. Nor does the co-processor's RX pin feed the Presto: v1.29.0's rp2 UART driver sets the pin's function and leaves the pad's reset pull-down alone, so nothing on the co-processor pulls GPIO 40 high. Keep it that way, because a pull-up on that pin would feed the Presto too.

##### How much it matters

The datasheet limits the voltage on the pin but gives no current limit, so nothing says how much the pad can take. On a plain wire, only the co-processor's output stage limits the current. A single episode is unlikely to do harm.

What makes it worth fixing is how often it would happen. The cure for a silent Presto is to unplug its USB-C. A co-processor on its own USB cable, for `mpremote`, stays powered, and its idle-high TX then feeds the unpowered Presto through GPIO 41 every time. In the finished build, one shared supply narrows the exposure to the moments when the two regulators ramp at different rates. A part that costs pennies removes it altogether.

##### Fixes, best first

1. **A BSS138 level-shifter board, with 3.3 V on both sides.** Each channel is an N-channel MOSFET with its gate on the low-voltage supply (`LV`) and a 10 kΩ pull-up to each supply, the circuit in NXP's application note AN10441. Feed `LV` from the Presto's 3V3, on pin 2 of its Qw/ST socket (J2), and the high-voltage supply (`HV`) from the co-processor's 3V3; never join the two 3V3 rails. Wire the first channel's `LV` side to GPIO 41 (J2 pin 4, the SCL wire) and its `HV` side to the co-processor's TX. The Presto's own rail then drives the switch, so nothing has to control it:
   - Both powered: a low passes through the MOSFET to within a few millivolts, and the pull-ups make the high.
   - Presto off: the gate sits at 0 V, the MOSFET is off and its body diode is reverse-biased. Only leakage reaches GPIO 41. onsemi's BSS138 datasheet allows at most 100 nA at 30 V, which puts about a millivolt on the pin. While the rail is still falling, the MOSFET can lift GPIO 41 no higher than its own gate, which is the Presto's rail.
   - Co-processor off: a fraction of a milliamp flows from the Presto's pull-ups, through the body diode and the `HV` pull-up, into the co-processor's unpowered 3V3 rail. The resistors cap that current at about 0.2 mA, and the TX pin on that node is an FT pad, so this is harmless. The Presto reads a meaningless level, and the wire contract's CRC rejects whatever bytes it produces.
   - The two rails need not match exactly. With both near 3.3 V, the body diode needs about half a volt across it before it conducts.

   GPIO 40 could stay a plain wire to the co-processor's RX, but channel 2 costs nothing once the board is there, and through it that pin can never feed the Presto either. [Level-shifter wiring](#level-shifter-wiring) gives the connections.

   Pimoroni sells Adafruit's board (product 757) as the [Adafruit 4-channel I2C-safe Bi-directional Logic Level Converter](https://shop.pimoroni.com/products/adafruit-4-channel-i2c-safe-bi-directional-logic-level-converter), £3.25 and in stock on 2026-12-21. The page doesn't give the product number. Its schematic puts every gate on `LV`, as above. The Pi Hut lists that board, SparkFun's BOB-12009 and Pololu's 2595. All three use the same circuit, and The Pi Hut had none of them in stock that day.

2. **One small diode in the co-processor's TX wire**, band (cathode) towards the co-processor and the other end to GPIO 41. The co-processor can then pull the line low but never drive it high. The high comes from the Presto's own 10 kΩ pull-up (RN1) to its own rail, so an unpowered Presto gets only the diode's leakage. It needs no extra wire, but the part matters:
   - A 1N4148 leaks under 20 nA even at 10 V on onsemi's typical curve, so an unpowered Presto's pin stays near 0 V. Its forward drop of about 0.56 V, plus up to about 35 mV from the co-processor's output at 0.27 mA, puts the low near 0.6 V at room temperature, against the RP2350's 0.8 V limit. The low meets the specification with about 0.2 V to spare, and the margin shrinks in the cold. Pimoroni's diode set and The Pi Hut's DFRobot diode pack both include it.
   - A 1N5819, also in the DFRobot pack, gives a low near 0.1 V. But onsemi's typical curve shows about 35 µA of reverse leakage at 3 V and 25 °C. Through the 10 kΩ pull-up, that leakage holds an unpowered Presto's pin near 0.35 V, uncomfortably close to the 0.5 V limit. Leakage also climbs with temperature, so a warm room could take the pin past it. Avoid it here.
   - A small-signal Schottky such as the BAT85 has the virtues of both: at most 240 mV at 0.1 mA, and at most 2 µA of leakage at 25 V. Neither shop lists one.

   The high rises through 10 kΩ. With 20 to 50 pF on the line, it crosses 2.0 V within 0.15 to 0.4 µs, 2 to 4% of a bit at 115200 baud. At 460800 baud the same delay is 7 to 17% of a bit.

3. **A 1 kΩ series resistor** only limits the problem. It caps the current into an unpowered Presto below 3.3 mA, and the datasheet gives no current limit to compare that with. With both boards powered, the low it gives against the Presto's pull-up is 0.3 V. Keep it for the bench, for when nothing better is to hand.

A relay is the wrong tool. Omron's G5V-1, a typical small signal relay, draws 50 mA through its 3 V coil, a sixth of the NCP115's 300 mA, and needs a flyback diode. Worse, Omron guarantees only that it releases once the coil falls to 10% of rated voltage. With 3.3 V on the pin, the limit breaks as soon as the Presto's rail drops below 2.8 V, so a relay powered from that rail holds the contact closed through exactly the stretch that does the damage. The MOSFET and the diode take their high from the Presto's rail and follow it down.

Software gating, where the co-processor keeps TX off until its RX line reads high, is no longer needed. It could only act once the co-processor noticed the change, and it relied on an internal pull-down, which erratum RP2350-E9 breaks on A2 silicon.

##### Level-shifter wiring

syn ordered several of Adafruit's boards on 2026-12-21. Adafruit's design files give the layout:

- Four channels, each a BSS138 with a 10 kΩ pull-up on each side. Channel 1 joins `A1` to `B1`, channel 2 joins `A2` to `B2`, and so on.
- The low-voltage header is printed `LV`, `A1`, `A2`, `A3`, `A4`, `GND`, and the high-voltage header `HV`, `B1`, `B2`, `B3`, `B4`, `GND`. The two `GND` pins are one net, which gives the link its common ground.
- The back of the board gives the ranges: `LV` from 1.8 V up to `HV`, and `HV` from `LV` up to 10 V. Two 3.3 V supplies sit inside both.
- It comes with two loose 6-pin headers to solder on. They sit 0.4 inches apart, so the board fits across a breadboard's centre channel.

With the Pico LiPo 2 XL W, use channels 1 and 2:

| Shifter pin            | Connects to                                       |
| ---------------------- | ------------------------------------------------- |
| `LV`                   | Presto 3V3, Qw/ST socket J2 pin 2                 |
| `GND`, low side        | Presto GND, J2 pin 1                              |
| `A1`                   | Presto GPIO 41 (UART1 RX), J2 pin 4, the SCL wire |
| `A2`                   | Presto GPIO 40 (UART1 TX), J2 pin 3, the SDA wire |
| `HV`                   | XL W 3V3, header pin 36                           |
| `GND`, high side       | XL W GND, header pin 3                            |
| `B1`                   | XL W GP0 (UART0 TX), header pin 1                 |
| `B2`                   | XL W GP1 (UART0 RX), header pin 2                 |
| `A3`, `A4`, `B3`, `B4` | Nothing                                           |

- Never join `LV` to `HV`, or the Presto's 3V3 to the XL W's. Each rail must fall on its own for the switch to work.
- The Presto's socket is a 4-pin JST-SH, so its end needs a JST-SH-to-jumper lead. The XL W needs its own headers soldered on.
- With the XL W off and the Presto on, about 0.3 mA flows from the Presto's TX into the XL W's rail, by channel 2's body diode and `HV` pull-up. Channel 1 adds 0.2 mA. The resistors cap both, and the XL W's pins on that side are FT pads.
- Before trusting it, check it: with the Presto unplugged and the XL W running, `A1` and `A2` should read near 0 V against `GND`.

#### Lost bytes vanish silently

When the receive ring buffer fills, v1.29.0's rp2 UART driver stops draining the hardware FIFO (`ringbuf_free(&self->read_buffer) > 0` in `uart_drain_rx_fifo()`). The 32-byte FIFO then overruns, and the driver ignores the overrun flag: "Overrun Error: We missed at least one byte. Not much we can do here." No exception, no counter. So the sequence numbers and CRC in the TODO's wire contract are how Miasma will ever learn of a loss. They are necessary, not decoration. The buffer is capped at 32766 bytes (`MAX_BUFFER_SIZE`).

#### Smaller corrections

- The firmware raises `timeout_char=0` to at least `13000 / baudrate + 1` ms, which is 1 ms at 115200. Reading only `uart.any()` bytes never waits, so the floor is harmless if the reader does that.
- The DS3231 sits behind the PCA9548, so it moves with the sensors. The Presto restores its clock from the DS3231 at boot, before NTP, and the card log needs the time. So the time messages belong in the first sensor migration, not the "full migration" the TODO puts them in.
- "Leave the P4 radio unused": the P4 has no radio. The radio on each P4 board is the separate C6.
- MicroPython's generic P4 download is not the build for v3 silicon yet. See [The ESP32-P4's own problems](#the-esp32-p4s-own-problems).

#### The sensor bus changes electrically

Moving the bus to another board changes its edges, and the PMSA003I's torn frames depend on edges ([PMSA003I](https://github.com/synmux/miasma/wiki/PMSA003I)).

Today the bus ahead of the PCA9548 has the Presto's 10 kΩ pull-ups in parallel with the PCA9548 board's own. The Pico Plus 2 W has none on its Qw/ST pins (schematic sheets 2 and 3, connector X3), so only the boards' pull-ups remain. If the PCA9548 board's are 10 kΩ, as earlier research recorded, the pull-up doubles from about 5 kΩ to 10 kΩ and the edges rise twice as slowly. NXP's UM10204 sizes pull-ups as Rp(max) = tr / (0.8473 × Cb): at standard mode's 1000 ns rise time, 5 kΩ allows 236 pF of bus and 10 kΩ allows 118 pF. Expect to re-measure the PMSA003I's tear rate and read times on the new controller. The figures in `tests/fake_pmsa003i.py` were measured on the Presto.

## Which co-processor

syn said not every board has to be used. Five candidates were weighed in a decision matrix, with weights chosen here: code and test reuse 5, firmware and silicon risk 4, sensor power headroom 3, link safety 2, bench readiness 2, a future network role 1. Results (higher is better):

| Board                      | Total | What decides it                                                                                  |
| -------------------------- | ----- | ------------------------------------------------------------------------------------------------ |
| Pimoroni Pico Plus 2 W     | 140   | Runs today's code and C drivers; Qw/ST socket; 600 mA regulator; in hand                         |
| Raspberry Pi Pico 2 W      | 106   | Same software story, but recommends under 300 mA on 3V3, has no Qw/ST socket, and may not arrive |
| Waveshare ESP32-P4-WIFI6-M | 69    | Plenty of power, but driver rewrites, a silicon revision lottery and non-fail-safe pads          |
| Seeed XIAO ESP32-C5        | 47    | Dual-band radio, but an open I2C bug, single core, driver rewrites and power quirks              |
| M5Stack Stamp-P4           | 36    | v1.3 silicon on its way out, no headers or buttons, and a supply with no margin                  |

The order survives big changes to the weights. Halve the weight on code reuse and the Pico Plus 2 W still leads the Waveshare board 115 to 64.

The Pico LiPo 2 XL W came up after this ranking. Its chip, memory, radio pins, Qw/ST wiring and regulator match the Pico Plus 2 W's, so it would score the same on everything but firmware risk, where it lacks a Pimoroni 1.29 build.

### Pimoroni Pico LiPo 2 XL W (ordered)

syn ordered two on 2026-12-21, at £17.50 each from Pimoroni (PIM776), so that the boards in hand stay in stock. Pimoroni's four-sheet schematic, dated 2025-07-11, shows the Pico Plus 2 W's design stretched by 24 mm, with a LiPo charger and a power button added. The [Pico Plus 2 W section](#pimoroni-pico-plus-2-w-in-hand) holds for it, except where this list says otherwise.

- **The same core.** RP2350B, 16 MB flash and 8 MB PSRAM, as on the Pico Plus 2 W. The PSRAM's chip select is on GP47 and the RM2 radio on GP23, 24, 25 and 29, again as on the Pico Plus 2 W. Pimoroni says the current batch has the A4 stepping, which fixes erratum RP2350-E9. Check each board when it arrives.
- **Sensor bus.** The Qw/ST socket (X3) is on GP4 (SDA) and GP5 (SCL), I2C0, with no pull-ups, as on the Pico Plus 2 W. [The sensor bus changes electrically](#the-sensor-bus-changes-electrically) applies unchanged.
- **Link pins.** UART0 on GP0 (TX, header pin 1) and GP1 (RX, header pin 2), both FT pads. Keep the link off GP26, GP27 and GP28. A 1 kΩ array (RN2) also ties them to GPIO 40, 41 and 42, ADC pads that are not fault-tolerant, so that Pico add-ons find analogue inputs where a Pico has them.
- **Power.** The same regulator, an AP7366EA-33SN-7 (U8) rated 600 mA, fed from VSYS, which USB reaches through a PMEG40T30ERX Schottky diode (D2). The Pico Plus 2 W's heat estimate holds. 3V3 comes out on header pins 36 and 41.
- **Power button.** Each press flips a flip-flop (U7, a 74LVC1G74) that drives the regulator's enable, and the schematic's note says it comes up on at power-up. A press turns the 3V3 rail off even with USB-C plugged in, which is the co-processor-off case that the level shifter already covers. Header pin 37, `3V3_EN`, reaches the same enable.
- **Battery.** An MCP73831 charges a LiPo at 215 mA, through an XB6096I2S protector. Miasma needs no battery. A cell would keep the board running after USB-C comes out, another case the level shifter covers, and the sensors' few hundred milliamps would drain it.
- **Headers.** It ships without them: two rows of 30 pins to solder.
- **Other pins.** The BOOT button doubles as a user button on GP30 (GP45 on the Pico Plus 2 W). GP43 senses the battery and GP47 selects the PSRAM; cutting a trace frees either. VBUS sensing goes through the radio's WL_GPIO2.

#### Firmware for the XL W

Pimoroni builds the XL W's MicroPython in [pico-lipo](https://github.com/pimoroni/pico-lipo), apart from the Presto's and the Pico Plus 2 W's builds. Its newest release, v1.26.1 (2025-09-26), ships `pimoroni_pico_lipo2xl_w-v1.26.1-micropython.uf2`, built from Pimoroni's MicroPython branch `pico2_w_2025_09_19` and pimoroni-pico commit `431d8ad4` of 2025-09-17. That build won't do as it is:

- Its `breakout_scd41` is a set of module functions: `init(i2c)`, `start()`, `measure()` and so on. Miasma's wrapper builds `BreakoutSCD41(i2c)` ([`src/miasma/sensors/scd41.py`](src/miasma/sensors/scd41.py)), a class pimoroni-pico added on 2026-08-26 in commit `ca122424`, "make it a class so the I2C survives garbage collection". The day before, commit `8a81f596` fixed the offset's units: "temperature offset is degrees, not millidegrees". The 1.26.1 build has neither fix.
- It is MicroPython 1.26.1. Miasma's code and tests target 1.29.

The options, best first:

1. **Pimoroni's Pico Plus 2 W build, `pimoroni_pico_plus2-v1.29.0-micropython.uf2`.** Its board header sets the same GPIO count, flash size, PSRAM pin, radio pins and I2C0 pins as the XL W's. They differ in the user button's pin, the battery and VBUS sensing, and the board name, none of which Miasma uses. Pimoroni doesn't list it for this board, so it is untested. Trying it costs nothing because the RP2350's USB boot mode is in ROM; to get back to it, hold BOOT while powering up.
2. **Build pico-lipo's XL W board against MicroPython 1.29 and pimoroni-pico v1.29.0.** The board files exist, but the build and its upkeep fall to this project.
3. **Pico-lipo v1.26.1 with a second SCD-41 code path.** Not worth it: it means wrapping a driver with known bugs.

### Pimoroni Pico Plus 2 W (in hand)

- **Chip and memory.** RP2350B, 16 MB flash, 8 MB PSRAM, an RM2 module for 2.4 GHz Wi-Fi, USB-C ([Pimoroni](https://shop.pimoroni.com/products/pimoroni-pico-plus-2-w)).
- **Firmware.** Pimoroni's [pimoroni-pico-rp2350 v1.29.0](https://github.com/pimoroni/pimoroni-pico-rp2350/releases/tag/v1.29.0) (2026-08-27) ships `pimoroni_pico_plus2-v1.29.0-micropython.uf2`. Despite the name, its board file sets `PICO_BOARD "pimoroni_pico_plus2w_rp2350"` and turns the CYW43 driver on, so it is the W build. The build includes pimoroni-pico's common breakout list, which contains `breakout_bme69x` and `breakout_scd41`. One caveat: the build clones pimoroni-pico's `main` branch, not the v1.29.0 tag the Presto's firmware pins, so check that both C drivers behave the same.
- **Threads.** The Presto's firmware sets `MICROPY_PY_THREAD (0)`. Pimoroni's Pico Plus 2 build leaves the rp2 default, `MICROPY_PY_THREAD (1)` with `MICROPY_PY_THREAD_GIL (0)`: one extra thread, on the second core, running alongside the main one. MicroPython still calls `_thread` "highly experimental". Confirm with `import _thread` on the board.
- **Sensor bus.** The Qw/ST socket is on GP4 (SDA) and GP5 (SCL), I2C0, so the existing PCA9548 cable plugs straight in. GP4 and GP5 are fault-tolerant pads.
- **Link pins.** UART0 on GP0 (TX) and GP1 (RX) suits the link. Both are fault-tolerant, and the rp2 port keeps the REPL on USB (`MICROPY_HW_ENABLE_UART_REPL (0)`). The Pico Plus 2 W's TX goes to the Presto's GPIO 41, the Qw/ST socket's SCL wire, and its RX comes from GPIO 40, the SDA wire.
- **Power.** The 3V3 rail comes from an AP7366EA-33SN-7 LDO (U8), rated 600 mA. An LDO burns the difference: with VSYS a Schottky drop below 5 V, about 1.2 to 1.4 V falls across it. At 450 mA that is 0.54 to 0.63 W. Diodes gives this package (U-DFN2020-6) 132 °C/W on a minimal pad, and the chip shuts down at 150 °C. At that load the junction would sit about 70 to 85 °C above ambient. The PMSA003I's draw is steady and the SCD-41's comes in bursts, so the average is lower. It is likely to cope, but measure the current and the regulator's temperature before trusting it, and keep the RM2 radio off while the board powers the sensors.

### Raspberry Pi Pico 2 W

The same software story as the Pico Plus 2 W, on an RP2350A with 4 MB flash and no PSRAM. Pimoroni builds `rpi_pico2_w-v1.29.0-micropython.uf2` with the same breakout modules.

It has two drawbacks. Raspberry Pi recommends "to keep the load on this pin under 300 mA" for its 3V3 pin, so the sensors would need their own supply. And it has no Qw/ST socket, so the PCA9548 cable needs a JST-SH-to-jumper lead. If it arrives, keep it as a spare for a second build or for experiments.

### The ESP32-P4's own problems

Both P4 boards share these problems.

- **No Pimoroni C drivers.** `breakout_bme69x` and `breakout_scd41` exist only in Pimoroni's RP2350 firmware. On a P4, the BME690 and SCD-41 wrappers need new pure-Python drivers, and the new drivers need validating against today's readings. The other six wrappers use pure-Python drivers or Miasma's own register code, so they are likely to port; test them.
- **One Python core.** On the esp32 port, the main task and every `_thread` thread are pinned to `MP_TASK_COREID` (core 1 on a dual-core chip), under a GIL (`MICROPY_PY_THREAD_GIL (1)`). The P4's second core runs ESP-IDF's tasks, not Python.
- **The silicon is mid-change.** Espressif's [PCN202600801](https://documentation.espressif.com/PCN202600801_ESP32-P4_Chip_Revision_v3.2_Upgrade_Chip_Revision_v1.3_Demand_Collection_and_EOL_Plan_Description.pdf) (2026-05-20) starts the end-of-life process for revision v1.3 (ESP32-P4NRW16 and NRW32). Its replacement is v3.2, the X parts. It says the two are incompatible in both software and hardware. The chip-marking code tells them apart: `xExx` for v1.3, `xHxx` for v3.2.
- **MicroPython's generic P4 image targets v1.x silicon.** The download page says its generic build is for revision 3 and later, but the v1.29.0 image declares chip revisions v0.1 to v1.99 in both its bootloader and app headers (read from the image here; SHA-256 `3fc33b01…`). So does the C5_WIFI variant. Of the builds checked, only the v1.30 previews of the generic and C6_WIFI variants declare v3.0 to v3.99. On a v3 chip, use a preview or build from source; on v1.3, v1.29.0's PRE_REV3 variant is the honest choice.
- **I2C.** v1.29.0 moved `machine.I2C` to ESP-IDF's new master driver. It defaults to a 50 ms timeout, and the IDF driver resets its own state machine and clears the bus on its timeout paths. MicroPython exposes no `i2c_master_bus_reset()`, and the 50 kHz bus is untested there.
- **ESPHome is no shortcut.** It supports the P4 and has components for the PCA9548 (as `tca9548a`), SCD-41, PMSA003I, AS3935 (which requires the IRQ pin), DS3231 and AS7343. It has none for the BME690, ICP-10125 or LIS3MDL.

### Waveshare ESP32-P4-WIFI6-M

The Pi Hut's pre-soldered variant is Waveshare SKU 31647.

- **Silicon.** The [schematic](https://files.waveshare.com/wiki/ESP32-P4-WIFI6/ESP32-P4-WIFI6.pdf) and current [docs](https://docs.waveshare.com/ESP32-P4-WIFI6) say ESP32-P4NRW32X (v3.x). The Pi Hut's listing and Waveshare's older wiki say NRW32 at 360 MHz, and buyers report receiving both v1.3 and v3.2 boards. Read the marking or run `esptool chip-id` before choosing firmware.
- **Power.** Its strength. An MP1658 buck rated 3 A makes 3.3 V, so the sensor chain is no strain. The limit is the 5 V source; USB-C has no power-delivery negotiation.
- **Pins.** 32 MB of flash. About 23 header GPIO are free of onboard parts, and no strapping pin reaches a header. GPIO 7 and 8 carry 2.2 kΩ pull-ups and an ES8311 codec at 0x18, so pick other pins for the sensor bus.
- **Unused here.** The C6 sits on SDIO (GPIO 14 to 19, reset on GPIO 54) and uses no header pin. USB goes through a CH343P bridge.

### M5Stack Stamp-P4 and its C6 add-on

- **Silicon.** The Stamp-P4 (SKU S013) is an ESP32-P4NRW32: no X, so v1.x. A third party's read-out shows v1.3, and its schematic has the v1.x pin 54. It is exactly the part Espressif is retiring.
- **Bench readiness.** It ships without headers or buttons; manual download mode means holding G35 low while pulsing EN low by hand.
- **Power.** Its 3.3 V comes from an SY8089 buck captioned "DCDC:3.3V_600mA", shared with the P4's own 97 to 150 mA, so the sensor chain would leave no margin.
- **The C6 add-on.** The add-on (SKU A172) is 2.4 GHz only and connects through pins that aren't on the castellations.

It does skip the Waveshare board's codec, SD slot and camera connectors, but those cost nothing when unused. The silicon is the real nonsense, and the Stamp has the worse version of it.

### Seeed XIAO ESP32-C5

- **Chip.** ESP32-C5HR8: one RISC-V core at 240 MHz, 8 MB flash, 8 MB PSRAM, dual-band Wi-Fi 6. Boot logs from two buyers show silicon v1.0, which has erratum SRAM-436, worked around from ESP-IDF 5.5.
- **MicroPython.** It has had a board definition since v1.29.0 (`SEEED_XIAO_ESP32C5`).
- **I2C.** [Issue #18668](https://github.com/micropython/micropython/issues/18668), still open, reports that `machine.I2C(0)` locks up a C5 on v1.27.0; `SoftI2C` worked. The I2C driver has changed since, and nobody has confirmed either way.
- **Power quirks.** Its 3V3 pin is an output only: Seeed's wiki calls it "a power output pin with reverse-current protection", so feed it 5 V or a battery. An open ESPHome report ([#19035](https://github.com/esphome/esphome/issues/19035)) has this board rebooting in a loop at Wi-Fi start-up, with a brownout suspected.
- **Fit.** It would need the same driver rewrites as a P4, on a single core shared with Wi-Fi. It is a poor sensor co-processor and an interesting network experiment.

## The "go nuts" idea: networking on a C5

### The topology is forced

The Presto has one free link, and the sensor co-processor takes it. A network co-processor can therefore only hang off the sensor co-processor: Presto, then co-processor, then C5. Every MQTT message, config fetch, command and log line would cross two links and two wire protocols. That is the cost to weigh.

### What it would buy

1. **No TLS stalls on the Presto.** Once sensors move, those stalls only delay the screen, and syn already accepted about 2 s every 10 minutes.
2. **5 GHz.** Weigh it against physics. Free-space path loss rises with frequency: 20·log10(5500 / 2437) ≈ 7 dB worse at 5.5 GHz than on 2.4 GHz channel 6, before walls. The Presto logged about −78 dBm on 2.4 GHz in the soak. A 5 GHz link from the same access point may come out weaker, and only a measurement will tell.

### What it would cost, from the sources

- **MicroPython on a P4.** It has C5_WIFI variants, built against `esp_hosted` 2.7.0 at v1.29.0, so the C5 must run Espressif's ESP-Hosted co-processor firmware of the same version. Damien George, who leads MicroPython, says that flashing MicroPython onto the C5 "is not the right thing to do" ([issue #19217](https://github.com/micropython/micropython/issues/19217)). The variant assumes ESP-Hosted's SDIO pins for Espressif's P4 function board.
- **ESP-Hosted on a XIAO.** ESP-Hosted supports the C5 over SDIO, SPI and UART, but SDIO uses fixed C5 pins, and on the XIAO two of them (GPIO 13 and 14) are wired to USB. On jumper wires, ESP-Hosted allows only 1-bit SDIO, with leads of 5 cm or less and mandatory pull-ups. SPI needs handshake, data-ready and reset lines as well. Either way it means a custom MicroPython build for the P4 and a matching slave build for the C5.
- **5 GHz in MicroPython.** MicroPython 1.29.0 has no band selection. Its `network_wlan.c` says "No Explicit support for 5GHz here, yet", so the C5 picks a band itself.
- **ESP-AT.** It runs on the C5 and speaks MQTT and HTTP over TLS, but holds one certificate authority (CA) for MQTT, which fights Miasma's multi-root trust policy.
- **The cheaper alternative.** If the network ever moves off the Presto, the co-processor's second core and RM2 radio can carry it with no new wire protocol, though only on 2.4 GHz.

### A cheaper first step

Measure before building. Flash the XIAO with MicroPython's `SEEED_XIAO_ESP32C5` v1.29.0 build, power it from USB where the Presto sits, and compare `network.WLAN(network.STA_IF).scan()` results for the home network's 2.4 GHz and 5 GHz access points. Each tuple is `(ssid, bssid, channel, RSSI, security, hidden)`, and a channel above 14 is 5 GHz. Check which antenna came in the box first: The Pi Hut lists a 2.4 GHz flexible printed-circuit (FPC) antenna, while Seeed lists a dual-band one. The test touches nothing in Miasma. Keep the network name out of anything committed.

## Changes to the TODO's plan

With the Pico LiPo 2 XL W as the co-processor, the TODO's sequence mostly stands, with these changes:

- **Drop the P4-specific work.** The driver compatibility matrix, firmware variants and revision checks go. The co-processor runs Miasma's own `src/miasma/sensors/`, `multiplexer.py` and `bus.py` with new pin numbers, so `multiplexer.py` stays the only channel map.
- **Time travels with the DS3231 from the start.** See [Smaller corrections](#smaller-corrections).
- **Protect the link electrically** before the first power-cycle test. See [A powered board can feed an unpowered one](#a-powered-board-can-feed-an-unpowered-one).
- **Re-measure the PMSA003I** on the new controller and pull-ups before changing anything else. The bus speed stays 50 kHz.
- **Measure the co-processor's supply.** Measure the current through its regulator, with the meter on its amp range as [Hardware](https://github.com/synmux/miasma/wiki/Hardware#power) explains, and the regulator's temperature, with all sensors running.
- **Keep the co-processor away from the AS3935.** The Presto set off about 4.5 disturbers a second when right next to it ([AS3935](https://github.com/synmux/miasma/wiki/AS3935)). The RP2350's core regulator switches through an inductor, and the AS3935 datasheet lists inductor-based DC-DC converters among the noise sources to avoid.
- **Decide where the co-processor's code lives.** AGENTS.md assumes one device: `src/` is the Presto, deploy copies all of it, and the tests cover one application. A second device needs its own entry point and recipes. Where its code lives is syn's call.

## Rules in AGENTS.md this would change

Each is syn's decision. They are listed here so that none is missed:

- "Every RP2350 pin but GPIO 0 (a bare pad) is taken", which lists 40/41 as Qw/ST, and "Add hardware over I2C only". The Presto would have no I2C bus of its own, so every future board goes to the co-processor.
- The Hardware section's chain, "Qw/ST → PCA9548 `0x70` → one board per channel", and "No Qw/ST connector is free".
- The Power section. The sensors would no longer share the NCP115.
- The bus-reset co-processor's rule that it never becomes an I2C controller. A sensor co-processor _is_ the controller, so a PCA9548 reset from its own GPIO is a different, simpler design. The TODO already requires agreement before the two are merged.
- "Keep the AS3935 away from the Presto and other electronics" now covers a second board.
- The device-safety list and recipes would need entries for the second board.

## First bench steps

Each step is reversible, and each stops for syn's review before the next.

1. Solder headers to one XL W and flash it with `pimoroni_pico_plus2-v1.29.0-micropython.uf2` ([Firmware for the XL W](#firmware-for-the-xl-w)). Check that it boots and that `gc.mem_free()` counts the 8 MB of PSRAM. Try `import _thread`, `import breakout_bme69x` and `from breakout_scd41 import BreakoutSCD41`, and read the RP2350 stepping. If the build misbehaves, stop there for syn's choice of firmware.
2. With the Presto unplugged from the sensors, move the PCA9548 cable to the XL W's Qw/ST socket. Run the sensor check from it, then a soak, and compare tear rates, read times and the regulator's current and temperature against the Presto's.
3. Loop GP0 to GP1 on the XL W alone. Then solder headers to a level shifter, wire it as [Level-shifter wiring](#level-shifter-wiring) shows, and check `A1` and `A2` with the Presto unplugged. Then prove echo both ways while the Presto draws, polls touch and runs Wi-Fi.
4. Only then build the wire contract, following the TODO's gates.

## Open questions

- Does the Presto's firmware accept `UART(1, tx=Pin(40), rx=Pin(41))`? Upstream says yes; the Presto has the final word.
- Does the Pico Plus 2 W's 1.29.0 build run everything Miasma needs on the XL W: PSRAM, both cores, and the radio if the network ever moves?
- Do the XL W boards carry A4 silicon, as Pimoroni says? Is the Pico Plus 2 W in hand A2 or A4?
- Do pimoroni-pico `main`'s BME690 and SCD-41 drivers match the v1.29.0 tag the Presto pins?
- How hot does the AP7366 run with all eight boards and the PMSA003I's fan going?
- How do the PMSA003I's tear rate and `EIO` count change on the new controller and pull-ups?
- Does a second thread on the co-processor interfere with the CYW43 driver or `gc`? The answer matters only if the network moves there.
- Would 5 GHz beat 2.4 GHz where the Presto sits? The XIAO can answer that cheaply.

## Sources

Primary sources, read on 2026-12-21:

- Raspberry Pi, [RP2350 datasheet](https://datasheets.raspberrypi.com/rp2350/rp2350-datasheet.pdf), build of 2026-11-19: Table 3 (GPIO functions), Tables 1673 and 1674 (pin types and list), Table 1680 (absolute maximum ratings), Table 1683 (IO electrical characteristics), Appendix D.5.1 (RP2350-E9), Appendix C.2.1 (A3 fixes).
- Level shifters: Adafruit's [4-Channel-Level-Shifter-PCB](https://github.com/adafruit/4-Channel-Level-Shifter-PCB) schematic and board file (product 757: nets, header order, silkscreen), SparkFun's [BOB-12009 schematic](https://cdn.sparkfun.com/datasheets/BreakoutBoards/Logic_Level_Bidirectional.pdf), Pololu's [2595 page](https://www.pololu.com/product/2595), and onsemi's [BSS138 datasheet](https://www.onsemi.com/pdf/datasheet/bss138-d.pdf) (IDSS).
- Diodes: onsemi's [1N914/1N4148 datasheet](https://www.onsemi.com/pdf/datasheet/1n914-d.pdf) (Figures 2, 4 and 6), onsemi's [1N5817 to 1N5819 datasheet](https://www.onsemi.com/pdf/datasheet/1n5817-d.pdf) (Figures 7 and 9), and Nexperia's [BAT85 datasheet](https://assets.nexperia.com/documents/data-sheet/BAT85.pdf) (Table 7).
- Omron, [G5V-1 datasheet](https://omronfs.omron.com/en_US/ecb/products/pdf/en-g5v_1.pdf): coil ratings.
- Retailers, read on 2026-12-21: Pimoroni's [Adafruit level converter](https://shop.pimoroni.com/products/adafruit-4-channel-i2c-safe-bi-directional-logic-level-converter) and [diode set](https://shop.pimoroni.com/products/diode-set-120-pcs); The Pi Hut's [DFRobot diode pack](https://thepihut.com/products/diode-pack-100-pcs) and [logic level converters](https://thepihut.com/collections/logic-level-converters).
- Raspberry Pi, [Pico 2 W datasheet](https://datasheets.raspberrypi.com/picow/pico-2-w-datasheet.pdf): the 3V3 load guidance and the ADC-pin note.
- Pimoroni, [Presto schematic](https://cdn-shop.adafruit.com/product-files/6469/P6469+pico_presto_schematic.pdf), sheet 1.
- Pimoroni, [Pico Plus 2 W](https://shop.pimoroni.com/products/pimoroni-pico-plus-2-w) and its [schematic](https://cdn-shop.adafruit.com/product-files/6243/Pimoroni_Pico_Plus_2_W_Schematic.pdf), sheets 1 to 3.
- Pimoroni, [Pico LiPo 2 XL W](https://shop.pimoroni.com/products/pimoroni-pico-lipo-2-xl-w) (price, stepping and board notes), its [schematic](https://cdn.shopify.com/s/files/1/0174/1800/files/Pimoroni_Pico_LiPo_2_XL_W_Schematic.pdf), sheets 1 to 4, and its [pinout](https://cdn.shopify.com/s/files/1/0174/1800/files/ppico_lipo_2_xl_w_pinout_diagram.pdf).
- Pimoroni, [pico-lipo v1.26.1](https://github.com/pimoroni/pico-lipo/tree/v1.26.1) (`ci/micropython.sh`, `boards/pimoroni_pico_lipo2xl_w/`); pimoroni-pico commits [`ca122424`](https://github.com/pimoroni/pimoroni-pico/commit/ca1224245767da8ca12bf9c2500d9a8e452d9bc8) and [`8a81f596`](https://github.com/pimoroni/pimoroni-pico/commit/8a81f59687d932c5a13a9a3f03e4069203141242); and [`pimoroni_pico_plus2w_rp2350.h`](https://github.com/pimoroni/pimoroni-pico-rp2350/blob/v1.29.0/boards/pimoroni_pico_plus2/pimoroni_pico_plus2w_rp2350.h) in pimoroni-pico-rp2350 v1.29.0.
- Diodes, [AP7366 datasheet](https://www.diodes.com/assets/Datasheets/AP7366.pdf): thermal resistance, thermal shutdown, package codes.
- MicroPython v1.29.0: [`ports/rp2/machine_uart.c`](https://github.com/micropython/micropython/blob/v1.29.0/ports/rp2/machine_uart.c), [`ports/rp2/mpconfigport.h`](https://github.com/micropython/micropython/blob/v1.29.0/ports/rp2/mpconfigport.h), [`ports/esp32/network_wlan.c`](https://github.com/micropython/micropython/blob/v1.29.0/ports/esp32/network_wlan.c), [`ports/esp32/main/idf_component.yml`](https://github.com/micropython/micropython/blob/v1.29.0/ports/esp32/main/idf_component.yml), [`ports/esp32/boards/ESP32_GENERIC_P4`](https://github.com/micropython/micropython/tree/v1.29.0/ports/esp32/boards/ESP32_GENERIC_P4); the [ESP32_GENERIC_P4 downloads](https://micropython.org/download/ESP32_GENERIC_P4/); the [Threads wiki page](https://github.com/micropython/micropython/wiki/Threads).
- Pimoroni firmware: [presto `boards/presto/mpconfigboard.h`](https://github.com/pimoroni/presto/blob/main/boards/presto/mpconfigboard.h), [pimoroni-pico-rp2350 v1.29.0](https://github.com/pimoroni/pimoroni-pico-rp2350/tree/v1.29.0) (`boards/pimoroni_pico_plus2/`, `ci/micropython.sh`), and [pimoroni-pico `micropython-common-breakouts.cmake`](https://github.com/pimoroni/pimoroni-pico/blob/v1.29.0/micropython/modules/micropython-common-breakouts.cmake).
- Espressif: [ESP32-P4 datasheet v0.7](https://documentation.espressif.com/esp32-p4_datasheet_en.pdf), [PCN202600801](https://documentation.espressif.com/PCN202600801_ESP32-P4_Chip_Revision_v3.2_Upgrade_Chip_Revision_v1.3_Demand_Collection_and_EOL_Plan_Description.pdf), the [chip revision v3.x user guide](https://documentation.espressif.com/esp32-p4-chip-revision-v3.x_user_guide_en.pdf), [ESP32-C5 datasheet](https://documentation.espressif.com/esp32-c5_datasheet_en.pdf), [ESP-Hosted getting started](https://github.com/espressif/esp-hosted-mcu/blob/main/docs/getting-started-mcu.md), [ESP-AT for the C5](https://docs.espressif.com/projects/esp-at/en/latest/esp32c5/index.html).
- Waveshare: [ESP32-P4-WIFI6 docs](https://docs.waveshare.com/ESP32-P4-WIFI6) and [schematic](https://files.waveshare.com/wiki/ESP32-P4-WIFI6/ESP32-P4-WIFI6.pdf).
- M5Stack: [Stamp-P4](https://docs.m5stack.com/en/core/Stamp-P4) and [Stamp-AddOn C6 for P4](https://docs.m5stack.com/en/stamp/Stamp-AddOn_C6_For_P4).
- Seeed: [XIAO ESP32-C5 getting started](https://wiki.seeedstudio.com/xiao_esp32c5_getting_started/) and its [schematic](https://files.seeedstudio.com/wiki/XIAO_ESP32C5/res/Seeed_Studio_XIAO_ESP32C5.pdf).
- ESPHome: [component index](https://esphome.io/components/) and the [ESP32 platform](https://esphome.io/components/esp32/).
- NXP, [UM10204 I2C-bus specification](https://www.nxp.com/docs/en/user-guide/UM10204.pdf), section 7.1 (pull-up sizing).
- Miasma: the serial log of the soak from 2026-12-20 03:17 (kept locally; `logs/` is not committed), [`src/miasma/readout_probes.py`](src/miasma/readout_probes.py), [`src/miasma/sensors/as3935.py`](src/miasma/sensors/as3935.py), [`src/miasma/network_service.py`](src/miasma/network_service.py), [`src/miasma/bus.py`](src/miasma/bus.py), and the wiki pages linked above.
