# PMSA003I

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

The six particle counts are `particles_over_0_3um_per_100ml`, `particles_over_0_5um_per_100ml`, `particles_over_1_0um_per_100ml`, `particles_over_2_5um_per_100ml`, `particles_over_5_0um_per_100ml`, and `particles_over_10um_per_100ml`. Each one counts the particles larger than its size in 0.1 L of air.

The sensor refreshes its frame every 2.3 s in steady air, and every 200 to 800 ms while the concentration changes fast. A read between refreshes returns the last frame again, so reads need no gap between them. In ten pairs of reads with no gap, both reads of each pair returned the same whole frame. Its readings need `WARM_UP_MS` to settle after it wakes. Here that means after it powers up, because the wrapper never puts it to sleep.

The development Presto read the sensor on 2026-12-15 through `machine.I2C` at 100 kHz, in clean indoor air:

- Every read started at the frame's first byte, even straight after a 1-, 2-, 5-, 16-, or 31-byte read. So a plain read never falls out of step with the frame, and the wrapper needs no write to set a register.
- The 76 whole 32-byte reads that the test timed took 3.205 to 3.219 ms, so the sensor stretched the clock in none of them, and `machine.I2C`'s 50 ms timeout has room.
- Some reads came back torn. Partway through, the rest of the frame read `0xff`, and sometimes the byte before that came back garbled. One read in 40 tore with 250 ms between reads, and 7 in 600 with 30 ms between them. The tear fell anywhere from byte 4 to byte 30. The check code caught every torn frame, and the next read was whole each time.
- With 30 ms between reads, 4 reads in 600 failed with `EIO`. After each one the sensor held SDA low until the bus guard's first clock pulse freed it. [A stuck bus](../bus.md#a-stuck-bus) explains why that matters.
- Every PM figure read 0 µg/m³, and the sensor counted between 27 and 49 particles over 0.3 µm in each 0.1 L. The version byte read `0x97` and the error code `0x00` in every whole frame.

A sensor that replaced its frame mid-read would give valid bytes from two frames instead. In steady air the frame changes every 2.3 s, so a 3.2 ms read would meet a change about once in 700 reads, far less often than the tears came. A RAKwireless engineer saw the same `0xff` tail after byte 5 with one controller and not with another, and blamed that controller's I2C clock signal. So later on 2026-12-15 the bus moved to 50 kHz, half the top of standard mode, which gives the sensor twice as long for each clock edge. At 50 kHz a 32-byte read took 6.311 to 6.337 ms and a 1-byte read about 440 µs, and all ten modules passed the sensor check.

The overnight soak test of 2026-12-16 read the sensor every 10 s for 11 hours at 50 kHz, and `logs/20261216T033800.log` holds every failed attempt:

| Measure                                                  | Count       | Rate                                                                                                                    |
| -------------------------------------------------------- | ----------- | ----------------------------------------------------------------------------------------------------------------------- |
| Attempts                                                 | about 4,080 |                                                                                                                         |
| Torn frames                                              | 62          | 1 attempt in 66, 1.5%                                                                                                   |
| `EIO`                                                    | 35          | 1 attempt in 117                                                                                                        |
| `EIO` that left SDA held                                 | 19          | 19 of the 35                                                                                                            |
| Reads that got a good frame on a second or third attempt | 92          | all but one of the reads that met a torn frame or an `EIO`                                                              |
| Reads that failed                                        | 4           | each at the multiplexer's read-back, which `select()` now tries again, as [Multiplexer](../bus.md#multiplexer) explains |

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

Three failed attempts take about 80 ms at 50 kHz. A timeout, or a bus clear that waits for a held SCL, adds up to 50 ms each, so a read can take about 180 ms. Keep that within the live readout's `RUN_BUDGET_MS`, 350 ms.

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
