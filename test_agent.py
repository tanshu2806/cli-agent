"""Tests for the tools and history trimming. No API key needed."""

import pytest

import agent
import tools


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    """Give every test its own empty project folder."""
    root = tmp_path.resolve()
    monkeypatch.setattr(tools, "ROOT", root)
    return root


def answer(monkeypatch, reply):
    """Pretend the user typed `reply` at the y/n prompt."""
    monkeypatch.setattr("builtins.input", lambda prompt="": reply)


@pytest.mark.parametrize("path", ["../outside.txt", ".env"])
def test_read_is_blocked(path):
    assert tools.read_file(path) == "Error: access denied"


def test_list_dir(project):
    (project / "src").mkdir()
    (project / "a.py").write_text("x")
    assert tools.list_dir() == "a.py\nsrc/"


def test_write_denied(project, monkeypatch):
    answer(monkeypatch, "n")
    tools.write_file("a.txt", "hi")
    assert not (project / "a.txt").exists()


def test_write_allowed(project, monkeypatch):
    answer(monkeypatch, "y")
    tools.write_file("a.txt", "hi")
    assert (project / "a.txt").read_text() == "hi"


def test_edit_needs_unique_match(project):
    (project / "a.py").write_text("x = 1\ny = 1\n")
    assert "found 2" in tools.edit_file("a.py", "= 1", "= 2")


def test_search_skips_env(project):
    (project / "a.py").write_text("token here")
    (project / ".env").write_text("token secret")
    assert tools.search_files("token") == "a.py:1: token here"


def test_command_denied(monkeypatch):
    answer(monkeypatch, "n")
    assert tools.run_command("echo hi") == "User denied the command."


def test_bad_arguments():
    assert tools.run_tool("read_file", "{oops").startswith("Error: bad arguments")


def test_trim_history(monkeypatch):
    monkeypatch.setattr(agent, "MAX_TURNS", 2)
    messages = [{"role": "system"}]
    for _ in range(4):
        messages += [{"role": "user"}, {"role": "assistant"}]
    agent.trim_history(messages)
    assert [m["role"] for m in messages] == [
        "system",
        "user",
        "assistant",
        "user",
        "assistant",
    ]
