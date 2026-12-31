# How well Miasma's fitted matrix does

`frontend/tools/fit_xyz_matrix.py` wrote this file. Run it again instead of editing here.

`src/miasma/data/as7343_xyz_fitted.json` turns the AS7343's basic counts into CIE 1931 XYZ, from which Miasma works out the colour temperature. Every number below comes from a model of the sensor, not from a sensor. They say how good the arithmetic is, and nobody has checked either matrix against a light of known colour.

## The model

Each band's count is the light's spectrum times the band's curve from Figure 11 of the datasheet, times the band's sensitivity. The curves are plotted on scales of their own, so the sensitivity comes from Figure 8, which gives each band's typical count under two LEDs. Three things weaken it:

- The datasheet does not give the LEDs' width, and the model takes 20 nm. The narrow bands depend on it most.
- A real part's bands differ from the typical ones by up to about 25%. "How much the part matters" shows what that does.
- Nothing stands for the cover over the sensor, or for light that arrives at an angle.

## How strong the penalty is

σ sets the penalty on large weights. A small one fits the training lights closely and amplifies the difference between parts, and a large one does the opposite. "Family left out" is the error in u'v' on a kind of light that the fit never saw, and "Parts 8% apart" is how far the answer moves when each band is off by a random 8%, which reads the datasheet's 25% as three standard deviations. "Lamps" are the CIE's fluorescent and LED lamps, in the final fit.

| σ        | Family left out | Parts 8% apart | Both   | Lamps, median | Lamps, worst |
| -------- | --------------- | -------------- | ------ | ------------- | ------------ |
| 0.0      | 0.0020          | 0.0244         | 0.0245 | 0.0004        | 0.0016       |
| 0.005    | 0.0059          | 0.0179         | 0.0188 | 0.0010        | 0.0029       |
| 0.01     | 0.0082          | 0.0127         | 0.0151 | 0.0015        | 0.0054       |
| 0.015    | 0.0088          | 0.0109         | 0.0140 | 0.0023        | 0.0065       |
| **0.02** | 0.0090          | 0.0100         | 0.0135 | 0.0028        | 0.0072       |
| 0.03     | 0.0093          | 0.0090         | 0.0129 | 0.0032        | 0.0079       |
| 0.04     | 0.0099          | 0.0082         | 0.0128 | 0.0035        | 0.0100       |
| 0.06     | 0.0112          | 0.0071         | 0.0133 | 0.0044        | 0.0130       |
| 0.1      | 0.0140          | 0.0057         | 0.0151 | 0.0059        | 0.0167       |

"Both" is flat from 0.02 to 0.06. 0.02 is the largest of these that also keeps the median lamp within 0.003, the target the plan set.

## Each kind of light

| Family    | Lights | Median Δu'v' | Worst Δu'v'      | Worst ΔCCT | Worst ΔDuv |
| --------- | ------ | ------------ | ---------------- | ---------- | ---------- |
| Planckian | 84     | 0.0006       | 0.0056 (1700 K)  | 1.4%       | 0.0033     |
| Daylight  | 43     | 0.0007       | 0.0014 (25000 K) | 2.9%       | 0.0011     |
| FL        | 12     | 0.0034       | 0.0070 (FL12)    | 5.5%       | 0.0044     |
| FL3       | 15     | 0.0015       | 0.0072 (FL3.7)   | 5.7%       | 0.0036     |
| HP        | 5      | 0.0059       | 0.0078 (HP2)     | 5.5%       | 0.0030     |
| LED       | 9      | 0.0034       | 0.0049 (LED-B5)  | 3.3%       | 0.0028     |

HP lamps are high-pressure discharge lamps, for streets and halls. The fit is not held to them.

## How much the part matters

Each band is off by a random fraction with the given standard deviation, 2000 times. The errors are from what a typical part would show.

