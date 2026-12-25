# My CLI Agent

A small coding agent for the terminal, written in Python as a learning project. It works with OpenAI, Gemini and DeepSeek API keys.

## How it works

The model requests a tool, the program runs it (asking first when needed), and the result goes back to the model until it gives a final answer.

## Tools

| Tool | Action | Asks first |
|---|---|---|
| `read_file` | Read a file | No |
| `list_dir` | List a folder | No |
| `write_file` | Create or overwrite a file | Yes |
| `edit_file` | Replace one piece of text | Yes |
| `run_command` | Run a shell command | Yes |

## Setup

```bash
python -m venv venv
venv\Scripts\activate        # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in the folder you run the agent from:

```
GEMINI_API_KEY=your_key
GEMINI_MODEL=your_model_id
```

For other providers, use the `OPENAI_` or `DEEPSEEK_` prefix.

## Usage

```bash
python agent.py --list-models
python agent.py                      # Gemini by default
python agent.py --provider openai
```

Type `/clear` to reset the history and `exit` to quit. Requires Python 3.9 or newer.

## Safety limits

- File tools are limited to the folder you run the agent from.
- `run_command` is **not** sandboxed. Read every command before approving it.
- File contents and command output are sent to the model provider.