"""Smart mode: picks power mode, CPU boost and fans from load and temperature.

Pure logic, no hardware. Ported from Predator/Smart/SmartGovernor.cs; one call = one 2 s tick.
Difference from Windows: below the fans-max point Smart follows the fan curves instead of the
firmware's Auto, which was seen leaving the fans at ~1900 rpm with the CPU at 90 C.
"""
IDLE, LIGHT, HEAVY, GAMING = range(4)
NAMES = ("Idle", "Light use", "Heavy load", "Gaming")

CPU_FAN_MAX, GPU_FAN_MAX = 85, 80
GPU_LIMIT = 87
LIGHT_BOOST_MAX = 85
COOLING = ((True, 100), (False, 100), (False, 85), (False, 70))  # (boost allowed, clock cap %)
GPU_STEPS = ("turbo", "performance", "balanced")


def curve(points, temp):
    if temp <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if temp <= x1:
            return y1 if x1 == x0 else round(y0 + (temp - x0) * (y1 - y0) / (x1 - x0))
    return points[-1][1]


class Governor:
    def __init__(self, limit=93):
        self.limit = limit
        self.s = None                      # smoothed cpu load, gpu load, cpu temp, gpu temp
        self.work = self.cand = IDLE
        self.cand_ticks = 0
        self.thermal = self.hot = self.cool = self.emergency = 0
        self.fan_max, self.fan_cool = False, 0
        self.gpu_step = self.gpu_hot = self.gpu_cool = 0
        self.light_wait, self.light_backoff, self.light_good = 0, 300, 0

    def update(self, cpu_t, gpu_t, cpu_l, gpu_l, ac=True, game=False, battery=100):
        new = (cpu_l, gpu_l, cpu_t, gpu_t)
        self.s = new if self.s is None else tuple(
            o + a * (n - o) for o, n, a in zip(self.s, new, (.35, .35, .4, .4)))
        self._workload(game)
        self._cpu_heat(cpu_t, gpu_t)
        self._gpu_heat()
        if self.light_wait:
            self.light_wait -= 1

        saver = not ac and battery < 20
        busy = self.work >= HEAVY
        if saver or self.work == IDLE:
            power, boost = "quiet", False
        elif busy:
            power, boost = ("turbo" if ac else "performance"), True
        else:
            power, boost = "balanced", ac and self._light_boost()
        if power in GPU_STEPS and self.gpu_step:
            power = GPU_STEPS[min(GPU_STEPS.index(power) + self.gpu_step, 2)]
        keep, cap = COOLING[self.thermal]
        why = NAMES[self.work]
        if saver:
            why += ", saving battery"
        if self.thermal or self.gpu_step:
            why += ", slowing down to cool"
        if self.fan_max:
            why += ", fans at full"
        return dict(power=power, boost=boost and keep, cap=cap,
                    fan="max" if self.fan_max else "curve", why=why)

    def _workload(self, game):
        cpu, gpu = self.s[0], self.s[1]
        raw = (GAMING if game or gpu > 60 else HEAVY if cpu > 25 or gpu > 35
               else LIGHT if cpu > 8 or gpu > 12 else IDLE)
        if raw == self.work:
            self.cand_ticks = 0
            return
        if raw != self.cand:
            self.cand, self.cand_ticks = raw, 0
        self.cand_ticks += 1
        if self.cand_ticks >= (2 if raw > self.work else 8):   # rise fast, fall slowly
            self.work, self.cand_ticks = raw, 0

    def _light_boost(self):
        """Keep boost for light work only while it stays cool; retry after 10 min, doubling to 2 h."""
        if self.light_wait:
            return False
        if self.s[2] >= LIGHT_BOOST_MAX:
            self.light_wait = self.light_backoff
            self.light_backoff = min(self.light_backoff * 2, 3600)
            self.light_good = 0
            return False
        self.light_good += 1
        if self.light_good >= 150:
            self.light_backoff = 300
        return True

    def _cpu_heat(self, cpu, gpu):
        if cpu >= CPU_FAN_MAX or gpu >= GPU_FAN_MAX:
            self.fan_max, self.fan_cool = True, 0
        elif self.fan_max and cpu < CPU_FAN_MAX - 5 and gpu < GPU_FAN_MAX - 5:
            self.fan_cool += 1
            if self.fan_cool >= 5:
                self.fan_max = False
        self.emergency = self.emergency + 1 if cpu >= self.limit + 5 else 0
        if self.emergency >= 2:
            self.thermal = min(self.thermal + 1, 3)
            self.hot = self.cool = 0
        elif self.s[2] >= self.limit:
            self.cool = 0
            self.hot += 1
            if self.hot >= 4 and self.fan_max:
                self.thermal, self.hot = min(self.thermal + 1, 3), 0
        else:
            self.hot = 0
            if self.thermal and self.s[2] < self.limit - 5:
                self.cool += 1
                if self.cool >= 6:
                    self.thermal, self.cool = self.thermal - 1, 0

    def _gpu_heat(self):
        if self.s[3] >= GPU_LIMIT:
            self.gpu_cool = 0
            self.gpu_hot += 1
            if self.gpu_hot >= 4 and self.gpu_step < 2:
                self.gpu_step, self.gpu_hot = self.gpu_step + 1, 0
        else:
            self.gpu_hot = 0
            if self.gpu_step and self.s[3] < GPU_LIMIT - 7:
                self.gpu_cool += 1
                if self.gpu_cool >= 10:
                    self.gpu_step, self.gpu_cool = self.gpu_step - 1, 0
