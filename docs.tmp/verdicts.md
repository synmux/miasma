# Verdicts

Home's verdict card shows the worst of four readings' levels, and the Verdicts page shows each reading's own. Each reading takes one of five levels, from `fresh` through `fair`, `stale` and `poor` to `foul`. A reading at `stale` or worse brings one line of advice. Some readings have no level and stay out of the worst: a missing sensor, the PMSA003I while it settles, light under 10 lux, and the blue share outside the evening and the night. The gas resistance has a level only when the config file gives it boundaries. When two readings share the worst level, the first in tile order names it: CO2, PM2.5, gas, then light.

syn delegated the numbers on 2026-12-16, on condition that each rests on a citable source. A research pass with structured reasoning chose them, and the text below says where a figure is Miasma's own choice. The numbers in brackets point to the sources at the end of this section.

On 2026-12-18 syn chose to make the boundaries between the five levels configurable, from the config file's `verdicts` object, as [The config file](network.md#the-config-file) describes. The table in this section holds what Miasma uses when the file gives none for a reading, and the sources speak for those numbers alone. A boundary in the file is syn's own choice, and nobody has to cite a source for it. The margins, the averaging and confirming windows, the floors and the light's cap stay in the code, and the file cannot change them.

| Reading | `fresh` up to | `fair` up to | `stale` up to | `poor` up to | Judged on                                 |
| ------- | ------------- | ------------ | ------------- | ------------ | ----------------------------------------- |
| CO2     | 800 ppm       | 1000 ppm     | 1500 ppm      | 2000 ppm     | the mean of the last 5 one-minute means   |
| PM2.5   | 15 ug/m3      | 49 ug/m3     | 73 ug/m3      | 100 ug/m3    | the mean of the last 15 one-minute means  |
| Light   | 21.7% blue    | 27.4% blue   | 29.2% blue    | 31.9% blue   | the latest reading, in the evening window |

## CO2

Approved Document F, the SAGE environmental modelling group and SAMHE all take 800 ppm to show a well-ventilated room [2] [3] [4]. Germany's Umweltbundesamt calls under 1000 ppm harmless and over 2000 ppm unacceptable [5], and the Air Quality Expert Group's report for Defra calls under 1000 good [6]. HSE says a room "consistently higher than 1500ppm" has poor ventilation [1]. For naturally ventilated schools, Building Bulletin 101 asks for a daily mean under 1500 ppm and no more than 20 consecutive minutes over 2000 ppm [7].

`poor` and `foul` need every one of the last 20 minutes over the limit, after Building Bulletin 101's 20 minutes and HSE's "consistently". The 5-minute mean follows the Department for Education's advice to wait 5 minutes for a reading to settle [8].

## PM2.5

15 ug/m3 is the WHO's 2021 24-hour guideline, which covers indoor air too [10]. The other limits are Defra's hourly triggers for a Moderate, High and Very High day in the Daily Air Quality Index: "under 50", "under 74" and "under 101", in whole ug/m3 [11]. Defra's triggers need two hours in a row "to avoid false triggers from short term measurement spikes". Here `poor` and `foul` need the hour's mean, over at least 45 minutes of readings, to reach the same level as the 15-minute mean. Until an hour of history exists, PM2.5 stops at `stale`.

The 15-minute window is Miasma's own choice. An event in the soak log of 2026-12-16 peaked at 271 ug/m3. Its highest 5-minute mean was 143, which reads `foul`. Its highest 15-minute mean was 65, which reads `stale`, and its highest hourly mean was 31, which reads `fair`.

## Gas

The gas resistance has a level only when the config file gives it boundaries, in `verdicts.gas_kohm`. No source maps a raw metal-oxide resistance to a level, and each sensor reads differently. Bosch says the raw signal "is influenced by parameters other than VOC concentration (e.g. humidity level)" [13]. Bosch offers its index only through the closed BSEC library, which Miasma cannot run. So Miasma has no default boundaries for gas, and syn sets them from the logs of their own Presto. Without them the Verdicts tile shows the resistance in kohm, or `settling` for 30 minutes after the first reading while the plate settles, and no level.

With boundaries, Miasma judges the gas as it judges CO2, with no confirming window. Every one of these rules is Miasma's own choice, and no source backs any of them:

