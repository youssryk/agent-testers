"""One AI tester: drives one Android emulator like a real user.

Loop: screenshot + UI hierarchy -> vision model -> one action
(tap / swipe / type / back / done) -> repeat. Writes a Markdown bug
report with numbered screenshots. Model access is Anthropic-compatible
and comes from the MODEL_API_KEY secret; nothing is hard-coded.
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.request

PERSONA = json.loads(os.environ["PERSONA_JSON"])
PACKAGE = os.environ["APP_PACKAGE"]
MAX_STEPS = int(os.environ.get("MAX_STEPS", "60"))
OUT = os.environ.get("REPORT_DIR", "reports/" + PERSONA["id"])
API_KEY = os.environ.get("MODEL_API_KEY", "")
MODEL = os.environ.get("MODEL_NAME", "claude-sonnet-4-5")
API_URL = os.environ.get("MODEL_API_URL", "https://api.anthropic.com/v1/messages")

os.makedirs(OUT, exist_ok=True)
findings = []


def adb(*args, binary=False):
    r = subprocess.run(["adb", *args], capture_output=True, timeout=60)
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")


def screenshot(step):
    path = os.path.join(OUT, f"step-{step:02d}.png")
    data = adb("exec-out", "screencap", "-p", binary=True)
    with open(path, "wb") as f:
        f.write(data)
    return path, base64.b64encode(data).decode()


def hierarchy():
    adb("shell", "uiautomator", "dump", "/sdcard/window_dump.xml")
    return adb("shell", "cat", "/sdcard/window_dump.xml")[:12000]


def ask_model(img_b64, tree, history):
    prompt = (
        f"You are testing an Android app as this persona: {PERSONA['brief']}\n"
        f"History of your actions: {history}\n"
        "Look at the screenshot and UI hierarchy. Reply with ONE JSON object only:\n"
        '{"action":"tap|swipe|type|back|done","x":0,"y":0,"x2":0,"y2":0,'
        '"text":"","finding":"bug you see on this screen, or empty",'
        '"severity":"blocker|major|minor|none"}\n'
        "Coordinates are pixels on the screenshot. Explore like a new user. "
        "Report crowding, clipping, overlap, RTL errors, unreadable text, "
        "dead ends and crashes as findings. Use done when you have explored "
        "the main flows or nothing new appears.\n"
        f"UI hierarchy:\n{tree}"
    )
    body = json.dumps({
        "model": MODEL, "max_tokens": 500,
        "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64",
             "media_type": "image/png", "data": img_b64}},
            {"type": "text", "text": prompt},
        ]}],
    }).encode()
    req = urllib.request.Request(API_URL, data=body, headers={
        "content-type": "application/json",
        "x-api-key": API_KEY,
        "anthropic-version": "2023-06-01",
    })
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.load(r)
    text = "".join(b.get("text", "") for b in data.get("content", []))
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def act(a):
    kind = a.get("action")
    if kind == "tap":
        adb("shell", "input", "tap", str(int(a["x"])), str(int(a["y"])))
    elif kind == "swipe":
        adb("shell", "input", "swipe", str(int(a["x"])), str(int(a["y"])),
            str(int(a.get("x2", a["x"]))), str(int(a.get("y2", a["y"]))), "300")
    elif kind == "type":
        safe = str(a.get("text", "")).replace(" ", "%s").replace("'", "")
        adb("shell", "input", "text", safe)
    elif kind == "back":
        adb("shell", "input", "keyevent", "4")
    time.sleep(1.5)


def main():
    if not API_KEY:
        print("MODEL_API_KEY secret is missing; cannot run the tester.")
        return 2
    adb("shell", "settings", "put", "system", "font_scale",
        str(PERSONA.get("font_scale", 1.0)))
    adb("shell", "am", "start", "-n",
        adb("shell", "cmd", "package", "resolve-activity", "--brief",
            PACKAGE).strip().splitlines()[-1])
    time.sleep(3)
    history = []
    for step in range(1, MAX_STEPS + 1):
        _, img = screenshot(step)
        try:
            a = ask_model(img, hierarchy(), history[-10:])
        except Exception as e:  # keep the run alive, record the failure
            findings.append((step, "minor", f"model call failed: {e}"))
            break
        if a.get("finding"):
            findings.append((step, a.get("severity", "minor"), a["finding"]))
        history.append({k: a.get(k) for k in ("action", "x", "y", "text")})
        print(step, a.get("action"), a.get("finding", ""))
        if a.get("action") == "done":
            break
        act(a)
    with open(os.path.join(OUT, "REPORT.md"), "w", encoding="utf-8") as f:
        f.write(f"# {PERSONA['id']}\n\n{PERSONA['brief']}\n\n")
        f.write(f"Device profile: {PERSONA['device']}, API {PERSONA['api']}, "
                f"locale {PERSONA['locale']}, font scale {PERSONA.get('font_scale')}\n\n")
        if not findings:
            f.write("No findings.\n")
        for step, sev, text in findings:
            f.write(f"- **{sev}** step {step} (`step-{step:02d}.png`): {text}\n")
    print(f"report written: {OUT}/REPORT.md, {len(findings)} findings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
