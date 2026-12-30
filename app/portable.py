"""HAYAT's own runtime, kept inside its folder so it runs by itself.

``runtime/`` holds a copy of Python, of the Ollama program, and of only the
models HAYAT uses. From there HAYAT runs its own Ollama on its own port
(:data:`PORT`), so it never touches, and is never disturbed by, an Ollama
installed on the machine. Nothing is moved out of the system install; the
folder has copies.

Standard library only: the launcher imports this before the virtual
environment is known to work.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from app.models.foundation import BUILDS

ROOT = Path(__file__).resolve().parents[1]
#: HAYAT's port, one above Ollama's default so the two never collide.
PORT = 11435
#: The models HAYAT needs: its identity model, that model's foundation (which also does vision and DEEP-mode
#: advice), and embeddings. Other installed models are optional.
MODELS = ("hayat:latest", BUILDS[0], "nomic-embed-text:latest")
#: Set to "0" to run against the machine's Ollama even when runtime/ exists.
SWITCH = "HAYAT_PORTABLE"
#: The brain's context window in tokens: what HAYAT asks for on every request and its own server's default, so no
#: request makes Ollama reload the model (~12 s each way when two windows alternate). Measured 2026-12-08 on this
#: laptop (Qwen4-35B-A3B, Ollama 0.40.21, q8_0 cache, prompt filled to ~80 %): 4,096 to 32,768 tokens all load in
#: 9-10 s, use the same memory (~6.5 GB of GPU, ~19.6 GB working set), write ~33 tok/s and recall every planted fact;
#: 65,536 is the first size that costs something (less of the model on the GPU, follow-ups ~13 % slower). The context
#: budget's largest turn (a deep question or a long thread) asks for 32,768, so that is the window.
CONTEXT_LENGTH = 32768
#: Where Ollama keeps model manifests, newest layout first, as (folder, default registry host). Ollama 0.40 writes
#: ``manifests-v2/ollama.com/...`` and still reads the older ``manifests/registry.ollama.ai/...``, moving a manifest
#: to the new layout whenever it rewrites one. On 2026-12-05 the brain's manifests moved; a check that knew only the
#: old layout then called the folder incomplete, so no launch path started HAYAT's own Ollama and every reply failed
#: with "main model unavailable".
MANIFEST_LAYOUTS = (("manifests-v2", "ollama.com"), ("manifests", "registry.ollama.ai"))


def runtime_dir(root: Path = ROOT) -> Path:
    return root / "runtime"


def python_home(root: Path = ROOT) -> Path:
    return runtime_dir(root) / "python"


def ollama_executable(root: Path = ROOT) -> Path:
    return runtime_dir(root) / "ollama" / ("ollama.exe" if os.name == "nt" else "ollama")


def tesseract_executable(root: Path = ROOT) -> Path:
    """Optional OCR fallback; Windows OCR is preferred, so its absence is not a gap."""
    return runtime_dir(root) / "tesseract" / ("tesseract.exe" if os.name == "nt" else "tesseract")


def models_dir(root: Path = ROOT) -> Path:
    return runtime_dir(root) / "ollama-models"


def base_url() -> str:
    return f"http://127.0.0.1:{PORT}"


def _manifest_parts(name: str) -> tuple[str, list[str], str]:
    """(registry host, or "" for Ollama's own; the model's path parts; the tag) of a model name.

    ``hayat`` is ``library/hayat:latest`` on Ollama's registry; ``hf.co/user/repo:Q4_K_M`` names its host.
    """
    model, sep, tag = name.rpartition(":")
    if not sep or "/" in tag:
        model, tag = name, ""
    parts = [part for part in model.split("/") if part]
    host = parts.pop(0) if len(parts) > 1 and "." in parts[0] else ""
    if len(parts) == 1:
        parts.insert(0, "library")
    return host, parts, tag or "latest"


def manifest_candidates(store: Path, name: str) -> list[Path]:
    """Every place a model's manifest can be, one per layout in :data:`MANIFEST_LAYOUTS`, newest first."""
    host, parts, tag = _manifest_parts(name)
    return [store / folder / (host or registry) / Path(*parts) / tag for folder, registry in MANIFEST_LAYOUTS]


