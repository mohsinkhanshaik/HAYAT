"""Install the Kokoro-82M voice HAYAT speaks English with: model files checked against pinned hashes.

    python scripts/setup_kokoro_voice.py           # download what is missing, verify, install the runtime
    python scripts/setup_kokoro_voice.py --check   # only report what is present

Weights: Kokoro-82M, Apache-2.0 (hexgrad). ONNX export and runtime: kokoro-onnx, MIT (thewh1teagle). Phonemes come
from eSpeak NG (GPL-3.0, loaded as a separate library by espeakng-loader).

kokoro-onnx asks pip for the CPU "onnxruntime" package. HAYAT already has onnxruntime-gpu, which provides the same
module; letting pip install both overwrites the GPU build. So kokoro-onnx goes in without dependencies and its three
small dependencies are installed by name.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data" / "voices" / "kokoro"
RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {
    "kokoro-v1.0.onnx": ("7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5", 325_532_387),
    "voices-v1.0.bin": ("bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 28_214_398),
}
PACKAGES = ["colorlog>=6.9.0", "espeakng-loader>=0.2.4", "phonemizer-fork==3.3.1"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check() -> dict[str, str]:
    state = {}
    for name, (expected, size) in FILES.items():
        path = TARGET / name
        if not path.is_file():
            state[name] = "missing"
        elif path.stat().st_size != size or sha256(path) != expected:
            state[name] = "wrong file (hash differs)"
        else:
            state[name] = "ok"
    state["kokoro-onnx"] = "ok" if importlib.util.find_spec("kokoro_onnx") else "not installed"
    return state


def download(name: str) -> None:
    expected, size = FILES[name]
    TARGET.mkdir(parents=True, exist_ok=True)
    partial = TARGET / (name + ".part")
    print(f"downloading {name} ({size / 1e6:.0f} MB)")
    with urllib.request.urlopen(RELEASE + name, timeout=60) as response, partial.open("wb") as out:  # noqa: S310
        while block := response.read(1 << 20):
            out.write(block)
    if sha256(partial) != expected:
        partial.unlink(missing_ok=True)
        raise SystemExit(f"{name}: the download does not match the pinned hash; nothing was kept.")
    partial.replace(TARGET / name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only report what is present")
    args = parser.parse_args()
    state = check()
    if not args.check:
        for name in FILES:
            if state[name] != "ok":
                download(name)
        if state["kokoro-onnx"] != "ok":
            pip = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"]
            subprocess.run(pip + ["--no-deps", "kokoro-onnx==0.4.7"], check=True)  # noqa: S603
            subprocess.run(pip + PACKAGES, check=True)  # noqa: S603
        state = check()
    for name, status in state.items():
        print(f"{name:20} {status}")
    return 0 if all(status == "ok" for status in state.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
