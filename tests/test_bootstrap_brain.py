"""Setup builds HAYAT's brain on a model this computer can actually run (no download in these tests)."""
from __future__ import annotations

import bootstrap


def test_an_installed_full_brain_is_kept_whatever_the_memory():
    key, reason = bootstrap.choose_brain(16, {bootstrap.BRAINS["35b"]["base"]})
    assert key == "35b" and "already installed" in reason
    # One with the smaller pack goes on with it, also where the full one would fit (no surprise 37 GB download).
    assert bootstrap.choose_brain(64, {bootstrap.BRAINS["35b-small"]["base"]}, "", (0, 40, 21))[0] == "35b-small"
    # An install made before the Qwen4 package keeps its Qwen3.6 brain (no surprise 37 GB download) and is told how
    # to move.
    key, reason = bootstrap.choose_brain(64, {bootstrap.BRAINS["35b-qwen3.6"]["base"]}, "", (0, 40, 21))
    assert key == "35b-qwen3.6" and "already installed" in reason and "HAYAT_BRAIN=35b" in reason


def test_an_ollama_too_old_for_qwen4_gets_the_qwen36_brain():
    key, reason = bootstrap.choose_brain(39.7, set(), "", (0, 35, 0))
    assert key == "35b-qwen3.6" and "0.35.0" in reason and "0.40.21" in reason and "HAYAT_BRAIN=35b" in reason
    assert bootstrap.choose_brain(39.7, set(), "", (0, 40, 21))[0] == "35b"
    assert bootstrap.choose_brain(39.7, set(), "", (1, 0, 0))[0] == "35b"
    assert bootstrap.choose_brain(39.7, set(), "", None)[0] == "35b"  # unknown version: no limit assumed
    assert bootstrap.choose_brain(15.8, set(), "", (0, 35, 0))[0] == "4b"  # memory still comes first
    key, reason = bootstrap.choose_brain(24.8, set(), "", (0, 35, 0))      # too little for Qwen3.6, enough for Qwen4's smaller pack after an update of Ollama
    assert key == "4b" and "0.40.21" in reason and "HAYAT_BRAIN=35b-small" in reason


def test_ollama_version_is_read_from_either_line(monkeypatch):
    def answering(stdout, stderr=""):
        return lambda *a, **k: type("Done", (), {"stdout": stdout, "stderr": stderr})()

    monkeypatch.setattr(bootstrap.subprocess, "run", answering("ollama version is 0.40.21\n"))
    assert bootstrap.ollama_version() == (0, 40, 21)
    monkeypatch.setattr(bootstrap.subprocess, "run", answering(
        "", "Warning: could not connect to a running Ollama instance\nWarning: client version is 0.35.0\n"))
    assert bootstrap.ollama_version() == (0, 35, 0)
    monkeypatch.setattr(bootstrap.subprocess, "run", answering("no version here"))
    assert bootstrap.ollama_version() is None


def test_a_new_install_builds_the_qwen4_foundation_from_the_published_package(tmp_path, monkeypatch):
    commands = []
    monkeypatch.setattr(bootstrap, "ollama_version", lambda: (0, 40, 21))
    monkeypatch.setattr(bootstrap, "total_ram_gib", lambda: 39.7)
    monkeypatch.setattr(bootstrap, "installed_models", lambda: set())
    monkeypatch.setattr(bootstrap, "brain_modelfile", lambda key: tmp_path / f"hayat-{key}.Modelfile")
    monkeypatch.setattr(bootstrap, "run", lambda command, **kwargs: commands.append(command) or 0)
    monkeypatch.delenv("HAYAT_BRAIN", raising=False)
    bootstrap.provision_brain()
    brain = bootstrap.BRAINS["35b"]
    assert commands == [
        ["ollama", "pull", brain["pull"]],
        ["ollama", "create", brain["base"], "-f", str(bootstrap.ROOT / brain["foundation"])],
        ["ollama", "create", "hayat:latest", "-f", str(tmp_path / "hayat-35b.Modelfile")],
    ]


def test_a_failed_download_builds_nothing(monkeypatch):
    commands = []
    monkeypatch.setattr(bootstrap, "ollama_version", lambda: (0, 40, 21))
    monkeypatch.setattr(bootstrap, "total_ram_gib", lambda: 39.7)
    monkeypatch.setattr(bootstrap, "installed_models", lambda: set())
    monkeypatch.setattr(bootstrap, "run", lambda command, **kwargs: commands.append(command) or 1)
    monkeypatch.delenv("HAYAT_BRAIN", raising=False)
    bootstrap.provision_brain()
    assert commands == [["ollama", "pull", bootstrap.BRAINS["35b"]["pull"]]]