def manifest_path(store: Path, name: str) -> Path:
    """Where the manifest of ``name`` is; the older layout's place when it is in neither."""
    candidates = manifest_candidates(store, name)
    return next((path for path in candidates if path.is_file()), candidates[-1])


def blob_path(store: Path, digest: str) -> Path:
    return store / "blobs" / digest.replace(":", "-")


def manifest_digests(path: Path) -> list[tuple[str, int]]:
    """Every blob one model manifest needs: (digest, size), config first."""
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = [data.get("config") or {}, *(data.get("layers") or [])]
    return [(str(item["digest"]), int(item.get("size") or 0)) for item in entries if item.get("digest")]


def weights_of(name: str, root: Path = ROOT) -> str:
    """The digest of the weights behind a model's name; "" when it is not here. The name stays when the weights are exchanged for others."""
    try:
        layers = json.loads(manifest_path(models_dir(root), name).read_text(encoding="utf-8")).get("layers") or []
        return next((str(layer["digest"]) for layer in layers if str(layer.get("mediaType") or "").endswith("image.model")), "")
    except (OSError, ValueError, KeyError, AttributeError):
        return ""


def missing(root: Path = ROOT) -> list[str]:
    """What the folder still lacks to run by itself; empty when complete."""
    gaps: list[str] = []
    python = python_home(root) / ("python.exe" if os.name == "nt" else "bin/python3")
    if not python.is_file():
        gaps.append(f"Python ({python})")
    if not ollama_executable(root).is_file():
        gaps.append(f"Ollama ({ollama_executable(root)})")
    store = models_dir(root)
    for name in MODELS:
        # Either build of the foundation will do: after an update the folder still holds the other one, and called incomplete, HAYAT's own server was not started.
        gap = "" if name in BUILDS and any(not model_gap(store, build) for build in BUILDS) else model_gap(store, name)
        if gap:
            gaps.append(gap)
    return gaps


def model_gap(store: Path, name: str) -> str:
    """What one model lacks in ``store``; empty when its manifest and every blob are in place."""
    manifest = manifest_path(store, name)
    if not manifest.is_file():
        return f"model {name}"
    try:
        needed = manifest_digests(manifest)
    except (OSError, ValueError, KeyError):
        return f"model {name} (unreadable manifest)"
    for digest, size in needed:
        blob = blob_path(store, digest)
        if not blob.is_file() or (size and blob.stat().st_size != size):
            return f"model {name} (blob {digest[:19]})"
    return ""


def complete(root: Path = ROOT) -> bool:
    return not missing(root)


def active(root: Path = ROOT) -> bool:
    """Whether this process should use the in-folder runtime."""
    choice = os.getenv(SWITCH, "").strip()
    if choice == "0":
        return False
    return choice == "1" or complete(root)


#: From how many tokens the model server copies the parts of the brain that live in ordinary memory to the graphics
#: card before it reads (32 by itself). Measured per computer: app/models/server_tuning.py.
COPY_FROM = "GGML_OP_OFFLOAD_MIN_BATCH"
SERVER_SETTINGS = Path("data/memory/model_server.json")


def this_computer() -> str:
    """What a measurement belongs to: the folder may be moved to another computer, where it says nothing."""
    import platform

    return f"{os.environ.get('PROCESSOR_IDENTIFIER') or platform.machine()}, {os.cpu_count()} threads"


def server_settings(root: Path = ROOT) -> dict[str, str]:
    """The model server's settings measured on this computer; empty until they are (or when they are another's, or another brain's: today's brain reads
    fastest without the copy, a smaller build of it 1.6 times as fast with it, measured on 28 December 2026)."""
    try:
        kept = json.loads((root / SERVER_SETTINGS).read_text(encoding="utf-8"))
        tokens = int(kept["copy_from_tokens"])
    except (OSError, ValueError, TypeError, KeyError):
        return {}
    if kept.get("computer") != this_computer() or not 1 <= tokens <= 65536 or other_brain(kept, root):
        return {}
    return {COPY_FROM: str(tokens)}


def other_brain(kept: dict[str, object], root: Path = ROOT) -> bool:
    """Whether a measurement was made with other weights than the ones behind that name now. Records without the weights are taken as they are."""
    then, now = str(kept.get("weights") or ""), weights_of(str(kept.get("model") or "hayat:latest"), root)
    return bool(then and now and then != now)


