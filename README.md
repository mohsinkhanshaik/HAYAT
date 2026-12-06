<div align="center">

# HAYAT

**A private, local-first AI assistant for Windows — your own AI that runs on your own computer.**

Talk to it, let it research the web, see through your camera and screen, use your apps, write code, make images and
video, track markets and jobs, and remember what matters — with a local language model and no cloud account.

[![Release](https://img.shields.io/github/v/release/mohsinkhanshaik/HAYAT)](https://github.com/mohsinkhanshaik/HAYAT/releases/latest)
[![Checks](https://github.com/mohsinkhanshaik/HAYAT/actions/workflows/checks.yml/badge.svg)](https://github.com/mohsinkhanshaik/HAYAT/actions/workflows/checks.yml)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
![Tests](https://img.shields.io/badge/tests-11%2C582-brightgreen)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Platform](https://img.shields.io/badge/platform-Windows%2011-0078D6)
![Cost](https://img.shields.io/badge/API%20cost-%240-success)
[![Model on Hugging Face](https://img.shields.io/badge/%F0%9F%A4%97%20model-HAYAT--35B-yellow)](https://huggingface.co/Mohsinkhanshaik/HAYAT-35B-A3B-Uncensored-GGUF)

[Quick start](#quick-start) · [What it can do](#what-it-can-do) · [**HAYAT explained**](docs/hayat-explained.md) ·
[How to use it](docs/how-to-use-hayat.md) ·
[Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) ·
[Discussions](https://github.com/mohsinkhanshaik/HAYAT/discussions) · [Models](#models)

<img src="docs/images/home.png" alt="HAYAT's home screen: a chat box, quick actions and a live neural workspace" width="860">

</div>

---

## Why HAYAT

- **Private by default.** The language model, your conversations, memory, files and camera stay on your machine, and
  no analytics are sent anywhere. It goes online for web research (which can go through Tor), the live feeds you
  open, and background learning on topics it could not answer (`/learn stop` turns that off).
- **Zero-cost.** No paid APIs, no subscriptions. Paid fallbacks are blocked by policy, not by promise.
- **It acts, and proves it.** HAYAT runs real tools — files, browser, Windows apps, research, media — and only says
  something was done when the tool result shows it. Anything that touches the outside world waits for your approval.
  It will not delete Windows' own files, format a drive or switch the computer's protection off, and code it writes
  for itself is held to the same rules as its shell.
- **It tells the truth about itself.** It says when it does not know, when a step failed and why, and cites the pages
  it read. Answers are plain language, never raw data dumps.
- **One assistant, many surfaces.** Desktop app, voice, terminal and an authenticated web client share one runtime.

## What it can do

| Area | Highlights |
| --- | --- |
| **Talk and think** | Natural chat with a local 35B mixture-of-experts model; reply speed Auto/Fast/Medium/Deep with casual talk always quick; corrections remembered; understands English, Hinglish, Hindi, Urdu, Arabic and Telugu; optional "ask Claude/ChatGPT/Gemini" with your own key |
| **Voice** | Push-to-talk, hands-free, or wake words "Hayat" and "Jarvis"; local speech recognition and speech output |
| **Research** | Background web research with cited sources, freshness and conflict checks; optional Tor and onion research |
| **See** | Webcam and screen understanding, text reading (OCR), person detection, consent-only face enrollment |
| **Use your computer** | Open and drive Windows apps by control name, browse websites, fill forms with your OK; work on files you name by path (read, count, edit, zip and unzip) and check free disk space |
| **Create** | Images (SDXL) and short local video clips, documents, PDFs and Word files, code |
| **Remember** | Long-term memory with recall, a running picture of what you are working on, and lessons from past mistakes; forgets what you ask it to forget |
| **Work and money** | Job search with CV matching, business planning, invoices, a read-only Trade Center for crypto and stocks |
| **World awareness** | Global intelligence: public cameras, hazards, weather, satellites and news on a live map |
| **Privacy tools** | Tor masking, location-exposure checks, network guard, secret redaction, Windows Hello owner checks |
| **Build** | Reverse-engineering workbench, code tools, automations and reminders, worker teams for bigger jobs |

**Deep dive:** [HAYAT explained](docs/hayat-explained.md) covers how every part works inside — the 21-part brain,
memory and its "DNA" association graph, 24/7 learning and self-upgrade, predictions and their measured track
records, people and client search, jobs, markets, global intelligence, vision, media, voice, privacy and limits —
with today's test results. The full list of 42 areas, each with words to say and the window to open, is in
**[How to use HAYAT](docs/how-to-use-hayat.md)**.

### A look inside

| Trade Center (read-only, live) | Global intelligence |
| --- | --- |
| <img src="docs/images/trade-center.png" alt="Trade Center: live Bitcoin chart with forecast range, order book and recent trades" width="420"> | <img src="docs/images/global-intelligence.png" alt="Global intelligence: world map with feeds, filters and event assessment" width="420"> |
| **What can HAYAT do?** | **Brain 5D** |
| <img src="docs/images/what-can-hayat-do.png" alt="The capability guide with 40 areas and Try buttons" width="420"> | <img src="docs/images/brain.png" alt="Brain 5D: HAYAT's 21 subsystems on a 3D brain with an activity timeline" width="420"> |

### Feature status

| Capability | Status | Notes |
|---|---|---|
| Conversation and agent loop | Working | One shared core for text and voice |
| Public-web research | Working | Free provider chain; web content is treated as untrusted data |
| Windows and browser control | Working | Permissioned, observed and verified |
| Voice | Working | Local speech in and out |
| Camera OCR | Working | Windows OCR first, bundled Tesseract as fallback |
| Image and video generation | Working | Local stable-diffusion.cpp engine on your GPU |
| Tor web reading | Working | Remembered on/off; starts on demand; never silently falls back to direct |
| Fine-tuning | Gated | Local QLoRA path exists; promotion requires passing held-out evaluation |

## Quick start

**You need:** Windows 10/11, Python 3.11 or newer (developed and tested on 3.14) and [Ollama](https://ollama.com).
Any machine with 8 GB of memory can start; an NVIDIA GPU helps but is not required.

```powershell
git clone https://github.com/mohsinkhanshaik/HAYAT.git
cd HAYAT
winget install Ollama.Ollama
.\setup.ps1          # everything else, including the brain that fits this computer
python run.py        # opens the desktop app
```

**Setup picks the brain for your machine.** With about 30 GB of memory or more it downloads the full brain,
HAYAT 35B-A3B (22 GB, uncensored, with vision). Below that it downloads HAYAT Open 4B (2.5 GB, text only),
which runs well on an ordinary laptop. It prints which one it chose and why. To choose yourself, set
`$env:HAYAT_BRAIN = "35b"` or `"4b"` before running setup; a brain already installed is kept. Run
`python scripts/doctor.py` any time to see what is installed and what is missing. More detail:
[getting started](docs/getting-started.md) and [troubleshooting](docs/troubleshooting.md).

## Models

| Model | Size | Use |
| --- | --- | --- |
| [HAYAT-35B-A3B-Uncensored-GGUF](https://huggingface.co/Mohsinkhanshaik/HAYAT-35B-A3B-Uncensored-GGUF) | 22 GB | The default brain (Qwen3.6-35B-A3B, about 3B active per token), with vision |
| [HAYAT-Open-4B](https://huggingface.co/Mohsinkhanshaik/HAYAT-Open-4B) | 2.5–4.3 GB | Small experimental model for lighter machines |

HAYAT works with any Ollama model; see [models](docs/models.md).

### How the brain is chosen

Brains are compared in an intelligence championship of generated tasks nobody has seen before: logic grids,
contradictions, routes, plans, counting, exact probability, bug fixes, program tracing, instructions planted in data,
long documents, missing information and more, each answer checked by code. Every candidate answers the same tasks;
differences are reported with a 95 % interval and McNemar's exact test; a final holdout is sealed before use, used once
and retired.

The December 2026 round, on one laptop (8 GB GPU, 48 GB memory):

| Test | Before | After | Verdict |
| --- | --- | --- | --- |
| Whole assistant, never-seen holdout (18 tasks) | 11 | **17** | better, p = 0.031 |
| Whole assistant, development tasks (36) | 19 | 33 | better, p = 0.001 |
| The models alone, the same holdout (54 tasks) | 46 | 47 | no measurable difference |

The gain came from the system around the model (room to answer, exact calculation, routing), not from a smarter
model. The round chose Qwen4-35B-A3B (abliterated) for the development machine; the published HAYAT-35B-A3B package is
still built on Qwen3.6, which scored the same on its own. HAYAT is not at frontier level, and the report says where
the gap lies. Report, statistics, latency and limits: [championship report](docs/championship-2026-12-05.md). Every
row behind it is in `data/benchmarks/championship/evidence/`, and
`python scripts/championship.py report --evidence data/benchmarks/championship/evidence/2026-12-05 --labels ...`
recomputes the tables.

## How it is built

<img src="docs/images/brain.png" alt="Brain 5D: HAYAT's parts as a live 3D map with a timeline of what each one did" width="860">

- **Python** desktop app (Tkinter), local **Ollama** for language and vision, **stable-diffusion.cpp** for media,
  **Playwright** for browsing and **Windows UI Automation** for apps.
- 794 modules, about 242,000 lines, **11,582 automated tests**. 11,410 run offline in about 25 minutes. The other 172
  are skipped in an ordinary run: opt-in live checks against real models and networks, and checks that need models or
  files a fresh copy does not have.
- Every tool is registered with a permission class and [certified](docs/certification.md) against its contracts
  (who may run it, approvals, network loss, real services). What HAYAT says it did is held to the record of what ran
  ([execution truth](docs/execution-truth.md)). Trusted skills carry their [provenance](docs/skills.md) and can be
  rolled back.
- Start reading at [architecture](docs/architecture.md) and the [technical tour](docs/technical-tour.md).

## Help make it more powerful

HAYAT is built in the open, and the next steps are clear. The [roadmap](ROADMAP.md) lists them, each with an open issue:

- **More honest, more uncensored answers** — measure false refusals and unrequested disclaimers, and evaluate
  newer uncensored local models ([#1](https://github.com/mohsinkhanshaik/HAYAT/issues/1),
  [#2](https://github.com/mohsinkhanshaik/HAYAT/issues/2)).
- **Deeper reasoning** — verify multi-step answers before replying
  ([#3](https://github.com/mohsinkhanshaik/HAYAT/issues/3)).
- **Faster and broader** — quicker start, more free research sources, Linux support, a good default for small
  machines ([#5](https://github.com/mohsinkhanshaik/HAYAT/issues/5)–[#7](https://github.com/mohsinkhanshaik/HAYAT/issues/7),
  [#10](https://github.com/mohsinkhanshaik/HAYAT/issues/10)).
- **First contribution?** Start with a
  [good first issue](https://github.com/mohsinkhanshaik/HAYAT/labels/good%20first%20issue).

Read **[CONTRIBUTING.md](CONTRIBUTING.md)** for the layout, how to run the tests, and the few rules every change
follows (code + tests + docs, honest results, no paid services). Security problems: see [SECURITY.md](SECURITY.md).

## Talk to the creator

Questions, ideas, show-and-tell, or want to work on HAYAT together? Start a thread in
**[Discussions](https://github.com/mohsinkhanshaik/HAYAT/discussions)** — that is the best way to reach me.
Bugs go in [Issues](https://github.com/mohsinkhanshaik/HAYAT/issues).

[![GitHub](https://img.shields.io/badge/GitHub-mohsinkhanshaik-181717?logo=github)](https://github.com/mohsinkhanshaik)
[![LinkedIn](https://img.shields.io/badge/LinkedIn-Mohsin_Khan_Shaik-0A66C2?logo=linkedin)](https://www.linkedin.com/in/mohsin-khan-shaik-972817213/)
[![X](https://img.shields.io/badge/X-@MohsinKhanShai5-000000?logo=x)](https://x.com/MohsinKhanShai5)
[![Website](https://img.shields.io/badge/Website-mohsinkhanshaik.com-555555?logo=googlechrome)](https://mohsinkhanshaik.com/)

## Free, forever, and yours to run

HAYAT runs entirely on **your** computer. There is no server to depend on and nobody else's machine needs to be on:
once installed, your copy works on its own. It costs nothing — no account, no subscription, no paid API; paid
services are blocked by policy. GitHub and Hugging Face downloads are free.

## Licence

HAYAT is free software under the [GNU AGPL-3.0](LICENSE): use it, study it, change it and share it. If you distribute
a changed version, or offer it to others over a network, share your source under the same licence. Two additional
terms in [NOTICE](NOTICE) keep its origin visible: every copy keeps the credit **"HAYAT, created by Mohsin Khan
Shaik"**, and changed versions say they are based on HAYAT rather than presenting themselves as the original.
Third-party components keep their own licences — see [NOTICE](NOTICE).

**HAYAT was created by [Mohsin Khan Shaik](https://github.com/mohsinkhanshaik).**