def _modelfile(path) -> dict:
    """A Modelfile's instructions: FROM lines, SYSTEM text, and every other instruction line in order."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    system = text.split('SYSTEM """', 1)[1].split('"""', 1)[0] if 'SYSTEM """' in text else None
    outside = text.split('SYSTEM """', 1)[0] + (text.split('SYSTEM """', 1)[1].split('"""', 1)[1] if system else "")
    lines = [line.strip() for line in outside.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return {"from": [line for line in lines if line.startswith("FROM ")], "system": system,
            "settings": [line for line in lines if not line.startswith("FROM ")]}


def test_the_public_foundation_runs_the_published_package_with_the_owners_settings():
    root = bootstrap.ROOT / "models" / "foundations"
    names = {"35b": "qwen4-35b-a3b-abliterated", "35b-small": "qwen4-35b-a3b-abliterated-iq3s"}
    for key, name in names.items():
        public, owners = _modelfile(root / f"{name}.public.Modelfile"), _modelfile(root / f"{name}.Modelfile")
        assert public["from"] == [f"FROM {bootstrap.BRAINS[key]['pull']}"]
        assert public["settings"] == owners["settings"]
        assert bootstrap.ROOT / bootstrap.BRAINS[key]["foundation"] == root / f"{name}.public.Modelfile"
    assert len({tuple(_modelfile(root / f"{name}.Modelfile")["settings"]) for name in names.values()}) == 1


def test_the_published_qwen4_package_is_hayat_as_it_runs_here():
    """The Hugging Face package's Modelfile: the identity's SYSTEM byte for byte, and the foundation's settings plus
    the identity's own (what hayat:latest runs). A change to either means re-uploading the package's Modelfile."""
    package = _modelfile(bootstrap.ROOT / "models/huggingface/hayat-qwen4-35b-a3b-abliterated/Modelfile")
    identity = _modelfile(bootstrap.ROOT / "models/hayat/Modelfile")
    foundation = _modelfile(bootstrap.ROOT / "models/foundations/qwen4-35b-a3b-abliterated.Modelfile")
    assert package["system"] == identity["system"]
    assert package["from"] == ["FROM ./Qwen4-35B-A3B-abliterated-UD-Q4_K_XL.gguf", "FROM ./mmproj-F16.gguf"]

    def parameters(settings):
        return {line.split()[1]: line.split()[2] for line in settings if line.startswith("PARAMETER ")}

    assert parameters(package["settings"]) == {**parameters(foundation["settings"]), **parameters(identity["settings"])}
    assert [line for line in package["settings"] if not line.startswith("PARAMETER ")] == ["RENDERER qwen4",
                                                                                          "PARSER qwen4"]


def test_the_published_params_are_the_foundations_settings():
    """Hugging Face serves the package's ``params`` file as the settings of a pull straight from the Hub, in place of
    the stop words it would generate (one of them, ``<think>``, would end a thinking reply at once). Setup's foundation
    inherits it, so it must hold exactly the owner's foundation settings, typed as Ollama types them."""
    import json

    published = json.loads((bootstrap.ROOT / "models/huggingface/hayat-qwen4-35b-a3b-abliterated/params")
                           .read_text(encoding="utf-8"))
    foundation = _modelfile(bootstrap.ROOT / "models/foundations/qwen4-35b-a3b-abliterated.Modelfile")
    expected = {}
    for line in foundation["settings"]:
        if line.startswith("PARAMETER "):
            _, key, value = line.split(None, 2)
            expected[key] = {"true": True, "false": False}.get(value, json.loads(value))
    assert published == expected and "stop" not in published


def test_memory_decides_for_a_new_install():
    assert bootstrap.choose_brain(39.7, set())[0] == "35b"
    key, reason = bootstrap.choose_brain(15.8, set())
    assert key == "4b" and "16 GB" in reason and "HAYAT_BRAIN=35b" in reason
    key, reason = bootstrap.choose_brain(24.8, set())                      # got the 4B brain until 1.6.0
    assert key == "35b-small" and "25 GB" in reason and "HAYAT_BRAIN=35b" in reason
    assert bootstrap.choose_brain(None, set())[0] == "4b"  # unknown memory: the safe start


def test_the_owner_can_override_the_choice():
    assert bootstrap.choose_brain(8, set(), "35b") == ("35b", "you chose it (HAYAT_BRAIN=35b)")
    assert bootstrap.choose_brain(64, set(), "35B-Qwen3.6", (0, 40, 21))[0] == "35b-qwen3.6"
    assert bootstrap.choose_brain(64, set(), "4B")[0] == "4b"
    assert bootstrap.choose_brain(64, set(), "huge")[0] == "35b"  # an unknown value is ignored


def test_the_small_brain_keeps_hayats_identity_and_changes_only_the_foundation(tmp_path, monkeypatch):
    source = tmp_path / "models/hayat/Modelfile"
    source.parent.mkdir(parents=True)
    source.write_text("# identity\nFROM qwen3.6-35b-a3b-uncensored:q4_k_m\nFROM projector.gguf\n"
                      'SYSTEM """You are HAYAT."""\nPARAMETER repeat_penalty 1.0\nPARAMETER min_p 0.05\nPARAMETER use_mmap true\n', encoding="utf-8")
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    assert bootstrap.brain_modelfile("35b-qwen3.6") == source
    small = bootstrap.brain_modelfile("4b").read_text(encoding="utf-8")
    assert small.count("FROM ") == 1 and "FROM hf.co/Mohsinkhanshaik/HAYAT-Open-4B:Q4_K_M" in small
    assert 'SYSTEM """You are HAYAT."""' in small and "PARAMETER use_mmap true" in small
    # how the full brain chooses its words was measured on it alone: the small one keeps what it had
    assert "repeat_penalty 1.1" in small and "repeat_penalty 1.0" not in small and "min_p" not in small


def test_the_full_brain_writes_without_a_repetition_penalty_in_every_recipe():
    """1.1 put letters of neighbouring scripts into Telugu words and slowed the writing down (2026-12-29); without a value Ollama takes 1.1 by itself."""
    recipes = [bootstrap.ROOT / "models/hayat/Modelfile", bootstrap.ROOT / "models/huggingface/hayat-qwen4-35b-a3b-abliterated/Modelfile",
               *(bootstrap.ROOT / "models/foundations").glob("qwen4-35b-a3b-abliterated*.Modelfile")]
    assert len(recipes) >= 6
    for recipe in recipes:
        chosen = [line for line in recipe.read_text(encoding="utf-8").splitlines() if line.startswith(("PARAMETER repeat_penalty", "PARAMETER min_p"))]
        assert sorted(chosen) == ["PARAMETER min_p 0.05", "PARAMETER repeat_penalty 1.0"], recipe


def test_the_real_modelfile_builds_on_the_configured_foundation():
    import yaml

    lines = (bootstrap.ROOT / "models/hayat/Modelfile").read_text(encoding="utf-8").splitlines()
    models = yaml.safe_load((bootstrap.ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    assert [line for line in lines if line.startswith("FROM ")] == [f"FROM {models['identity_model']['base_model']}"]


def test_a_fresh_install_builds_on_the_package_it_pulled(tmp_path, monkeypatch):
    # The owner's foundation (Qwen4 since 2026-12-05) is the published full brain, so a Qwen4 install uses the
    # repository's Modelfile as it is; a Qwen3.6 install (an older Ollama) builds the same identity on what it pulled.
    source = tmp_path / "models/hayat/Modelfile"
    source.parent.mkdir(parents=True)
    source.write_text('# identity\nFROM qwen4-35b-a3b-abliterated:ud-q4_k_xl\nSYSTEM """You are HAYAT."""\n',
                      encoding="utf-8")
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    assert bootstrap.brain_modelfile("35b") == source
    built = bootstrap.brain_modelfile("35b-qwen3.6").read_text(encoding="utf-8")
    assert f"FROM {bootstrap.BRAINS['35b-qwen3.6']['base']}" in built and built.count("FROM ") == 1
    assert 'SYSTEM """You are HAYAT."""' in built


def test_installed_models_reads_ollama_list(monkeypatch):
    listing = ("NAME                                   ID      SIZE   MODIFIED\n"
               "hayat:latest                           abc     21 GB  1 day ago\n"
               "qwen3.6-35b-a3b-uncensored:q4_k_m      def     21 GB  1 day ago\n")
    monkeypatch.setattr(bootstrap.subprocess, "run", lambda *a, **k: type("Done", (), {"stdout": listing})())
    names = bootstrap.installed_models()
    assert {"hayat:latest", "hayat", "qwen3.6-35b-a3b-uncensored:q4_k_m"} <= names


def test_memory_is_read_on_this_machine():
    ram = bootstrap.total_ram_gib()
    assert ram is None or 1 < ram < 4096
