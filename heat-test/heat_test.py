"""Heat test: 30 s on the CPU, then 180 s on the graphics chip, always the same scene.
  py heat_test.py before              saves the result to compare against
  py heat_test.py after               runs again, compares, says FIXED or NOT FIXED
  py heat_test.py before --wait-idle  first waits until nothing else uses the graphics chip
Judges watts and speed, not temperature alone: a chip that is slowed by heat stays near 88 C however bad the paste is."""
import argparse, ctypes as ct, datetime, json, os, pathlib, re, socket, statistics as st, subprocess, sys, threading, time

if sys.stdout:  # there is none when the scheduled backup starts this without a window
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
HERE = pathlib.Path(__file__).resolve().parent
RES = HERE / "results"
RES.mkdir(exist_ok=True)
BLENDER = r"E:\tools\blender\blender-4.5.17-windows-x64\blender.exe"
HIDE, LOW = subprocess.CREATE_NO_WINDOW, subprocess.BELOW_NORMAL_PRIORITY_CLASS
PASS_SLOW = 20  # last minute: slowed by heat in under 20% of samples
BEFORE = RES / "before.json"


def out(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, creationflags=HIDE, encoding="utf-8", errors="replace")
    return r.stdout.strip()


class Pwr(ct.Structure):
    _fields_ = [("ac", ct.c_ubyte), ("f", ct.c_ubyte), ("pct", ct.c_ubyte), ("s", ct.c_ubyte), ("a", ct.c_ulong), ("b", ct.c_ulong)]


class Util(ct.Structure):
    _fields_ = [("gpu", ct.c_uint), ("mem", ct.c_uint)]


class Qos(ct.Structure):
    _fields_ = [("version", ct.c_ulong), ("control", ct.c_ulong), ("state", ct.c_ulong)]


class Val(ct.Structure):
    _fields_ = [("status", ct.c_ulong), ("value", ct.c_double)]


class Meter(threading.Thread):
    """Once a second: [load %, temp C, watts, MHz, slowed by heat, CPU load %, CPU speed %, board temp C]"""

    def __init__(self):
        super().__init__(daemon=True)
        self.rows, self.done = [], threading.Event()
        self.nv, self.pdh, self.dev, self.q = ct.CDLL("nvml.dll"), ct.WinDLL("pdh"), ct.c_void_p(), ct.c_void_p()
        assert self.nv.nvmlInit_v2() == 0 and self.nv.nvmlDeviceGetHandleByIndex_v2(0, ct.byref(self.dev)) == 0
        assert self.pdh.PdhOpenQueryW(None, 0, ct.byref(self.q)) == 0
        self.ctr = [ct.c_void_p() for _ in range(3)]
        for c, path in zip(self.ctr, (r"\Processor Information(_Total)\% Processor Time", r"\Processor Information(_Total)\% Processor Performance",
                                      r"\Thermal Zone Information(\_TZ.TZ01)\Temperature")):
            self.pdh.PdhAddEnglishCounterW(self.q, path, 0, ct.byref(c))
        self.pdh.PdhCollectQueryData(self.q)

    def ask(self, name, *a, kind=ct.c_uint):
        v = kind()
        return v if getattr(self.nv, name)(self.dev, *a, ct.byref(v)) == 0 else kind()

    def run(self):
        while not self.done.wait(1):
            why = self.ask("nvmlDeviceGetCurrentClocksThrottleReasons", kind=ct.c_ulonglong).value
            row = [self.ask("nvmlDeviceGetUtilizationRates", kind=Util).gpu, self.ask("nvmlDeviceGetTemperature", 0).value,
                   round(self.ask("nvmlDeviceGetPowerUsage").value / 1000, 1), self.ask("nvmlDeviceGetClockInfo", 0).value, int(why & 0x60 > 0)]
            self.pdh.PdhCollectQueryData(self.q)
            for c in self.ctr:
                v = Val()
                row.append(round(v.value, 1) if self.pdh.PdhGetFormattedCounterValue(c, 0x8200, None, ct.byref(v)) == 0 else None)
            row[7] = row[7] and round(row[7] - 273.15, 1)
            self.rows.append(row)

    def stop(self):
        self.done.set()
        self.join()
        return self.rows


