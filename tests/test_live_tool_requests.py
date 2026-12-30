"""Example messages for the tool chooser, written by HAYAT's own brain (started by scripts/make_tool_requests.py)."""
from __future__ import annotations

import os

import pytest

from tests.test_capabilities import runtime as runtime  # noqa: F401 (the fixture)

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1" or "HAYAT_REQUESTS_FOR" not in os.environ, reason="started by scripts/make_tool_requests.py")


def test_write_requests(runtime):  # noqa: F811
    from app.models.local import OllamaProvider
    from scripts.make_tool_requests import write

    names = [name for name in os.environ["HAYAT_REQUESTS_FOR"].split(",") if name]
    tools = {tool["name"]: tool for tool in runtime.registry.describe()}
    done = write(tools, names, OllamaProvider(os.environ["HAYAT_REQUESTS_URL"], os.environ["HAYAT_REQUESTS_MODEL"]))
    assert done or not names
