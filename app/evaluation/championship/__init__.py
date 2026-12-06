"""HAYAT's intelligence championship: generated, verifiable, never-seen tasks for comparing brains and configurations.

``core`` holds tasks, splits, answer reading and the sealed holdout ledger; ``families`` the generators; ``sandbox``
runs model code against hidden tests; ``runner`` asks a model server; ``stats`` scores and compares.
"""
from app.evaluation.championship.core import FAMILIES, Task, generate, grade

__all__ = ["FAMILIES", "Task", "generate", "grade"]
