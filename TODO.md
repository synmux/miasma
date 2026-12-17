# TODO (for humans)

Note: this file is maintained by **humans only**. AI models should never write to it. They are welcome to read it, if they want an idea of what's coming next.

1. Gas sensor on the BME690 is quoted in ohms. I'm aware that it only provides a relative value which doesn't directly map to a VOC value, but is there any way we can make it more useful? Perhaps by building a baseline and detecting excursions? I have an isopropyl alcohol spray bottle which has been validated to piss it off, dropping the resistance reading.
2. The light band sensor. I think the most useful output here might be colour temperature of the light. Can we calculate it? Does the code allow us to pull it directly? We might also show some bar graphs to make it look pretty. Or maybe a pie chart, each segment coloured as the centre frequency of the band.
3. If disturbers on the AS3935 spike, warn the user to move the sensor box further away from the Presto or other electronic devices.
4. After some times, AS3935 disturbers starts to climb. Maybe we should reset the chip every so often, if possible.
5. OTA is ideal. Alternatively, or in addition, a way to tweak config values remotely would be useful. HTTP fetches over wifi would work for this. Perhaps periodic, with the ability to trigger it manually over MQTT if MQTT can run bidi?
6. Maybe a watchdog with a 24h period. Rebooting every 24h might clear up issues, and if we use the watchdog, no code errors can get in the way. Actually, perhaps two watchdogs? One refreshed by the code with a 10m period or similar to detect hangs, and one with a 24h period which the code doesn't refresh so that a reboot happens every 24h regardless.
7. The light curves are provisional. Allow us to recalibrate by storing the curves on the SD card, then having a button in the engineering screen to calibrate the lamps, asking for warmest then coolest, and writing new curves. We can leave our curves for now intact as defaults, and we'll prefer SD stored curves if they exist.
8. Here's my idea about lightning for the home screen. Let me know if any of this isn't sensible. I want you to push back on bad decisions.
  - Resize the top bar to 75% pinned to the left.
  - Put a new card in the remaining 25% with a lightning icon.
  - When no strikes are detected, put a cat icon looking bored (the 'asleep' cat is perfect)
  - When there is interference, use the 'alert' cat with the word 'interference'
  - When there are strikes, switch to the 'fresh' cat with a count of strikes in the last 1h and the estimated distance of the last strike if you can fit it.
  - Switch back to the asleep/alert cat after no strikes in 1h
  - Lose the bottom warning about interference
  - When a strike occurs, replace the entire screen with a short lightning strike animation for 5s (animation 1s long max, repeating for the 5s the alert lasts) and the 'alert' cat to represent the cat's surprise
