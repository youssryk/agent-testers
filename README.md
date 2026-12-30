# agent-testers

AI testers that examine and try your Android app on real Google Android
emulators, in parallel, on GitHub Actions.

Each tester is a persona (device, Android version, locale, font scale)
plus a vision-model agent. It installs your APK, opens the app, taps,
swipes and types like a new user, and writes a bug report with numbered
screenshots: crowding, clipping, overlap, RTL errors, unreadable text,
dead ends and crashes.

## How it works

1. `personas/personas.json` is the single source of truth for testers.
   Add a persona there and the workflow matrix picks it up.
2. `.github/workflows/agent-testers.yml` starts one emulator per persona
   (official Google emulator images, KVM on GitHub runners).
3. `agent/tester.py` runs the loop: screenshot + UI hierarchy, model
   decides one action, adb executes it, findings are recorded.
4. Reports and screenshots upload as workflow artifacts, one per persona.

## Run it

1. Push this repo to GitHub. Public repos get free runners; private
   repos are billed for Actions minutes.
2. Add the `MODEL_API_KEY` secret (Anthropic-compatible vision model).
   Optional variables: `MODEL_NAME`, `MODEL_API_URL`.
3. Actions tab, run `agent-testers`, give it a direct APK URL and the
   app package name.

## Cost and limits

- Emulators: free on public-repo runners.
- Model: paid per tester run; cap it with `max_steps`.
- Agent runs are not deterministic and a finding can be wrong. This
  complements scripted tests and a real-device verdict; it does not
  replace them.
- Use test accounts and test data only, never real user data.