def on_charger():
    p = Pwr()
    ct.windll.kernel32.GetSystemPowerStatus(ct.byref(p))
    return p.ac == 1


def gpu_load():
    return int(out(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"]) or 0)


def running(name):
    return name.lower() in out(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"]).lower()


def fan_mode():
    f = pathlib.Path(os.environ["LOCALAPPDATA"], "PredatorControl", "settings.json")
    try:
        s = json.loads(f.read_text(encoding="utf-8-sig"))
        m = "Smart" if s["Smart"] else f"{s['Power']}, fans {s['Fan']}"
    except (OSError, KeyError, ValueError):
        m = "unknown"
    return m if running("PredatorControlApp.exe") else m + " (control app not running)"


def parts():
    ps = ("$o=[ordered]@{};$o.motherboard=(Get-CimInstance Win32_BaseBoard).SerialNumber;"
          "$o.memory=((Get-CimInstance Win32_PhysicalMemory|Sort-Object SerialNumber|%{$_.PartNumber.Trim()+' '+$_.SerialNumber}) -join ' + ');"
          "$o.ssd=((Get-PhysicalDisk|?{$_.BusType -ne 'USB'}|Sort-Object SerialNumber|%{$_.FriendlyName+' '+$_.SerialNumber.Trim()}) -join ' + ');"
          "$o|ConvertTo-Json -Compress")
    d = json.loads(out(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps]) or "{}")
    d["graphics"] = (re.search(r"GPU-[0-9a-f-]+", out(["nvidia-smi", "-L"])) or [""])[0]
    x = HERE / "results" / "_battery.xml"
    out(["powercfg", "/batteryreport", "/xml", "/output", str(x)])
    if x.exists():
        t = x.read_text(encoding="utf-8", errors="replace")
        g = lambda k: (re.search(rf"<{k}>\s*(.*?)\s*</{k}>", t) or ["", ""])[1]
        d["battery"] = f"{g('Id')} {g('SerialNumber')}"
        d["battery_full_mwh"], d["battery_design_mwh"] = g("FullChargeCapacity"), g("DesignCapacity")
        x.unlink()
    return d


def phase(dev, secs, size):
    m = Meter()
    m.start()
    p = subprocess.Popen([BLENDER, "--background", "--factory-startup", "--python-exit-code", "3", "--python", str(HERE / "heat_scene.py"),
                          "--", dev, str(secs), *map(str, size)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", creationflags=HIDE | LOW)
    # Windows parks hidden low-priority programs on the slow cores; switch that off so all cores are loaded
    q = Qos(1, 1, 0)
    ct.windll.kernel32.SetProcessInformation(ct.c_void_p(int(p._handle)), 4, ct.byref(q), ct.sizeof(q))
    try:
        text = p.communicate(timeout=secs + 180)[0]
    finally:
        p.kill()
        rows = m.stop()
    if "SCENE_DONE" not in text:
        sys.exit("The test scene did not run:\n" + text[-1500:])
    res = {"score": round(max(map(int, re.findall(r"Sample (\d+)/", text)), default=0) / secs, 2)}
    load = [l[0] if dev == "GPU" else l[5] or 0 for l in rows]
    busy = [l for l, x in zip(rows, load) if x >= max(50, .8 * max(load))]
    if not busy:
        sys.exit("The chip was never busy, so there is nothing to judge.")
    last = busy[-60:] if dev == "GPU" else busy[-15:]
    med = lambda i, part: round(st.median(l[i] or 0 for l in part), 1)
    if dev == "GPU":
        res.update(temp=med(1, last), watts=med(2, last), mhz=med(3, last), slowed_pct=round(100 * sum(l[4] for l in last) / len(last)),
                   first10s_watts=med(2, busy[:10]), peak_watts=max(l[2] for l in busy))
    else:
        res.update(speed_pct=med(6, last), temp=med(7, last))
    res.update(samples=len(last), trace=rows)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("label")
    ap.add_argument("--cpu", type=int, default=30)
    ap.add_argument("--gpu", type=int, default=180)
    ap.add_argument("--size", type=int, nargs=2, default=[1920, 1080])
    ap.add_argument("--wait-idle", action="store_true")
    a = ap.parse_args()
    if a.label == "before" and BEFORE.exists():
        print("The BEFORE test is already done. Here it is again; nothing was run or changed.")
        return show(None, json.loads(BEFORE.read_text(encoding="utf-8")))
    if a.wait_idle:
        w = Meter()
        w.start()
        while True:
            time.sleep(15)
            quiet = w.rows[-60:]
            if len(quiet) == 60 and all(x[0] < 20 and (x[5] or 0) < 35 for x in quiet) and not running("blender.exe") and on_charger():
                break
        w.stop()
        if a.label == "before" and BEFORE.exists():
            return print("The BEFORE test was done by hand meanwhile, so nothing was run.")
    if not on_charger():
        sys.exit("Plug in the charger, then run this again.")
    if not a.wait_idle and st.median(gpu_load() for _ in range(5)) > 25:
        sys.exit("Something else is using the graphics chip. Close games and videos, then run this again.")
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", 47113))
    except OSError:
        sys.exit("A heat test is already running.")
    print(f"Heat test running, about {round((a.cpu + a.gpu) / 60 + .7)} minutes. The laptop gets loud and slow. Don't touch it.")
    r = {"time": datetime.datetime.now().isoformat(timespec="seconds"), "label": a.label, "mode": fan_mode(), "seconds": [a.cpu, a.gpu]}
    print("1 of 2: processor ...")
    r["cpu"] = phase("CPU", a.cpu, a.size)
    print("2 of 2: graphics chip ...")
    r["gpu"] = phase("GPU", a.gpu, a.size)
    r["parts"] = parts()
    (RES / f"{r['time'].replace(':', '-')}_{a.label}.json").write_text(json.dumps(r), encoding="utf-8")
    if a.label == "before":
        BEFORE.write_text(json.dumps(r), encoding="utf-8")
    show(json.loads(BEFORE.read_text(encoding="utf-8")) if BEFORE.exists() and a.label != "before" else None, r)


def show(b, r):
    g, c = r["gpu"], r["cpu"]
    line = lambda n, x: print(f"  {n:<8}{x['gpu']['watts']:>6.0f} W   {x['gpu']['mhz']:>6.0f} MHz   {x['gpu']['temp']:>4.0f} C   "
                              f"slowed by heat {x['gpu']['slowed_pct']:>3}% of the time")
    print("\nGRAPHICS CHIP (last minute)")
    bad = []
    if b:
        line("before", b)
    line("now", r)
    if b:
        print(f"  work done: {100 * (g['score'] / b['gpu']['score'] - 1):+.0f}%")
        print(f"\nPROCESSOR\n  work done: {100 * (c['score'] / b['cpu']['score'] - 1):+.0f}%")
        bad = [k for k in ("motherboard", "memory", "ssd", "graphics", "battery") if b["parts"].get(k) != r["parts"].get(k)]
        print("\nPARTS\n  " + ("same motherboard, memory, SSD, graphics chip and battery" if not bad else "CHANGED: " + ", ".join(bad)))
    else:
        print(f"\nPROCESSOR\n  score {c['score']}, speed {c['speed_pct']:.0f}% of base")
    if r["label"] == "before":
        print(f"\nSaved as the BEFORE result ({r['time'][:16].replace('T', ' ')}, fan mode: {r['mode']}).")
    elif not b:
        print("\nRESULT: CAN'T COMPARE. There is no BEFORE result on this laptop.")
    elif b["mode"] != r["mode"]:
        print(f"\nRESULT: NOT A FAIR TEST. The fan app is on '{r['mode']}'. Set it to '{b['mode']}' and run this again.")
    elif bad:
        print(f"\nRESULT: DON'T PAY YET. A part was changed: {', '.join(bad)}. Ask the centre why.")
    elif g["slowed_pct"] < PASS_SLOW:
        print(f"\nRESULT: FIXED. Slowed by heat only {g['slowed_pct']}% of the time.")
    else:
        print(f"\nRESULT: NOT FIXED. Still slowed by heat {g['slowed_pct']}% of the time. It must be under {PASS_SLOW}%.")


if __name__ == "__main__":
    main()
