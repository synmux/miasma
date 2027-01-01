# TODO

> [!CAUTION]
> These are _not_ instructions to a live Claude (or other AI model) session. It is for humans only. Ignore this file.

Note: this file is maintained by **humans only**. AI models should never write to it. They are welcome to read it, if they want an idea of what's coming next.

## Smart Plug

Ordered: Sonoff S60TPG. Verified compat with <https://firmwareliberator.com/devices/sonoff-s60>.

Flash Tasmota (or maybe ESPHome). Control over MQTT with our private broker. Allows us to power cycle the Miasma remotely and completely out of band.

Maybe also add to Home Assistant.

## Pressure bands

Need to ask Mog what their pressure bands are. I believe anything below 1000 hPa is bad for them.

## Update progress

Maybe bring back the I2C OLED, upstream of the multiplexer, to display update progress, status, and information, as we
can't use the main display during flash writes.

If we put it before the QwiicBus bridge, it'll be located near the display, where we want to show information.

## AGC for the light sensor

The AS7343 always reads at 256× gain, which suits neither end. When my lamp was across the room, its brightest band counted 12 out of a possible 18,000, so the Light page would call that too dark. In bright daylight it can clip, and a clipped reading has no colour at all. Miasma should choose the gain itself.

- After each reading, pick the gain for the next one. Aim to keep the brightest band, infrared included, between about a quarter and three quarters of full scale. That gap stops it hopping between two gains.
- If a reading clips, drop several steps at once, because a clipped count doesn't say how far over it was.
- Take one reading per turn, as now. Don't retry straight away, and leave the integration time alone, because longer reads would eat into the loop's time budget.
- Replace the Light page's fixed dark limit (35 mW/m²) with a check that the bands counted enough to trust. Keep the verdict's 10 lux floor, because that has a source. Between the two, show the colour but don't judge it.
- Before choosing that check, measure in a dark room what the bands count at 2048×, with the screen and back LEDs off and then on. Gain amplifies the Presto's own light too, so this decides how dim is too dim.
- ESPHome's matrix has a correction for every gain and our fitted one has none. Check that the colour holds steady with each when the gain changes.

It's done when a lamp across the room gets a colour temperature in the evening, daylight never stays clipped for more than a few seconds, and the temperature doesn't jump when the gain changes.

Show the currently active AGC gain in the engineering UI and send it out via MQTT and to the log.

## VOC data

Currently we use bands for VOCs. There might be an alternative.

The VOC data should affect the verdict if it strays out of the baseline, up or down.

By baseline, I mean that we should have a calibration routine which runs for the first hour or so after boot (allowing for possible spikes in the meantime which should be ignored).

## Things to watch

So the purpose of this unit is to remind Mog when things stray outside healthy ranges. Talking to them I have two more which we should consider for verdicts -

- Whether it's too dark (or too light). Thresholds for this will have to be manually configured. Without configured thresholds, it doesn't affect the verdict.
- Whether it's too hot or too cold. Again, thresholds will have to be manually configured to taste. Without configured thresholds, it doesn't affect the verdict.

I'd like a piezo alert when things stray below 'fair' too. A few very short frequency upsweeps is a good alert sound.

We shouldn't repeat the audible alert more often than once per 10m and we should have some way of saying "I know it sucks, snooze for [period of time]."

## Lightning display

We need to change how lightning is displayed.

- Resize the top bar to 75% pinned to the left.
- Put a new card in the remaining 25% with a lightning icon.
- When no strikes are detected, put a cat icon looking bored (the 'asleep' cat is perfect)
- When there is interference, use the 'alert' cat with the word 'interference'
- When there are strikes, switch to the 'fresh' cat with a count of strikes in the last 1h and the estimated distance of the last strike if you can fit it.
- Switch back to the asleep/alert cat after no strikes in 1h
- Lose the bottom warning about interference
- When a strike occurs, flash the back LEDs twice very briefly at full brightness to simulate lightning (returning to the previous state, controlled by `ambient_light=True` afterward), replace the entire screen with a short lightning strike animation for 5s (animation 1s long max, repeating for the 5s the alert lasts) and the 'alert' cat to represent the cat's surprise
- Decided with Claude on 2026-12-17, not built yet:
  - "The top bar" is Home's verdict card. It shrinks to 324 px, 75% of the 432 px content width, pinned left. The lightning card takes the rest: 96 by 90 px at (360, 60), after a 12 px gutter.
  - The narrower verdict card drops its five-step scale, which stays on the Verdicts page's tiles. Its reason line drops "over N min" (for example "CO2 1240 ppm"). The waiting reason becomes "No readings yet". The cat moves to 14 px in, with a 12 px gap, which leaves 229 px for text: enough for "Waiting" (185 px) and the longest advice, "Find and stop the source" (228 px).
  - The lightning card has the lightning icon at the top left and a cat at scale 2 at the top right. Its states are:
    - quiet: the asleep cat and "Quiet";
    - interference: the alert cat and "Inter-" / "ference" on two lines of prose, because "Interference" (116 px) does not fit the card's 76 px;
    - strikes: the fresh cat, "N in 1 h" (counts capped at 99), and the last strike's distance ("12 km", "0 km" overhead, "far" out of range);
    - no AS3935 data: no cat, and "--".
  - It goes back to quiet or interference after an hour with no strikes.
  - Every cat on the card is drawn in `series-lightning` blue, not its verdict colour, so it can't be mistaken for the air verdict. The design system's one-cat-per-screen rule changes to allow this card's cat.
  - The interference notice in the light tile goes. The lightning card shows interference instead.
  - Strike takeover, the safe version:
    - It takes the full screen for 5 s, on `spectrum-well`, so it is never a white screen, even in Latte.
    - It shows the alert cat and a drawn bolt that flashes no more than twice a second, toggling every 250 ms.
    - Only the bolt's square redraws, through `partial_update()`, so the AS3935 keeps its polls.
    - It runs only for strikes the AS3935 places within 20 km or overhead. A strike out of range or with no estimate never triggers it. On 2026-12-16 the sensor logged 7 false strikes near a laptop.
    - A tap ends it early, and the tap does nothing else. It never interrupts the engineering screen.
  - The design system's "nothing blinks" rule gets an exception for the takeover. Update the bundle, the previews and the READMEs to match when this is built.

Let me know if any of this isn't sensible. I want you to push back on bad decisions. Use the reasoning services to validate your own decisions.
