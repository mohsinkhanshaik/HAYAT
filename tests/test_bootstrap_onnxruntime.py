"""Setup keeps the GPU build of ONNX Runtime it finds (no pip runs in these tests).

onnxruntime-gpu and the CPU package install the same "onnxruntime" module. Faster Whisper, Piper and openWakeWord ask
pip for the CPU name, so re-running setup next to the GPU build used to install the CPU package over it."""
from __future__ import annotations

import sys
from pathlib import Path

import bootstrap


def fake_environment(monkeypatch, versions_before: dict, versions_after: dict):
    """installed_version answers from `versions_before` until the requirements are installed, then `versions_after`."""
    commands: list[list[str]] = []
    state = {"installed": False}

    def run(command, **_kwargs):
        commands.append([str(part) for part in command])
        if "-r" in command:
            state["installed"] = True
        return 0

    def installed_version(distribution, python=None):
        return (versions_after if state["installed"] else versions_before).get(distribution)

    monkeypatch.setattr(bootstrap, "run", run)
    monkeypatch.setattr(bootstrap, "installed_version", installed_version)
    monkeypatch.setattr(bootstrap, "lock_for_this_host", lambda: None)
    return commands


def test_the_gpu_build_is_put_back_when_the_install_adds_the_cpu_package(monkeypatch):
    commands = fake_environment(monkeypatch, {"onnxruntime-gpu": "1.30.0"},
                                {"onnxruntime-gpu": "1.30.0", "onnxruntime": "1.32.0"})
    bootstrap.install_dependencies()
    install = next(index for index, command in enumerate(commands) if "-r" in command)
    after = commands[install + 1:]
    assert after[0][-3:] == ["uninstall", "-y", "onnxruntime"]
    assert after[1][-4:] == ["install", "--force-reinstall", "--no-deps", "onnxruntime-gpu==1.30.0"]
    assert len(after) == 2


def test_nothing_is_repaired_without_a_gpu_build_or_when_pip_left_it_alone(monkeypatch):
    commands = fake_environment(monkeypatch, {}, {"onnxruntime": "1.32.0"})  # a CPU-only install is ordinary
    bootstrap.install_dependencies()
    assert not any("uninstall" in command or "--force-reinstall" in command for command in commands)
    commands = fake_environment(monkeypatch, {"onnxruntime-gpu": "1.30.0"}, {"onnxruntime-gpu": "1.30.0"})
    bootstrap.install_dependencies()
    assert not any("uninstall" in command or "--force-reinstall" in command for command in commands)


def test_installed_versions_are_read_from_the_interpreter_asked():
    assert bootstrap.installed_version("pytest", Path(sys.executable))
    assert bootstrap.installed_version("no-such-distribution-hayat", Path(sys.executable)) is None
    assert bootstrap.installed_version("pytest", Path("Z:/no/such/python.exe")) is None
