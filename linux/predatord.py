#!/usr/bin/python3 -I
"""Predator Control background service (root). Reads sensors every 2 s and sets mode, boost, fans, lights.

Reads  /var/lib/predator-control/settings.json  (written by the window; every value is checked)
Writes /run/predator-control/status.json        (shown by the window)
`predatord.py --reset` hands everything back to the firmware; systemd runs it whenever the service stops.
"""
import colorsys, ctypes, fcntl, glob, json, math, os, signal, socket, stat, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from governor import Governor, curve

SETTINGS = "/var/lib/predator-control/settings.json"
STATUS = "/run/predator-control/status.json"
PROFILE = "/sys/firmware/acpi/platform_profile"
PSTATE = "/sys/devices/system/cpu/intel_pstate/"
# "low-power" counts as Quiet, so Ubuntu's own power menu and this service don't fight over it.
PROFILES = {"quiet": ("quiet", "low-power"), "balanced": ("balanced",),
            "performance": ("balanced-performance",), "turbo": ("performance",)}
FANS = {"max": "0", "curve": "1", "auto": "2"}
EFFECTS = ("off", "static", "breathing", "wave", "rainbow")
DEFAULTS = {
    "mode": "smart", "fan": "curve", "effect": "static", "color": [63, 46, 82], "brightness": 100,
    "games": ["osu!.exe", "osu!"],
    "cpu_curve": [[30, 0], [65, 15], [72, 30], [78, 45], [83, 65], [87, 85], [90, 100]],
    "gpu_curve": [[30, 0], [55, 15], [65, 35], [72, 50], [78, 70], [82, 90], [85, 100]],
}


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def number(path, default=0):
    try:
        return int(read(path))
    except ValueError:
        return default


def write(path, value):
    try:
        with open(path, "w") as f:
            f.write(str(value))
        return True
    except OSError as e:
        print(f"could not write {path}: {e}", flush=True)
        return False


def ensure(path, value):
    if read(path) != str(value):
        write(path, value)


def hwmon():
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        if read(d + "/name") == "acer":
            return d + "/"
    return ""


def checked(raw):
    """Settings come from a file the normal user can write, so accept only known values."""
    s = dict(DEFAULTS)
    if not isinstance(raw, dict):
        return s
    for key, ok in (("mode", ("smart", *PROFILES)), ("fan", tuple(FANS)), ("effect", EFFECTS)):
        if raw.get(key) in ok:
            s[key] = raw[key]

    def nums(v, n):
        return isinstance(v, list) and len(v) == n and all(type(x) is int for x in v)
    if nums(raw.get("color"), 3):
        s["color"] = [min(max(x, 0), 255) for x in raw["color"]]
    if type(raw.get("brightness")) is int:
        s["brightness"] = min(max(raw["brightness"], 0), 100)
    if isinstance(raw.get("games"), list):
        s["games"] = [g for g in raw["games"] if isinstance(g, str)][:100]
    for key in ("cpu_curve", "gpu_curve"):
        c = raw.get(key)
        if isinstance(c, list) and 2 <= len(c) <= 20 and all(nums(p, 2) for p in c):
            pts = [[min(max(a, 0), 110), min(max(b, 0), 100)] for a, b in c]
            if pts == sorted(pts):
                s[key] = pts
    return s


