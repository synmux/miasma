# TODO (for humans)

Note: this file is maintained by **humans only**. AI models should never write to it. They are welcome to read it, if they want an idea of what's coming next.

1. PMSA003I: it's the only board without a module, because it has no driver. Porting Adafruit's driver is the natural next job. Remember that it wants 30 seconds before any readings can be trusted. 30 seconds after *what*, I'm not certain. Power on presumably. Do we also need to wait between reads?
2. Gas sensor on the BME690 is quoted in ohms. I'm aware that it only provides a relative value which doesn't directly map to a VOC value, but is there any way we can make it more useful? Perhaps by building a baseline and detecting excursions? I have an isopropyl alcohol spray bottle which has been validated to piss it off, dropping the resistance reading.
3. The light band sensor. I think the most useful output here might be colour temperature of the light. Can we calculate
   it? Does the code allow us to pull it directly? We might also show some bar graphs to make it look pretty. Or maybe a
   pie chart, each segment coloured as the centre frequency of the band.
4. If disturbers on the AS3935 spike, warn the user to move the sensor box further away from the Presto or other
   electronic devices.
5. After some times, AS3935 disturbers starts to climb. Maybe we should reset the chip every so often, if possible.

