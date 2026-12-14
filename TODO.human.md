# TODO (for humans)

Note: AI models should ignore this file completely, both reading and writing. Pretend it does not exist.

1. ICP-10125 and AS7343 firmware bugs: these are still waiting for your call on whether to fix, replace or report them.
2. PMSA003I: it's the only board without a module, because it has no driver. Porting Adafruit's driver is the natural next job.
3. A sensor test screen after the splash screen and before the main screen, displaying each sensor's status. Hold the display for 10 seconds or until touch event.
4. Replace the main screen with an (ugly is fine) readout for all sensors, including ones which are not responding (mark them in red).
