# Troubleshooting

Start with:

```powershell
cd D:\AI
.\.venv\Scripts\python.exe scripts\doctor.py
.\.venv\Scripts\python.exe -m pip check
```

## `pip check` says "requires onnxruntime, which is not installed"

On a computer with the GPU build of ONNX Runtime (`onnxruntime-gpu`, used for
GPU vision such as [plate reading](anpr.md)), `pip check` lists Faster Whisper,
kokoro-onnx, openWakeWord and Piper this way and exits with 1. Nothing is
missing: the GPU build installs the same `onnxruntime` module under another
package name, which pip does not count. Do not install the CPU `onnxruntime`
package to silence it; it would replace the GPU build in the same folder.
Setup keeps the GPU build when it finds one. Any other line from `pip check`
is a real problem.

## I'm locked out of my own remote page

You should not be: loopback and your LAN subnet are trusted and never banned. If it happens (for example you connect from a new outside network in Anywhere mode and mistype the passphrase), open the **Security** window on the desktop and press **Lift ban**, or delete `data\security\intrusion-bans.json` and restart. Correct passphrases clear the score.

## A search seems stuck, or HAYAT changes the subject

Searches run in the background: HAYAT says it is still searching and posts the result as its own message when done. Ask **did you find something?** for the real status, **cancel the search** to stop it, or open **Searches** on the toolbar. If a lesson keeps answering your messages, say **stop lesson**; a lesson now pauses by itself when you talk about something else.

## Popups appear when I press Ctrl+Space

Before 2026-09-30, the push-to-talk hotkey also reached the focused application. HAYAT now swallows it while push-to-talk is on. If popups still appear, check that `voice.push_to_talk_exclusive` is `true` and that voice is running in push-to-talk mode.

## Hands-free keeps listening after I stop talking

Update to the current version: the noise floor now adapts to steady background noise, and each utterance is capped at `voice.microphone.max_utterance_seconds`. In a very noisy room, raise `voice.microphone.release_ratio` (for example to 0.3) or use push-to-talk.

## HAYAT answers in Arabic, or reads Arabic letter by letter

Say **English please**: that keeps replies in English whatever you write in. Until you choose a language, HAYAT answers in the one you write in. Arabic text is spoken by the Arabic voice (`python -m scripts.setup_arabic`), never spelled out by the English one.

## Something failed without an error message

**Symptom:** a feature quietly does nothing, such as no spoken reply or a camera light that stays on. **Check:** open `data\logs\hayat.log`. HAYAT writes an error it handled there, once a minute at most, with its traceback. For more detail, restart with `$env:HAYAT_LOG_LEVEL = "DEBUG"`.

## PowerShell script will not run