| Spread | Light  | ΔCCT, median | ΔCCT, 95% | Δu'v', median | Δu'v', 95% |
| ------ | ------ | ------------ | --------- | ------------- | ---------- |
| 5%     | 2700 K | 80 K         | 234 K     | 0.0047        | 0.0118     |
| 5%     | 4000 K | 121 K        | 366 K     | 0.0046        | 0.0100     |
| 5%     | 6500 K | 272 K        | 795 K     | 0.0049        | 0.0102     |
| 10%    | 2700 K | 158 K        | 475 K     | 0.0095        | 0.0240     |
| 10%    | 4000 K | 249 K        | 773 K     | 0.0094        | 0.0207     |
| 10%    | 6500 K | 562 K        | 1696 K    | 0.0102        | 0.0212     |
| 20%    | 2700 K | 324 K        | 964 K     | 0.0193        | 0.0474     |
| 20%    | 4000 K | 493 K        | 1562 K    | 0.0187        | 0.0409     |
| 20%    | 6500 K | 1071 K       | 4192 K    | 0.0198        | 0.0415     |

A calibration against known light would take most of this away, and nothing else will.

## Beside ESPHome's table

The same modelled readings, through both files and the code that runs on the Presto.

| Light            | True CCT | True Duv | `fitted` CCT | `fitted` Duv | `esphome` CCT | `esphome` Duv |
| ---------------- | -------- | -------- | ------------ | ------------ | ------------- | ------------- |
| Planckian 2000 K | 2000 K   | -0.0000  | 2001 K       | +0.0010      | 1701 K        | -0.0106       |
| Planckian 2700 K | 2700 K   | -0.0000  | 2688 K       | +0.0008      | 2232 K        | -0.0078       |
| Planckian 3000 K | 3000 K   | -0.0000  | 2988 K       | +0.0004      | 2459 K        | -0.0076       |
| Planckian 4000 K | 4000 K   | -0.0000  | 3997 K       | -0.0003      | 3211 K        | -0.0075       |
| Planckian 5000 K | 5000 K   | -0.0000  | 4994 K       | -0.0006      | 3928 K        | -0.0072       |
| Planckian 6500 K | 6500 K   | -0.0000  | 6501 K       | -0.0006      | 4878 K        | -0.0068       |
| A                | 2856 K   | +0.0000  | 2825 K       | +0.0025      | 2338 K        | -0.0068       |
| D65              | 6504 K   | +0.0032  | 6507 K       | +0.0030      | 4985 K        | -0.0044       |
| FL2              | 4224 K   | +0.0018  | 4097 K       | -0.0015      | 3543 K        | -0.0005       |
| FL11             | 3999 K   | +0.0000  | 4087 K       | +0.0021      | 3257 K        | -0.0048       |
| LED-B1           | 2733 K   | -0.0007  | 2773 K       | +0.0003      | 2299 K        | -0.0050       |
| LED-B2           | 2998 K   | -0.0010  | 3025 K       | +0.0000      | 2507 K        | -0.0058       |
| LED-B3           | 4102 K   | -0.0007  | 4105 K       | +0.0015      | 3383 K        | -0.0060       |
| LED-B4           | 5109 K   | +0.0005  | 4981 K       | +0.0023      | 4201 K        | -0.0042       |
| LED-B5           | 6598 K   | +0.0009  | 6382 K       | +0.0036      | 5257 K        | -0.0046       |

Do not read this as a ranking. The fitted matrix was made with the model that it is tested on here, so it has to come out close. ESPHome's table was made for ams OSRAM's golden device, a real sensor, so the gap may be the model's fault. Both put warm light warm and daylight cool, with every white light near a Duv of 0, so neither has its bands or its signs mixed up. They disagree about how warm by roughly a fifth, and only a lamp of known colour temperature can settle it.

## The infrared band

With the NIR band in the fit as well, the error on a family left out goes from 0.0090 to 0.2786. The infrared band sees nothing that XYZ counts, so it stays out of the matrix.
