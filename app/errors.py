"""Small error types shared across HAYAT (2026-12-19)."""
from __future__ import annotations


class NotFound(KeyError):
    """Something asked for by name or number that does not exist.

    A KeyError, so every caller that catches one still does. Its message reads as a sentence, where a plain
    KeyError quotes its argument ("KeyError: 'There is no job 1...'" in a tool's error), and the certificate and the
    local-tools test read it as an honest refusal rather than a crash."""

    def __str__(self) -> str:
        return str(self.args[0]) if self.args else "Not found."
