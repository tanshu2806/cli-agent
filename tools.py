"""Tool descriptions and the functions that run them."""

import json
import os
import subprocess
from pathlib import Path

from providers import PROVIDERS

ROOT = Path.cwd().resolve()


def tool(name, description, properties, required):
    """Build one tool description in the format the API expects."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    }


STRING = {"type": "string"}
TOOLS = [
    tool(
        "read_file",
        "Read a text file in the project folder.",
        {"path": STRING},
        ["path"],
    ),
    tool(
        "list_dir",
        "List a directory in the project folder (default '.').",
        {"path": STRING},
        [],
    ),
    tool(
        "write_file",
        "Create or overwrite a text file in the project folder.",
        {"path": STRING, "content": STRING},
        ["path", "content"],
    ),
    tool(
        "edit_file",
        "Replace one exact, unique piece of text in a file. Read the file first.",
        {"path": STRING, "old": STRING, "new": STRING},
        ["path", "old", "new"],
    ),
    tool(
        "search_files",
        "Find lines containing some text (ignores case) in project files.",
        {"query": STRING},
        ["query"],
    ),
    tool(
        "run_command",
        "Run a shell command from the project folder.",
        {"command": STRING},
        ["command"],
    ),
]


# ---------- tools ----------
def is_allowed(target):
    return target.is_relative_to(ROOT) and not target.name.lower().startswith(".env")


def read_file(path):
    target = (ROOT / path).resolve()
    if not is_allowed(target):
        return "Error: access denied"
    try:
        return target.read_text(encoding="utf-8")[:20000]
    except (OSError, UnicodeDecodeError) as e:
        return f"Error: {e}"


def list_dir(path="."):
    target = (ROOT / path).resolve()
    if not target.is_relative_to(ROOT):
        return "Error: access denied"
    if not target.is_dir():
        return f"Error: not a directory: {path}"
    try:
        entries = sorted(
            f"{p.name}/" if p.is_dir() else p.name for p in target.iterdir()
        )
    except OSError as e:
        return f"Error: {e}"
    return "\n".join(entries) if entries else "(empty directory)"


def write_file(path, content):
    target = (ROOT / path).resolve()
    if not is_allowed(target):
        return "Error: access denied"
    action = "OVERWRITE" if target.exists() else "CREATE"
    print(f"\n{action} {target}\n---\n{content}\n---")
    if input("Allow write? (y/n) ").strip().lower() != "y":
        return "User denied the write."
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    except OSError as e:
        return f"Error: {e}"
    return f"Wrote {len(content)} characters to {path}"


def edit_file(path, old, new):
    target = (ROOT / path).resolve()
    if not is_allowed(target):
        return "Error: access denied"
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return f"Error: {e}"
    count = text.count(old) if old else 0
    if count != 1:
        return f"Error: 'old' must match exactly once, found {count} matches"
    print(f"\nEDIT {target}\n--- remove\n{old}\n+++ add\n{new}")
    if input("Allow edit? (y/n) ").strip().lower() != "y":
        return "User denied the edit."
    try:
        target.write_text(text.replace(old, new), encoding="utf-8")
    except OSError as e:
        return f"Error: {e}"
    return f"Edited {path}"


SKIP_DIRS = {".git", "venv", ".venv", "__pycache__", "node_modules"}


def search_files(query):
    if not query:
        return "Error: empty query"
    matches = []
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]  # don't enter these
        for name in files:
            path = Path(folder) / name
            try:
                if not is_allowed(path.resolve()) or path.stat().st_size > 1_000_000:
                    continue
                lines = path.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                continue  # unreadable or binary file
            for number, line in enumerate(lines, 1):
                if query.lower() in line.lower():
                    matches.append(
                        f"{path.relative_to(ROOT)}:{number}: {line.strip()[:200]}"
                    )
                    if len(matches) == 50:
                        return "\n".join(matches) + "\n(first 50 matches only)"
    return "\n".join(matches) or "No matches found"


def run_command(command):
    print(f"\nRUN: {command}")
    if input("Allow command? (y/n) ").strip().lower() != "y":
        return "User denied the command."
    # don't hand your API keys to the command
    secrets = {cfg["key"] for cfg in PROVIDERS.values()}
    env = {k: v for k, v in os.environ.items() if k not in secrets}
    try:
        done = subprocess.run(
            command,
            shell=True,
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return "Error: command timed out after 60 seconds"
    output = (done.stdout + done.stderr)[-10000:]  # keep the end, where errors are
    print(output)
    return f"Exit code: {done.returncode}\n{output}"


def run_tool(name, arguments):
    try:
        args = json.loads(arguments or "{}")
        if name == "read_file":
            return read_file(args["path"])
        elif name == "list_dir":
            return list_dir(args.get("path", "."))
        elif name == "write_file":
            return write_file(args["path"], args["content"])
        elif name == "edit_file":
            return edit_file(args["path"], args["old"], args["new"])
        elif name == "search_files":
            return search_files(args["query"])
        elif name == "run_command":
            return run_command(args["command"])
        return f"Error: unknown tool {name}"
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        return f"Error: bad arguments ({e})"
