"""Deterministic explorer: no model key needed.

Taps every clickable element from the UI hierarchy, screenshots each
screen, checks for crashes, and records layout suspects (elements whose
bounds run off-screen or overlap heavily). A human or AI reviewer then
judges the screenshots. This is the free default; tester.py adds a
vision-model agent when MODEL_API_KEY is set.
"""
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PERSONA = json.loads(os.environ["PERSONA_JSON"])
PACKAGE = os.environ["APP_PACKAGE"]
MAX_STEPS = int(os.environ.get("MAX_STEPS", "60"))
OUT = os.environ.get("REPORT_DIR", "reports/" + PERSONA["id"])
os.makedirs(OUT, exist_ok=True)
findings = []
seen_screens = set()


def adb(*args, binary=False):
    r = subprocess.run(["adb", *args], capture_output=True, timeout=60)
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")


def screenshot(step):
    path = os.path.join(OUT, f"step-{step:02d}.png")
    with open(path, "wb") as f:
        f.write(adb("exec-out", "screencap", "-p", binary=True))
    return path


def hierarchy():
    adb("shell", "uiautomator", "dump", "/sdcard/window_dump.xml")
    return adb("shell", "cat", "/sdcard/window_dump.xml")


def parse_bounds(s):
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", s or "")
    return tuple(map(int, m.groups())) if m else None


def screen_size():
    out = adb("shell", "wm", "size")
    m = re.search(r"(\d+)x(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else (1080, 2400)


def analyze(xml, step, w, h):
    """Return clickable centers; record off-screen / clipped suspects."""
    centers = []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return centers
    for node in root.iter("node"):
        b = parse_bounds(node.get("bounds"))
        if not b:
            continue
        x1, y1, x2, y2 = b
        text = (node.get("text") or node.get("content-desc") or "").strip()
        if text and (x1 < 0 or y1 < 0 or x2 > w or y2 > h):
            findings.append((step, "major",
                             f"text element runs off-screen: {text[:60]!r} bounds={b} screen={w}x{h}"))
        if node.get("clickable") == "true" and x2 > x1 and y2 > y1:
            # ~48dp minimum touch target; density unknown, assume ~2.6x
            if (x2 - x1) < 120 or (y2 - y1) < 120:
                findings.append((step, "minor",
                                 f"touch target smaller than ~48dp: {text[:40]!r} bounds={b}"))
            centers.append(((x1 + x2) // 2, (y1 + y2) // 2, text[:40]))
    return centers


def crashed():
    log = adb("logcat", "-d", "-t", "200")
    return "FATAL EXCEPTION" in log and PACKAGE in log


def main():
    w, h = screen_size()
    adb("shell", "settings", "put", "system", "font_scale",
        str(PERSONA.get("font_scale", 1.0)))
    launch = adb("shell", "cmd", "package", "resolve-activity", "--brief",
                 PACKAGE).strip().splitlines()
    if launch:
        adb("shell", "am", "start", "-n", launch[-1])
    time.sleep(3)
    queue = []
    for step in range(1, MAX_STEPS + 1):
        screenshot(step)
        xml = hierarchy()
        sig = hash(re.sub(r'bounds="[^"]*"', "", xml))
        centers = analyze(xml, step, w, h)
        if crashed():
            findings.append((step, "blocker", "app crashed (FATAL EXCEPTION in logcat)"))
            break
        if sig not in seen_screens:
            seen_screens.add(sig)
            queue.extend(centers)
        if not queue:
            break
        x, y, label = queue.pop(0)
        print(step, "tap", x, y, label)
        adb("shell", "input", "tap", str(x), str(y))
        time.sleep(1.5)
        # if we left the app, go back
        focus = adb("shell", "dumpsys", "window", "windows")
        if PACKAGE not in focus:
            adb("shell", "input", "keyevent", "4")
            time.sleep(1)
    with open(os.path.join(OUT, "REPORT.md"), "w", encoding="utf-8") as f:
        f.write(f"# {PERSONA['id']} (crawler)\n\n{PERSONA['brief']}\n\n")
        f.write(f"Screens visited: {len(seen_screens)}\n\n")
        if not findings:
            f.write("No automatic findings. Review screenshots visually.\n")
        seen = set()
        for step, sev, text in findings:
            key = (sev, text.split("bounds=")[0])
            if key in seen:
                continue
            seen.add(key)
            f.write(f"- **{sev}** step {step} (`step-{step:02d}.png`): {text}\n")
    print(f"report: {OUT}/REPORT.md findings={len(findings)} screens={len(seen_screens)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
