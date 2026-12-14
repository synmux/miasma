# TODO (for humans)

Note: this file is maintained by **humans only**. AI models should never write to it. They are welcome to read it, if they want an idea of what's coming next.

1. A sensor test screen after the splash screen and before the main screen, displaying each sensor's status. Hold the display for 10 seconds or until touch event. Green for available and reponsive modules. Red for modules not responding (or for which we lack code, like the PMSA003I).
2. PMSA003I: it's the only board without a module, because it has no driver. Porting Adafruit's driver is the natural next job. Remember that it wants 30 seconds before any readings can be trusted. 30 seconds after *what*, I'm not certain. Power on presumably. Do we also need to wait between reads?
3. Replace the main screen with an (ugly is fine) readout for all sensors, including ones which are not responding (mark them in red).
