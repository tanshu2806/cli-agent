"""CLI agent with read_file, list_dir, write_file, edit_file and run_command tools."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # reads the .env file

PROVIDERS = {
    "openai": {"base_url": None, "key": "OPENAI_API_KEY", "model": "OPENAI_MODEL"},
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key": "GEMINI_API_KEY",
        "model": "GEMINI_MODEL",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "key": "DEEPSEEK_API_KEY",
        "model": "DEEPSEEK_MODEL",
    },
}

SYSTEM_PROMPT = """You are a coding agent working in the user's project folder.
- Use list_dir and read_file to look before you answer or change anything.
- Use edit_file for small changes and write_file for new files.
- After changing code, run it and fix any errors.
- If the user denies an action, do not retry it. Ask what they want.
- Never claim something works unless you ran it.
- Keep answers short."""
ROOT = Path.cwd().resolve()
MAX_STEPS = 10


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
        elif name == "run_command":
            return run_command(args["command"])
        return f"Error: unknown tool {name}"
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        return f"Error: bad arguments ({e})"


# ---------- agent loop ----------
def stream_reply(client, model, messages):
    """Print the reply as it arrives and rebuild the full assistant message."""
    text, reasoning = "", ""
    calls, by_index = [], {}
    stream = client.chat.completions.create(
        model=model, messages=messages, tools=TOOLS, stream=True
    )

    for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        # DeepSeek thinking models send this and expect it back
        reasoning += getattr(delta, "reasoning_content", None) or ""

        if delta.content:
            if not text:
                print("\nai> ", end="")
            print(delta.content, end="", flush=True)
            text += delta.content

        # tool calls arrive in pieces, so join them
        for piece in delta.tool_calls or []:
            data = piece.model_dump(exclude_none=True)
            index = data.pop("index", None)
            function = data.pop("function", {})
            call = by_index.get(index)
            if call is None or (
                data.get("id") and call.get("id") not in (None, data["id"])
            ):
                call = {"type": "function", "function": {"name": "", "arguments": ""}}
                calls.append(call)
                by_index[index] = call
            call.update(data)  # keeps id and any provider-specific fields
            if function.get("name"):
                call["function"]["name"] = function["name"]
            call["function"]["arguments"] += function.get("arguments") or ""

    if text:
        print()
    message = {"role": "assistant", "content": text}
    if reasoning:
        message["reasoning_content"] = reasoning
    if calls:
        message["tool_calls"] = calls
    return message


def agent_turn(client, model, messages):
    """Call the model repeatedly until it stops asking for tools."""
    for _ in range(MAX_STEPS):
        message = stream_reply(client, model, messages)
        messages.append(message)
        if "tool_calls" not in message:
            return
        for call in message["tool_calls"]:
            name = call["function"]["name"]
            print(f"  [tool] {name}")
            result = run_tool(name, call["function"]["arguments"])
            messages.append(
                {"role": "tool", "tool_call_id": call["id"], "content": result}
            )
    print("Stopped: step limit reached.")


def main():
    parser = argparse.ArgumentParser(description="My CLI agent")
    parser.add_argument("--provider", choices=PROVIDERS, default="gemini")
    parser.add_argument("--list-models", action="store_true")
    args = parser.parse_args()

    cfg = PROVIDERS[args.provider]
    api_key = os.getenv(cfg["key"])
    if not api_key:
        sys.exit(f"Add {cfg['key']} to your .env file")

    client = OpenAI(
        api_key=api_key, base_url=cfg["base_url"], timeout=120, max_retries=1
    )

    if args.list_models:
        for m in client.models.list():
            print(m.id)
        return

    model = os.getenv(cfg["model"])
    if not model:
        sys.exit(f"Add {cfg['model']} to .env (see --list-models)")

    system = SYSTEM_PROMPT
    notes = ROOT / "AGENT.md"
    if notes.is_file():
        system += "\n\nProject instructions:\n" + notes.read_text(encoding="utf-8")

    messages = [{"role": "system", "content": system}]
    print(f"Chatting with {args.provider} ({model}). Type 'exit' to quit.")

    while True:
        try:
            user = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if user.lower() in ("exit", "quit"):
            break
        if not user:
            continue
        if user == "/clear":
            del messages[1:]  # keep the system prompt
            print("History cleared.")
            continue

        checkpoint = len(messages)
        messages.append({"role": "user", "content": user})
        try:
            agent_turn(client, model, messages)
        except KeyboardInterrupt:
            print("\nCancelled.")
            del messages[checkpoint:]
            continue
        except Exception as e:  # also covers a dropped stream
            print(f"Error: {e}")
            del messages[checkpoint:]  # undo the failed turn
            continue


if __name__ == "__main__":
    main()
