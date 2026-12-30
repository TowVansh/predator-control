import unittest
from governor import Governor, curve
from predatord import DEFAULTS, GpuLoad, checked


def run(g, n, *a, **k):
    for _ in range(n):
        d = g.update(*a, **k)
    return d


class T(unittest.TestCase):
    def test_idle_is_quiet(self):
        d = run(Governor(), 5, 55, 50, 2, 3)
        self.assertEqual((d["power"], d["boost"], d["fan"]), ("quiet", False, "curve"))

    def test_heavy_and_battery(self):
        self.assertEqual(run(Governor(), 5, 70, 60, 80, 0)["power"], "turbo")
        self.assertEqual(run(Governor(), 5, 70, 60, 80, 0, ac=False)["power"], "performance")
        self.assertEqual(run(Governor(), 5, 70, 60, 80, 0, ac=False, battery=10)["power"], "quiet")

    def test_hot_means_fans_max_at_once_then_release(self):
        g = Governor()
        self.assertEqual(g.update(90, 60, 2, 0)["fan"], "max")
        self.assertEqual(run(g, 5, 60, 60, 2, 0)["fan"], "curve")

    def test_light_boost_dropped_when_hot(self):
        self.assertTrue(run(Governor(), 5, 70, 60, 15, 0)["boost"])
        self.assertFalse(run(Governor(), 9, 90, 60, 15, 0)["boost"])

    def test_past_limit_slows_down_and_recovers(self):
        g = Governor()
        d = run(g, 10, 99, 60, 80, 0)
        self.assertEqual((d["boost"], d["cap"]), (False, 70))
        self.assertEqual(run(g, 40, 70, 60, 80, 0)["cap"], 100)

    def test_gpu_heat_steps_power(self):
        self.assertEqual(run(Governor(), 9, 70, 90, 10, 95)["power"], "balanced")

    def test_desktop_drawing_is_not_a_game(self):
        self.assertEqual(run(Governor(), 9, 70, 60, 3, GpuLoad.scaled(33, 210))["power"], "quiet")
        self.assertEqual(run(Governor(), 9, 70, 60, 3, GpuLoad.scaled(95, 2100))["power"], "turbo")

    def test_curve(self):
        self.assertEqual([curve([[30, 0], [60, 30], [90, 100]], t) for t in (10, 45, 95)], [0, 15, 100])

    def test_bad_settings_ignored(self):
        self.assertEqual(checked([1]), DEFAULTS)
        self.assertEqual(checked({"mode": "../x", "fan": [], "color": "red", "cpu_curve": [[90, 0], [30, 5]]}), DEFAULTS)


unittest.main()
