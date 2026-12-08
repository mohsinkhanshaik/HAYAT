# Which HAYAT you have, and keeping it current

Every copy of HAYAT knows which release it is. The number lives in one place,
[app/version.py](../app/version.py), and the tests keep it equal to the newest entry of the published changelog and
the README's "New in" line, so a release cannot go out under an old number.

## See your version

```powershell
python run.py --version          # HAYAT 1.3.0 (commit 1a2b3c4d5e6f)
```

It answers before anything starts. In a chat, "what version are you?" or "are you up to date?" gets the same
answer, read from the code, never from the language model. HAYAT does not check online for newer releases by itself.

## Compare your copy with what is published

```powershell
python scripts/release_sync.py status            # reads GitHub's and Hugging Face's public APIs
python scripts/release_sync.py status --offline  # only what this copy knows
```

Each line is marked OK, NOTE or ACTION: your version and commit, the newest version in the changelog, and the
latest release on GitHub. When a newer release is out, it says how to update. Reading the two sites sends nothing
about you: they are public API requests.

## Update

```powershell
git pull
.\setup.ps1      # installs what the new version needs; keeps your data, settings and models
```

Setup keeps a GPU build of ONNX Runtime if you have one ([troubleshooting](troubleshooting.md)).

## For maintainers

A release is recorded after it has been checked: `python scripts/release_sync.py record --version X.Y.Z
--public-commit <sha> --huggingface <sha> --evidence evidence.json` adds it to the record of publications, kept in
the source repository. `status` then also reports whether GitHub's main branch is still the recorded commit,
naming every commit made on GitHub since (an edit in the web editor, a merged pull request). The next release is
built from the source repository and would undo those commits unless they are carried over first. It also checks
that the tag points at the recorded commit and that the Hugging Face mirror is at its recorded commit.
