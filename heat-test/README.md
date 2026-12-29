# Heat test (before and after a repaste)

`py heat_test.py before` saves the starting point. `py heat_test.py after` runs the same load again and says FIXED or NOT FIXED.
It takes about 4 minutes: 30 s with all processor threads busy, then 180 s with the graphics chip busy (a fixed Blender scene).

- **Pass mark:** in the last minute the graphics chip is slowed by heat in under 20% of samples (98% before the repair). Temperature alone says little, because a chip slowed by heat stays near 88 °C however bad the paste is.
- **Watts, MHz and work done** are printed as supporting numbers. There is no watt limit, because how many watts a healthy chip draws in this scene has not been measured.
- **Processor:** only "work done" is compared. The firmware holds a busy processor at 91 °C, so its temperature will not drop.
- **Parts check:** compares the serial numbers of the motherboard, memory, SSD, graphics chip and battery with the "before" run.
- **Fan mode:** both runs must use the same mode, otherwise the test says NOT A FAIR TEST. A quiet mode could hide the fault by limiting the power.
- The BEFORE result is never overwritten. To redo it, move `results/before.json` away first.
- `paper/build.py` makes the one-page repair agreement.

Measured before the repair on 25 Dec 2026, during a film render (Performance mode, custom fans, 367 busy samples):
88 °C, 38 W, 1605 MHz, slowed by heat 98% of the time.

Measured after the repair on 29 Dec 2026, same test and fan mode as `before.json`:
64 °C, 67 W, 2310 MHz, slowed by heat 0% of the time (before: 89 °C, 37 W, 1470 MHz, 100%). Processor speed 173% of base (before: 108%).
