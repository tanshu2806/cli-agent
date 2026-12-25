"""CLI agent: terminal input and the agent loop."""

import argparse
import os
import sys

from dotenv import load_dotenv
from openai import OpenAI

from providers import PROVIDERS
from tools import ROOT, TOOLS, run_tool

load_dotenv()  # reads the .env file

SYSTEM_PROMPT = """You are a coding agent working in the user's project folder.
- Use list_dir and read_file to look before you answer or change anything.
- Use edit_file for small changes and write_file for new files.
- After changing code, run it and fix any errors.
- If the user denies an action, do not retry it. Ask what they want.
- Never claim something works unless you ran it.
- Keep answers short."""
MAX_STEPS = 10
MAX_TURNS = 6  # how many of your messages to remember


# ---------- agent loop ----------
def stream_reply(client, model, messages):
    """Print the reply as it arrives and rebuild the full assistant message."""
    text, reasoning = "", ""
    calls, by_index = [], {}
    usage = None
    stream = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=TOOLS,
        stream=True,
        stream_options={"include_usage": True},
    )

    for chunk in stream:
        usage = chunk.usage or usage  # keep the latest count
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
    return message, usage


def trim_history(messages):
    """Keep the system prompt and the last MAX_TURNS turns."""
    starts = [i for i, m in enumerate(messages) if m["role"] == "user"]
    if len(starts) > MAX_TURNS:
        del messages[1 : starts[-MAX_TURNS]]  # cut just before a user message


def agent_turn(client, model, messages):
    """Call the model repeatedly until it stops asking for tools."""
    tokens_in = tokens_out = 0
    for _ in range(MAX_STEPS):
        message, usage = stream_reply(client, model, messages)
        messages.append(message)
        if usage:
            tokens_in += usage.prompt_tokens or 0
            tokens_out += usage.completion_tokens or 0
        if "tool_calls" not in message:
            break
        for call in message["tool_calls"]:
            name = call["function"]["name"]
            print(f"  [tool] {name}")
            result = run_tool(name, call["function"]["arguments"])
            messages.append(
                {"role": "tool", "tool_call_id": call["id"], "content": result}
            )
    else:
        print("Stopped: step limit reached.")
    print(f"  [tokens] in: {tokens_in}, out: {tokens_out}")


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
        api_key=api_key, base_url=cfg["base_url"], timeout=60, max_retries=1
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

        trim_history(messages)


if __name__ == "__main__":
    main()
