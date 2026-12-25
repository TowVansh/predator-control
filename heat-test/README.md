# Heat test (before and after a repaste)

`py heat_test.py before` saves the starting point. `py heat_test.py after` runs the same load again and says FIXED or NOT FIXED.
It takes about 4 minutes: 30 s with all processor threads busy, then 180 s with the graphics chip busy (a fixed Blender scene).

- **What is judged:** the graphics chip's watts, and how often it is slowed by heat, in the last minute. Temperature alone says little, because a chip slowed by heat stays near 88 °C however bad the paste is.
- **Pass mark:** at least 75 W, and slowed by heat in under 20% of samples. 75 W is twice the watts measured before the repair. A review of the same chassis with an RTX 4060 held about 100 W in games.
- **Processor:** only "work done" is compared. The firmware holds a busy processor at 91 °C, so its temperature will not drop.
- **Parts check:** compares the serial numbers of the motherboard, memory, SSD, graphics chip and battery with the "before" run.
- Use the same fan mode for both runs. The mode is saved with each result.
- `paper/build.py` makes the one-page repair agreement.

Measured before the repair on 25 Dec 2026, during a film render (Performance mode, custom fans, 184 busy samples):
88 °C, 38 W, 1605 MHz, slowed by heat 98% of the time.