- The level follows the mean of the last five one-minute means of the resistance, in kohm, rounded to the tile's one decimal place. The history keeps single-precision floats, which put the mean of five minutes of a reading that equals a boundary just under it, so the rounding puts it back on the boundary.
- A lower resistance is worse, so each boundary is the lowest value of its level.
- The level worsens at once. It improves only once the resistance is 10% above the better level's boundary, as PM2.5's margin works, so that a reading on a boundary cannot make the card flicker.
- The advice is `Open a window` at `stale`, `Find the smell, air out` at `poor` and `Air the whole room now` at `foul`.

In the code, `_gas_verdict()` judges the negative of the mean against the negative boundaries, so that `level_for()` and `VerdictMemory.settle()`, which take rising limits, work as they do for CO2. Its margin function takes the absolute value of the limit that it is given.

A baseline that learns the room's clean air, as syn suggested in `_human/TODO.md`, could replace fixed boundaries later. Logs must first show that it catches real events and stays quiet through showers and cooking.

## Light

The blue share's limits mark 3300 K, 5300 K, 6500 K and 10000 K, as `frontend/design-system/components/LightScreen/README.md` explains. On 2026-12-17 syn chose to calibrate them on one of their tunable LED lamps, which read 18.3% blue at its warmest, taken as 2700 K, and 29.2% at its coolest, taken as 6500 K. The limits interpolate between the two in mired. The first design's limits, 9%, 17%, 20% and 24% from ideal blackbodies, judged that lamp's warmest light `stale`. syn plans a calibration from the engineering screen, with the curves stored on the card. Brown and others' 2022 consensus wants bright, blue-rich light by day [14]. From at least three hours before bedtime, it wants dim light "depleted in short wavelengths".

The share therefore counts only in an evening window, which `miasma.twilight` works out for each day. The window opens at civil dusk or at 20:30, whichever comes later, and closes at civil dawn or at 06:00, whichever comes earlier, in UK time. Civil dusk and dawn come from NOAA's solar equations at a nominal 54 N, 2.5 W, so the repository names no location. In winter the window runs from 20:30 to 06:00, and in mid-June from about 22:37 to 03:43. 20:30 and 06:00 are Miasma's own choices, from UK Biobank's average sleep onset of 23:45 [15].

`miasma.twilight` needs only `math`, so the logic tests, `tests/test_twilight.py` among them, run it on the Unix port.

Below 10 lux, or 70 mW/m2 over the visible bands, there is no light verdict. Daylight-like light that dim is under the consensus's limit of 10 lux of melanopic equivalent daylight illuminance by definition [16]. On Home and the Verdicts page the light counts as `stale` at worst because no source sets a harm threshold for a blue share. The Light page keeps all five levels at any hour. Outside the window its advice says when the share starts to count, as in `Counts from 20:30`.

## Margins

A level worsens at once. It improves only once the value is a margin inside the better level's limit, so that a reading on a boundary cannot make the card flicker. The margin is 50 ppm for CO2, 10% of the limit for PM2.5 and for gas, and one point for the blue share. The margins are Miasma's own choice, the CO2 margin five times the SCD-41's repeatability [9]. With boundaries from the config file, the CO2 margin stays 50 ppm and the PM2.5 margin is 10% of the file's limit. `VerdictMemory` keeps each reading's last level, and forgets a reading's level when the file changes that reading's boundaries.

## Advice

| Reading | `stale`                  | `poor`                     | `foul`                     |
| ------- | ------------------------ | -------------------------- | -------------------------- |
| CO2     | `Open a window`          | `Open windows wide`        | `Air the whole room now`   |
| PM2.5   | `Find the smoke or dust` | `Find and stop the source` | `Stop the source, air out` |
| Gas     | `Open a window`          | `Find the smell, air out`  | `Air the whole room now`   |
| Light   | `Use a warmer lamp`      | `Switch to a warm lamp`    | `Dim or warm the lights`   |

The PM2.5 advice names the source first because opening a window is wrong when the smoke is outdoors. The gas advice has no source either, and is Miasma's own. NICE's guideline NG149 on indoor air at home backs extractor fans and ventilation for indoor sources [18].

