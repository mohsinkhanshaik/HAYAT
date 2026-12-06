from app.agent.verifier import Verifier
from app.tools.registry import ToolResult


def test_verifies_stdout_and_failure():
    verifier = Verifier()
    good = ToolResult("python", True, {"stdout": "Hello from my AI\n", "stderr": "", "exit_code": 0})
    assert verifier.check({"type": "stdout_contains", "value": "Hello from my AI"}, good).passed
    bad = ToolResult("python", True, {"stdout": "", "stderr": "boom", "exit_code": 1})
    assert not verifier.check({"type": "exit_code_zero"}, bad).passed


def test_missing_expected_values_fail_closed(tmp_path):
    verifier = Verifier()
    read = ToolResult("read_file", True, {"path": str(tmp_path / "missing.md"), "content": "anything"})
    assert not verifier.check({"type": "content_contains"}, read).passed
    assert not verifier.check({"type": "file_exists"}, read).passed
    assert not verifier.check({"type": "url_matches"}, ToolResult("browser", True, {"url": "https://example.com"})).passed


def test_file_exists_checks_the_file_the_tool_reports_writing(tmp_path):
    """The file tools resolve a relative path against their own root, which can differ from the project's.

    Live stress test 2026-11-15: a write that succeeded was judged missing (the checker looked under the project
    root), and the agent spent 274 s on retries and an invented script before reporting failure.
    """
    from app.agent.verifier import Verifier
    from app.tools.registry import ToolResult

    written = tmp_path / "data" / "artifacts" / "notes.txt"
    written.parent.mkdir(parents=True)
    written.write_text("alpha beta gamma", encoding="utf-8")
    result = ToolResult("write_file", True, {"path": str(written), "bytes": 16})
    check = Verifier().check({"type": "file_exists", "path": "data/artifacts/notes.txt"}, result)
    assert check.passed and check.evidence == str(written)
    # a reported path for a different file is not taken as proof
    other = ToolResult("write_file", True, {"path": str(tmp_path / "other.txt")})
    assert not Verifier().check({"type": "file_exists", "path": "data/artifacts/notes.txt"}, other).passed