def load_settings():
    try:
        fd = os.open(SETTINGS, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with open(fd) as f:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return checked(None)
            return checked(json.loads(f.read(65536)))
    except (OSError, ValueError, RecursionError):
        return checked(None)


class GpuLoad:
    """NVIDIA load through the driver's own library; much lighter than starting nvidia-smi."""
    class Util(ctypes.Structure):
        _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

    def __init__(self):
        self.lib, self.dev, self.retry = None, ctypes.c_void_p(), 0

    def get(self):
        if self.lib is None:
            if time.monotonic() < self.retry:
                return 0
            self.retry = time.monotonic() + 60
            try:
                lib = ctypes.CDLL("libnvidia-ml.so.1")
                if lib.nvmlInit_v2() or lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.dev)):
                    return 0
                self.lib = lib
            except OSError:
                return 0
        u = self.Util()
        if self.lib.nvmlDeviceGetUtilizationRates(self.dev, ctypes.byref(u)):
            self.lib.nvmlShutdown()
            self.lib = None
            return 0
        return self.scaled(u.gpu, self._clock())

    def _clock(self):
        mhz = ctypes.c_uint()
        return 1000 if self.lib.nvmlDeviceGetClockInfo(self.dev, 0, ctypes.byref(mhz)) else mhz.value

    @staticmethod
    def scaled(percent, mhz):
        """The driver's figure is relative to the current clock: drawing the desktop at 210 MHz and 6 W
        reads as 33 %, which looked like heavy work. Only clocks of 1 GHz and up count in full."""
        return round(percent * min(1, mhz / 1000))


