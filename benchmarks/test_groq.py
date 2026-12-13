"""Compare Groq models for Pravah: speed to first token, and whether tool calling works.

Needs GROQ_API_KEY in .env.local (free key at https://console.groq.com/keys).
Run from the project folder:  uv run python test_groq.py
"""

import json
import os
import time
import urllib.error
import urllib.request

from dotenv import load_dotenv

load_dotenv(".env.local")
KEY = os.environ["GROQ_API_KEY"]
BASE = "https://api.groq.com/openai/v1"
HEADERS = {
    "Authorization": f"Bearer {KEY}",
    "Content-Type": "application/json",
    # Groq's firewall rejects Python's default "Python-urllib" user agent with 403.
    "User-Agent": "pravah-model-test/1.0",
}

# One tool, shaped like a browser tool, to check the model calls it properly.
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "browser_navigate",
            "description": "Open a URL in the browser.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    }
]


def list_models() -> list[str]:
    req = urllib.request.Request(f"{BASE}/models", headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.load(r)["data"]
    except urllib.error.HTTPError as e:
        raise SystemExit(
            f"Listing models failed: {e.code} {e.read().decode()[:300]}"
        ) from None
    skip = ("whisper", "tts", "guard", "playai", "orpheus", "distil")
    return sorted(m["id"] for m in data if not any(s in m["id"] for s in skip))


def time_to_first_token(model: str) -> tuple[float, float, str]:
    """Stream a short reply; return (first-token seconds, total seconds, text)."""
    body = {
        "model": model,
        "stream": True,
        "messages": [{"role": "user", "content": "Say hi in three words."}],
    }
    req = urllib.request.Request(
        f"{BASE}/chat/completions", data=json.dumps(body).encode(), headers=HEADERS
    )
    start = time.time()
    first, text = None, ""
    with urllib.request.urlopen(req, timeout=30) as r:
        for raw in r:
            line = raw.decode().strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            delta = json.loads(line[5:])["choices"][0]["delta"].get("content") or ""
            if delta and first is None:
                first = time.time() - start
            text += delta
    return first or 0.0, time.time() - start, text.strip()


def calls_tool(model: str) -> str:
    body = {
        "model": model,
        "tools": TOOLS,
        "messages": [{"role": "user", "content": "Open youtube.com please."}],
    }
    req = urllib.request.Request(
        f"{BASE}/chat/completions", data=json.dumps(body).encode(), headers=HEADERS
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        msg = json.load(r)["choices"][0]["message"]
    calls = msg.get("tool_calls") or []
    if not calls:
        return "NO tool call"
    fn = calls[0]["function"]
    return f"yes: {fn['name']}({fn['arguments']})"


print(f"{'model':45} {'first token':>11} {'total':>7}  tool call")
for model in list_models():
    try:
        ttft, total, text = time_to_first_token(model)
        tool = calls_tool(model)
        print(f"{model:45} {ttft:10.2f}s {total:6.2f}s  {tool}   [{text[:30]!r}]")
    except urllib.error.HTTPError as e:
        print(f"{model:45} ERROR {e.code}: {e.read().decode()[:120]}")
    except Exception as e:
        print(f"{model:45} ERROR {type(e).__name__}: {str(e)[:120]}")