**Symptom:** execution-policy error. **Cause:** local policy blocks scripts. **Check/fix:**

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\start.ps1
```

Use process scope only; do not disable system policy.

## Python or virtual environment

**Symptom:** `python` missing or `.venv` import errors. **Check:** `py -0p`, `Get-Item .\.venv\Scripts\python.exe`. **Fix:** install a supported Python from Python.org if absent, then rerun `setup.ps1`. For a broken environment, preserve diagnostic output before recreating `.venv`.

## Ollama offline or model missing

```powershell
ollama list
Invoke-RestMethod http://localhost:11434/api/tags
```

Start Ollama, then use `/models`. Do not enable paid fallback. If a model is missing, inspect its size/license/RAM/VRAM fit before `ollama pull`.

## "HAYAT's main model is currently unavailable"

**Fixed again on 2026-12-08, at the root.** From 2026-12-05 the message appeared after almost every start. Ollama 0.40 keeps the manifests it rewrites under `manifests-v2/ollama.com/...`; HAYAT's folder check looked only under `manifests/registry.ollama.ai/...`, judged its own models missing and turned its own runtime off. The desktop then never started HAYAT's Ollama, while `.env` still sent every question to port 11435, where nothing listened. The recovery started the machine's Ollama instead (another program, no model store, readiness checked against `.env`'s default model) and gave up after five 60-second waits; the server's own output was discarded. Now:

- Both manifest layouts are read, and `make_portable.py` copies each manifest in the layout it has.
- Port 11435 is HAYAT's own service whatever started HAYAT, and it only ever runs `runtime\ollama\ollama.exe` with HAYAT's store, window (32,768) and one answer at a time. If that file is missing the message says so and asks you to run `setup.py`.
- Ready means a real one-word reply from `hayat:latest`, asked with the same window and keep-alive as every question (a different window would reload the brain), not a version check.
- A preload that finds the service down brings it back, and a question that finds the brain missing tries the same before answering. If that fails, the reply says what failed and what to do.
- The server writes to `data\logs\ollama-hayat.log` (rotated at 20 MB) from every start path.

Measured on 2026-12-08: three cold starts answered 19.5-22 s after launch; two killed servers came back by themselves and answered within 27.4 s; the machine's Ollama on port 11434 was never touched.

**Earlier fix, 2026-11-07.** Three causes were found, and each is now handled without you doing anything:

- **The model service was not running yet, or had stopped.** HAYAT's own Ollama (port 11435) starts with HAYAT. If a
  question finds nothing listening (connection refused, WinError 10061), HAYAT now starts that service, waits for
  it, loads the brain and answers. Recovery runs once at a time. A first answer from cold takes about 70–90 s,
  mostly loading the 22 GB brain from disk. Your machine's own Ollama on port 11434 is never started or stopped by
  HAYAT.
- **The model list looked empty.** With the service down, the brain looked "not installed", so no question ever
  reached the recovery. Reading the model list now brings the service back first.
- **Free memory dipped below the brain's 22 GB estimate.** Other programs were open, and the estimate refused to
  load the brain at all. HAYAT's own brain now always tries when it fits the machine's total RAM plus video memory:
  Ollama puts what fits on the GPU and the rest in RAM. Other models still wait for free memory.

When HAYAT closes, it stops any model service it started itself, and also the brain runner (`llama-server.exe`) that
service spawned. Before 2026-11-07 the runner could survive the close and keep 7 GB of the 8 GB GPU, so the next brain
load (or image generation) had no room. The process tree is now recorded before the service is stopped. Two live
close-and-check runs left nothing on the GPU, where the two runs before the fix each left a runner behind. If recovery fails, the reply says why, for example
"the service could not be brought back: ollama exited during startup". `/provider status` shows the service's state.

## Out of VRAM or model too large

**Symptoms:** slow generation, load error, GPU OOM. **Check:** `/system`, `nvidia-smi`, `/models route TEXT`. Close unrelated GPU applications, use FAST mode or a smaller installed model. Do not download a larger model as a first fix.

## Microphone or transcription

```text
/voice devices
/voice status
/voice probe
```

```powershell
.\.venv\Scripts\python.exe -m app.voice.test_microphone
```

If `/voice probe` reports default input `-1`, Windows has exposed no recording endpoint and HAYAT correctly refuses to claim it is listening. Check Device Manager for an audio controller error, install only the matching OEM/chipset/audio package, reboot, and probe again. If an input exists but text is wrong, use the default array microphone, reduce noise, speak after activation, or adjust the local model/language. Raw recordings are not retained unless explicitly configured.

## Speaker/TTS

```powershell
.\.venv\Scripts\python.exe -m app.voice.test_speaker
```

Check `/voice devices`, output selection, Windows volume, and mute state. Push-to-talk interrupts speech by design.

## Camera unavailable

```text
/camera status
/camera devices
```

```powershell
.\.venv\Scripts\python.exe scripts\camera_hardware_check.py
```

Close applications already using the camera and check Windows privacy settings. `/camera off` releases the handle. OCR unavailable is distinct from camera unavailable.

## Browser or Playwright

**Symptom:** launch/browser executable error. **Check:** `/doctor`, then:

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

Use only if the browser component is missing. Public research can still use HTTP extraction where appropriate.

## Research unavailable or internet offline

Run `/research-status` and `/health`. Verify DNS/HTTPS in PowerShell. The system falls back to cached/validated local knowledge and marks potentially stale information; it must not invent a fetched citation.

During an outage on your side, live intelligence says so instead of blaming the publishers: feeds that were not tried say why ("waiting after this computer was offline"), working cameras are not marked broken, and a shipping chokepoint with no fresh reports shows as "unknown" rather than "calm". "No camera network is loaded yet" means the camera catalogs have never been downloaded on this computer: say "refresh intelligence" once you are online.

## Global intelligence answers slowly

A feed refresh answers within about 25 seconds; feeds still downloading then finish in the background and are recorded by the next refresh. A look around a place waits at most 15 seconds for its sources and names any that did not answer. A quick camera check stops at 25 seconds, says which networks it did not finish, and starts with those next time. Research through Tor is slower than direct reading: several research tools take 30 to 50 seconds, and onion research takes minutes and reports back when it is done.

## Database locked

Stop duplicate AI processes and scheduled workers, wait for the active transaction, then rerun doctor. Do not delete SQLite files. Back them up while the assistant is stopped before repair.

## Disk low

Use `/storage status` and `/storage largest`. Clean only categories identified as disposable; the 300 GB reserve is intentional. Never mass-delete `data/memory` or `data/knowledge`.

## Strange answer, wrong tool, or false success

Use `/brain`, `/models route TEXT`, `/tasks`, `/events`, and `/eval quick`. Rephrase with explicit success criteria. A false action or success claim is a regression: preserve the task ID and turn it into a test. Do not merely increase model size.

## Troubleshooting flows

```text
Voice fails -> device detected? -> no: Windows privacy/device
                            -> yes: microphone test -> STT config -> agent

Camera fails -> PnP device? -> no: hardware/privacy
                        -> yes: another app using it? -> capture test -> vision/OCR

Agent fails -> doctor -> intent correct? -> plan/tool -> permission -> observed state -> verifier
```

**HAYAT doctor says the model is unavailable.** The doctor (`scripts/doctor.py`) now gives the reason. Usually HAYAT's own model server (port 11435), which starts with HAYAT, is simply not running: run the check while HAYAT is open.