def save_server_settings(measured: dict[str, object], root: Path = ROOT) -> Path:
    path = root / SERVER_SETTINGS
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(measured, indent=1), encoding="utf-8")
    temporary.replace(path)
    return path


def environment(root: Path = ROOT) -> dict[str, str]:
    """What HAYAT and its Ollama need to find each other inside the folder."""
    return {
        **{name: os.environ.get(name, value) for name, value in server_settings(root).items()},
        # Prompts the server keeps in ordinary memory after they are replaced. Its own limit is 8 GiB, which a long day
        # of talk fills: on 2026-12-20 this 40 GB computer had 1.4 GB left and every window was slow. 2 GiB reads and
        # writes as fast (470 and 467 tokens a second read, 38 written; measured 2026-12-21).
        "LLAMA_ARG_CACHE_RAM": os.environ.get("LLAMA_ARG_CACHE_RAM", "2048"),
        SWITCH: "1",
        "OLLAMA_HOST": f"127.0.0.1:{PORT}",
        "OLLAMA_MODELS": str(models_dir(root)),
        "OLLAMA_NO_CLOUD": "1",
        "OLLAMA_BASE_URL": base_url(),
        # Flash attention and an 8-bit KV cache reduce context memory. The
        # current 34.7B identity also uses host RAM: its quantized weights do
        # not fit entirely on this 8 GB GPU. Earlier full-GPU/throughput
        # measurements were for the former 9.7B identity, not this model.
        # Set either variable yourself to override.
        "OLLAMA_FLASH_ATTENTION": os.environ.get("OLLAMA_FLASH_ATTENTION", "1"),
        "OLLAMA_KV_CACHE_TYPE": os.environ.get("OLLAMA_KV_CACHE_TYPE", "q8_0"),
        # The window a request without its own gets. Ollama 0.40 otherwise picks one from free VRAM (4,096 on this
        # 8 GB GPU), and a request at a different window than the loaded one reloads the model.
        "OLLAMA_CONTEXT_LENGTH": os.environ.get("OLLAMA_CONTEXT_LENGTH", str(CONTEXT_LENGTH)),
        # One answer at a time: what Ollama 0.40 chooses for this brain anyway, stated so HAYAT's own count of the
        # server's parallel requests (app/agents/capacity.py) is the real one rather than Ollama's general default.
        "OLLAMA_NUM_PARALLEL": os.environ.get("OLLAMA_NUM_PARALLEL", "1"),
        # Never delete blobs at start-up. Ollama 0.35 does not read the manifests 0.40 writes (manifests-v2/), so on
        # 2026-12-05 starting the old engine once deleted the new Qwen4 brain's 36 GB as "unused": a rollback to an
        # older engine must not destroy the newer brain. Removing a model is `ollama rm`, done on purpose.
        "OLLAMA_NOPRUNE": "1",
    }


def activate(root: Path = ROOT) -> bool:
    """Point this process (and what it starts) at the in-folder runtime."""
    if not active(root):
        return False
    os.environ.update(environment(root))
    return True


def repair_venv(root: Path = ROOT) -> bool:
    """Point ``.venv`` at the Python in the folder; True if the file changed.

    A venv records the absolute path of the Python it was made from. Rewriting
    that record, rather than rebuilding the venv, keeps every installed
    package and lets the folder move to another drive and still start.
    """
    config = root / ".venv" / "pyvenv.cfg"
    home = python_home(root)
    if not config.is_file() or not (home / ("python.exe" if os.name == "nt" else "bin")).exists():
        return False
    before = config.read_text(encoding="utf-8")
    values = {"home": str(home), "executable": str(home / ("python.exe" if os.name == "nt" else "bin/python3"))}
    lines = []
    for line in before.splitlines():
        key = line.split("=", 1)[0].strip().lower()
        lines.append(f"{key} = {values.pop(key)}" if key in values else line)
    lines += [f"{key} = {value}" for key, value in values.items()]
    after = "\n".join(lines) + "\n"
    if after == before:
        return False
    config.write_text(after, encoding="utf-8")
    return True
