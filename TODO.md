# TODO (for humans)

Note: this file is maintained by **humans only**. AI models should never write to it. They are welcome to read it, if they want an idea of what's coming next.

1. Replace the main screen with an (ugly is fine) live readout for all sensors, including ones which are not responding (mark them in red). Choose refresh rate carefully - it doesn't need to refresh every 2ms. If the driver wants a wait between data reads, that's a good reason to wait that long between updates. Keep the splash followed by sensor test, just replace the main screen.
2. PMSA003I: it's the only board without a module, because it has no driver. Porting Adafruit's driver is the natural next job. Remember that it wants 30 seconds before any readings can be trusted. 30 seconds after *what*, I'm not certain. Power on presumably. Do we also need to wait between reads?
