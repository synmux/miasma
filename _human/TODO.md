# TODO

> [!CAUTION]
> These are _not_ instructions to a live Claude (or other AI model) session. It is for humans only. Ignore this file.

Note: this file is maintained by **humans only**. AI models should never write to it. They are welcome to read it, if they want an idea of what's coming next.

## VOC data

The VOC data should affect the verdict if it strays out of the baseline, up or down. By baseline, I mean that we should have a calibration routine which runs for the first hour or so after boot (allowing for possible spikes in the meantime which should be ignored). This may already have been built.

## OTA

We have MQTT comms, which is great, and HTTP fetches for the config. This sets us up for OTA. Let's have OTA. Plan out how it should work before you start building; you should already be in plan mode. I may want to back and forth parts of the plan.

## Watchdog

Maybe a watchdog with a 24h period. Rebooting every 24h might clear up issues, and if we use the watchdog, no code errors can get in the way. Actually, perhaps two watchdogs (can we set two watchdogs?). One refreshed by the code with a 10m period or similar to detect hangs, and one with a 24h period (can we set watchdogs that long?) which the code doesn't refresh so that a reboot happens every 24h regardless.

## Light curves

The light curves are provisional. Allow us to recalibrate by storing the curves on the SD card, then having a button in the engineering screen to calibrate the lamps, asking for warmest then coolest, and writing new curves. We can leave our curves for now intact as defaults, and we'll prefer SD stored curves if they exist. The calibration routing should stretch the saved curve out a little bit so that the provided warmest and coolest don't actually sit at the hard ends, but do still represent 'fresh' and 'foul' respectively. The calibration routine should warn the user to train when there is no sunlight. We should then start to see values in the LIGHT section of the home screen.

See @COLOUR-TEMPERATURE.md for **much** more on this.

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
