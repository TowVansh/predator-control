"""Builds the one-page repair agreement: py build.py out.pdf   (serial numbers are read live, never stored here)"""
import html, json, pathlib, subprocess, sys, tempfile

ps = ("$m=Get-CimInstance Win32_PhysicalMemory|Sort-Object SerialNumber;[ordered]@{sn=(Get-CimInstance Win32_BIOS).SerialNumber;"
      "ram=($m|%{$_.SerialNumber}) -join ', '}|ConvertTo-Json -Compress")
d = json.loads(subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                              creationflags=subprocess.CREATE_NO_WINDOW).stdout)
e = {k: html.escape(v) for k, v in d.items()}
page = """<!doctype html><meta charset=utf-8><title>Laptop repair agreement</title><style>
@page{size:A4;margin:13mm 15mm}body{font:10.4pt/1.42 "Segoe UI",Arial,sans-serif;color:#111;margin:0}
h1{font-size:17pt;margin:0 0 1mm}h2{font-size:11.2pt;margin:4.2mm 0 1.2mm;padding-bottom:.6mm;border-bottom:1px solid #111}
p{margin:0 0 1.6mm}ul,ol{margin:0;padding-left:5.2mm}li{margin:0 0 1.1mm}table{width:100%;border-collapse:collapse}
td{padding:1mm 2mm 1mm 0;vertical-align:bottom}.f{border-bottom:1px solid #555;display:inline-block;height:4.6mm}
.sign td{width:50%;padding-top:2mm}.small{font-size:9pt;color:#333}</style>
<h1>Laptop repair agreement</h1><p class=small>Prepared by the customer. Attach to the centre's job sheet.</p>
<table><tr><td>Customer: <b>Suvansh Choudhary</b><td>Phone: <span class=f style="width:46mm"></span><td>Date: <span class=f style="width:28mm"></span></tr>
<tr><td colspan=2>Service centre: <span class=f style="width:88mm"></span><td>Job no.: <span class=f style="width:24mm"></span></tr></table>
<h2>Laptop</h2>
<p><b>Acer Predator Helios 16, PH16-71</b>, part no. NH.QJREM.002, serial no. <b>@sn@</b><br>
Core i9-13900HX, RTX 4070 8 GB, 1 TB Micron 3400 SSD, battery AP21A8T,
32 GB memory (2 × 16 GB SK hynix, serial nos. @ram@)</p>
<h2>Condition at handover</h2><ul>
<li>It turns on and works. Screen, keyboard, ports, sound and Wi-Fi checked together: <span class=f style="width:22mm"></span></li>
<li><b>Fault: it overheats.</b> Measured on 25 Dec 2026 during a 3D render: the graphics chip sat at 88 °C using only 38 W, and was slowed by heat 98% of the time. The processor also reaches 91 °C under load.</li>
<li>Another shop replaced the thermal paste earlier. The type is not known. There may be liquid metal on the processor.</li>
<li>The battery holds 63.0 of its original 90.6 Wh. Windows has logged graphics driver errors and one blue screen (30 Oct 2026). Cause not known.</li>
<li>Marks or damage on the body: <span class=f style="width:112mm"></span></li></ul>
<h2>Work</h2><ul>
<li>Open the laptop, clean the processor and graphics chip, and check for leftover liquid metal.</li>
<li>Fit new thermal material on both chips. Name of material: <span class=f style="width:70mm"></span></li>
<li>Check the thermal pads and replace any that are torn or missing. Clean both fans.</li>
<li>No other work, part change, BIOS update or Windows reset without the customer's approval.</li>
<li>Price including GST: ₹ <span class=f style="width:30mm"></span> &nbsp; Ready by: <span class=f style="width:44mm"></span></li></ul>
<h2>Terms</h2><ol>
<li><b>Test before payment.</b> The customer runs a 4-minute heat test on the charger. In the last minute the graphics chip must be slowed by heat less than 20% of the time (98% before the repair).</li>
<li>If it does not pass, the centre redoes the work free. If it still does not pass, no charge is payable for this work.</li>
<li>If the same fault returns within 90 days, the centre redoes the work free.</li>
<li><b>If the laptop is damaged or stops working because of this work</b>, the centre repairs it free with genuine parts within 15 days. If it cannot, it gives the customer the same or an equal model, or pays today's agreed value of the laptop: ₹ <span class=f style="width:34mm"></span></li>
<li>Any replaced part is returned to the customer. The memory, SSD and battery listed above stay with the laptop.</li>
<li>The customer's files are not opened or copied.</li></ol>
<table class=sign><tr><td>For the centre (name, signature, stamp):<br><br><br><span class=f style="width:78mm"></span>
<td>Customer (signature):<br><br><br><span class=f style="width:78mm"></span></tr></table>"""
for k, v in e.items():
    page = page.replace(f"@{k}@", v)
out = pathlib.Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as t:
    h = pathlib.Path(t, "a.html")
    h.write_text(page, encoding="utf-8")
    subprocess.run([r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "--headless=new", "--disable-gpu", f"--user-data-dir={t}\\p",
                    "--no-pdf-header-footer", f"--print-to-pdf={out}", h.as_uri()], capture_output=True, timeout=50,
                   creationflags=subprocess.CREATE_NO_WINDOW)
print(out, out.stat().st_size)