## Caveats

- The SCD-41 is good to about ±75 ppm at 1000 ppm, mostly as a fixed offset [9]. Its automatic self-calibration assumes that the room sees 400 ppm once a week. A room that is never aired therefore reads low, and the verdict is too kind.
- The PMSA003I read about 40% high outdoors in Barkjohn and others' 2021 comparison [12], and its units differ from one another by ±10 ug/m3 [17]. The US EPA's correction is proven only outdoors on 24-hour means, so Miasma applies none.
- The AS7343 sits on a desk, not at the eye, and its irradiance estimates are good to about a third.
- The PM2.5 figures above come from one room on one day. No log yet holds the gas, CO2, temperature or humidity values over time.

## Sources

1. HSE, "Using CO2 monitors". <https://www.hse.gov.uk/ventilation/using-co2-monitors.htm>
2. Approved Document F, volume 2, appendix C, 2021. <https://assets.publishing.service.gov.uk/government/uploads/system/uploads/attachment_data/file/1082450/ADF2_revised.pdf>
3. SAGE EMG and SPI-B, "Application of CO2 monitoring", 2021. <https://assets.publishing.service.gov.uk/media/60c2348be90e0743a7a70a2c/S1256_EMG_SPI-B_Application_of_CO2_monitoring_as_an_approach_to_managing_ventilation_to_mitigate_SARS-CoV-2_transmission.pdf>
4. SAMHE, "Interpreting the SAMHE Monitor Readings". <https://samhe.org.uk/resources/monitor-leds>
5. Umweltbundesamt, "Gesundheitliche Bewertung von Kohlendioxid in der Innenraumluft", 2008. <https://www.umweltbundesamt.de/system/files/medien/pdfs/kohlendioxid_2008.pdf>
6. Air Quality Expert Group for Defra, "Indoor Air Quality", 2022. <https://naei.energysecurity.gov.uk/sites/default/files/cat09/2211011000_15062022_Indoor_Air_Quality_Report_Final.pdf>
7. Building Bulletin 101, section 2.4, 2018. <https://www.gov.uk/government/publications/building-bulletin-101-ventilation-for-school-buildings>
8. Department for Education, CO2 monitors how-to guide, 2023. <https://dfecomms.blob.core.windows.net/guidance/CO2HowToGuide2023.pdf>
9. Sensirion, SCD4x datasheet, version 1.7, 2025. <https://sensirion.com/media/documents/48C4B7FB/67FE0194/CD_DS_SCD4x_Datasheet_D1.pdf>
10. WHO, global air quality guidelines, 2021. <https://iris.who.int/server/api/core/bitstreams/b729bbc4-7032-4799-898e-d112faa16f22/content>
11. Defra, "Update on Implementation of the Daily Air Quality Index", table 2, 2013. <https://uk-air.defra.gov.uk/assets/documents/reports/cat14/1304251155_Update_on_Implementation_of_the_DAQI_April_2013_Final.pdf>
12. Barkjohn, Gantt and Clements, Atmospheric Measurement Techniques 14, 4617, 2021. <https://amt.copernicus.org/articles/14/4617/2021/amt-14-4617-2021.html>
13. Bosch Sensortec, BME690 datasheet. <https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme690-ds001.pdf>
14. Brown and others, PLOS Biology 20(3) e3001571, 2022. <https://journals.plos.org/plosbiology/article?id=10.1371/journal.pbio.3001571>
15. UK Biobank actigraphy and sleep timing, SLEEP 47(3), 2024. <https://doi.org/10.1093/sleep/zsad312>
16. CIE, position statement PS 001:2024. <https://files.cie.co.at/Pubs/PS/CIE%20PS%20001_2024%20CIE%20Position%20Statement%20-%20Recommending%20Proper%20Light%20at%20the%20Proper%20Time-3rd%20ed.pdf>
17. Plantower, PMSA003I data manual, version 2.6, 2018. <https://cdn-shop.adafruit.com/product-files/4505/4505_PMSA003I_series_data_manual_English_V2.6.pdf>
18. NICE, NG149, "Indoor air quality at home", 2020. <https://www.nice.org.uk/guidance/ng149/chapter/recommendations>
