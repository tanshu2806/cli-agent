"""Step 1-2: terminal chat with memory + switchable LLM providers."""
import argparse
import os
import sys

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

load_dotenv()  # reads the .env file in the current folder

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

SYSTEM_PROMPT = "You are a helpful coding assistant running in a terminal."


def main():
    parser = argparse.ArgumentParser(description="My CLI agent")
    parser.add_argument("--provider", choices=PROVIDERS, default="gemini")
    parser.add_argument("--list-models", action="store_true")
    args = parser.parse_args()

    cfg = PROVIDERS[args.provider]
    api_key = os.getenv(cfg["key"])
    if not api_key:
        sys.exit(f"Add {cfg['key']} to your .env file")

    client = OpenAI(api_key=api_key, base_url=cfg["base_url"])

    if args.list_models:
        for m in client.models.list():
            print(m.id)
        return

    model = os.getenv(cfg["model"])
    if not model:
        sys.exit(f"Add {cfg['model']} to .env (see --list-models)")

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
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

        messages.append({"role": "user", "content": user})
        try:
            response = client.chat.completions.create(model=model, messages=messages)
        except OpenAIError as e:
            print(f"Error: {e}")
            messages.pop()  # drop the failed message
            continue

        reply = response.choices[0].message.content or ""
        messages.append({"role": "assistant", "content": reply})
        print(f"\nai> {reply}")


if __name__ == "__main__":
    main()