class Keyboard:
    """Per-key USB keyboard; protocol from Predator/Hardware/AcerUsbKeyboard.cs."""
    SLOTS = 128

    def __init__(self):
        self.fd, self.want, self.wake = None, None, threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def set(self, effect, color, brightness, force=False):
        want = (effect, tuple(color), brightness)
        if force or want != self.want:
            self.want = want
            self.wake.set()

    def _open(self):
        for h in glob.glob("/sys/class/hidraw/hidraw*"):
            p = os.path.realpath(h + "/device")
            if "04F2:0117" in p and os.path.basename(os.path.dirname(p)).endswith(":1.3"):
                self.fd = os.open("/dev/" + os.path.basename(h), os.O_RDWR)
                return
        raise OSError("keyboard lights not found")

    def _feature(self, *body):
        buf = bytearray([0, *body, 0xFF - (sum(body) & 0xFF)])
        fcntl.ioctl(self.fd, 0xC0004806 | len(buf) << 16, buf)

    def _frame(self, effect, color, brightness, t):
        data = bytearray(self.SLOTS * 4)
        if effect != "off":
            k = .5 - .5 * math.cos(t * math.pi) if effect == "breathing" else 1
            for i in range(self.SLOTS):
                rgb = [int(c * k) for c in color]
                if effect in ("wave", "rainbow"):
                    hue = (i // 6) / 21 - t * .35 if effect == "wave" else t * .1
                    rgb = [int(c * 255) for c in colorsys.hsv_to_rgb(hue % 1, 1, 1)]
                data[i * 4 + 1:i * 4 + 4] = bytes(rgb)
        if self.fd is None:
            self._open()
        self._feature(0x12, 0, 0, 8, 0, 0, 0)
        for p in range(0, 512, 64):
            os.write(self.fd, b"\0" + data[p:p + 64])
        self._feature(8, 2, 0x33, 5, 0 if effect == "off" else round(brightness / 2), 8, 1)

    def _loop(self):
        start, failed = time.monotonic(), False
        while True:
            animated = self.want and self.want[0] in ("breathing", "wave", "rainbow")
            self.wake.wait(5 if failed else .05 if animated else None)
            self.wake.clear()
            try:
                self._frame(*self.want, time.monotonic() - start)
                failed = False
            except OSError as e:
                if not failed:
                    print("keyboard lights:", e, flush=True)
                failed = True
                if self.fd is not None:
                    os.close(self.fd)
                    self.fd = None


def cpu_times():
    v = [int(x) for x in read("/proc/stat").split("\n", 1)[0].split()[1:9]]
    return sum(v), v[3] + v[4]


def game_running(names):
    names = {n[:15].lower() for n in names}          # Linux keeps 15 characters of a program's name
    return any(read(p).lower() in names for p in glob.glob("/proc/[0-9]*/comm"))


def set_fans(hw, mode, speeds=None):
    if not hw or not os.path.exists(hw + "pwm1_enable"):
        return False
    for i in (1, 2):
        ensure(f"{hw}pwm{i}_enable", FANS[mode])
        if speeds:
            write(f"{hw}pwm{i}", math.ceil(speeds[i - 1] * 255 / 100))
    return True


def reset():
    set_fans(hwmon(), "auto")
    write(PSTATE + "max_perf_pct", 100)
    write(PSTATE + "no_turbo", 0)


def notify(msg):
    addr = os.environ.get("NOTIFY_SOCKET")
    if addr:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(msg, "\0" + addr[1:] if addr[0] == "@" else addr)


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    gov, gpu, kb = Governor(), GpuLoad(), Keyboard()
    last, asleep = cpu_times(), time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    smooth = sent = None
    tick, game, why_logged, stamp = 0, False, None, None
    while True:
        hw = hwmon()
        s = load_settings()
        cpu_t, gpu_t = (number(f"{hw}temp{i}_input") // 1000 for i in (1, 2))
        now = cpu_times()
        total, idle = now[0] - last[0], now[1] - last[1]
        if total > 20:
            cpu_l, last = 100 * (1 - idle / total), now
        elif tick == 0:
            cpu_l = 0
        gpu_l = gpu.get()
        ac = read("/sys/class/power_supply/ACAD/online", "1") != "0"
        battery = number("/sys/class/power_supply/BAT1/capacity", 100)
        if tick % 5 == 0:
            game = game_running(s["games"])
        off = time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
        resumed, asleep = off - asleep > 1, off
        if resumed:
            sent = None

        if s["mode"] == "smart":
            d = gov.update(cpu_t, gpu_t, cpu_l, gpu_l, ac, game, battery)
        else:
            d = dict(power=s["mode"], boost=s["mode"] in ("performance", "turbo"), cap=100,
                     fan=s["fan"], why="Set by you")
        if cpu_t <= 0:                                # no sensor: let the firmware run the fans
            d["fan"] = "auto"

        if read(PROFILE) not in PROFILES[d["power"]]:
            write(PROFILE, PROFILES[d["power"]][0])
        ensure(PSTATE + "no_turbo", 0 if d["boost"] else 1)
        ensure(PSTATE + "max_perf_pct", d["cap"])
        speeds = None
        if d["fan"] == "curve":
            smooth = [a + .35 * (b - a) for a, b in zip(smooth or (cpu_t, gpu_t), (cpu_t, gpu_t))]
            want = [curve(s["cpu_curve"], smooth[0]), curve(s["gpu_curve"], smooth[1])]
            if sent is None or any(abs(a - b) >= 4 for a, b in zip(want, sent)) or \
                    (100 in want and want != sent):
                speeds = sent = want
        else:
            smooth = sent = None
        fan_ok = set_fans(hw, d["fan"], speeds)
        kb.set(s["effect"], s["color"], s["brightness"] if ac else round(s["brightness"] * .4), resumed)

        if (d["why"], d["power"]) != why_logged:
            why_logged = (d["why"], d["power"])
            print(f"{d['power']}: {d['why']} | CPU {cpu_t}C {cpu_l:.0f}% GPU {gpu_t}C {gpu_l}%", flush=True)
        with open(STATUS + ".tmp", "w") as f:
            json.dump(dict(d, cpu_t=cpu_t, gpu_t=gpu_t, cpu_l=round(cpu_l), gpu_l=gpu_l, ac=ac,
                           battery=battery, fan1=number(hw + "fan1_input"), fan2=number(hw + "fan2_input"),
                           fan_ok=fan_ok, mode=s["mode"], time=time.time()), f)
        os.replace(STATUS + ".tmp", STATUS)
        notify(b"WATCHDOG=1")
        tick += 1

        def mtime():
            try:
                return os.stat(SETTINGS).st_mtime_ns
            except OSError:
                return 0
        stamp = mtime() if stamp is None else stamp
        for _ in range(4):                            # react to a click within half a second
            time.sleep(.5)
            if mtime() != stamp:
                stamp = mtime()
                break


if __name__ == "__main__":
    reset() if "--reset" in sys.argv else main()
