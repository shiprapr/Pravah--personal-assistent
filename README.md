# Pravah 🎙️

**Pravah** (प्रवाह, *"flow"*) is a real-time **personal voice assistant** that *does things* for you. It understands English, Hindi and Hinglish, keeps your notes in **Notion**, can drive a **web browser**, and tells you in plain words what went wrong when something fails.

It's built on **LiveKit Agents** and the **Model Context Protocol (MCP)**. That includes a Notion MCP server I wrote myself, which any MCP client (Pravah, Claude Desktop, Cursor…) can use.

---

## ✨ What it can do

| Say something like… | What happens |
|---|---|
| "Note this: buy milk and call the plumber" | Creates a note in your Notion |
| "Add eggs to my shopping note" | Appends to an existing note |
| "Plumber's done, remove it" | Removes that one line from the note |
| "Rename my shopping note to weekly groceries" | Renames the note |
| "What notes do I have?" / "Read my to-do note" | Finds and reads notes back to you |
| "Delete my to-do note" → "yes" | Deletes it only after you confirm (it goes to Notion's trash) |
| "अच्छा, एक joke सुनाओ" | Understands and replies in Hindi/Hinglish |
| "Open YouTube and play Kesariya" *(optional)* | Drives a real browser through Playwright MCP |

**It behaves well when things go wrong.** If the LLM, speech recognition or a tool fails, Pravah *says* what failed ("my language model hit its rate limit, give me a minute") instead of going silent.

---

## 🏗️ Architecture

```text
 Mic ──► VAD (Silero) ──► STT (Deepgram nova-3, multilingual)
                                   │
                         Turn detector (LiveKit)
                                   │
                                   ▼
                    LLM (Groq · Qwen3 / gpt-oss)  ◄──► MCP tools
                                   │                   ├─ Notion notes  (own server, stdio)
                                   ▼                   └─ Browser       (Playwright MCP, HTTP, optional)
 Speaker ◄── TTS (Cartesia) ◄──────┘
                                   │
                          Metrics logger ──► metrics/*.csv
```

- **Voice pipeline:** LiveKit Agents handles audio, voice activity detection, end-of-turn detection, interruptions and preemptive generation.
- **Tools over MCP:** the agent is an MCP *client*. Tools come from MCP *servers*, so new abilities plug in without touching the agent loop.
- **Swappable providers:** STT, LLM and TTS are chosen through environment variables (`src/providers.py`), with no code changes.
- **Context trimming:** a custom `llm_node` shrinks old tool outputs (for example large browser snapshots) before each LLM call, which keeps token usage and latency down.

---

## 🧩 The Notion MCP server (`src/notion_mcp.py`)

This is a small MCP server written with the official MCP Python SDK. It has **7 task-shaped tools**: `save_note`, `add_to_note`, `rename_note`, `remove_from_note`, `delete_note`, `find_notes`, `read_note`.

Why build one instead of using Notion's own server?
- **Token-efficient.** About 7 small tools, compared with 22 tools shaped like the raw API. Tool descriptions are sent on every LLM turn.
- **Least privilege.** The integration can only see one shared page ("Pravah Notes"), and results are filtered to its children.
- **Safe destructive actions.** `remove_from_note` refuses ambiguous matches. `delete_note` is two-step (find, ask the user, then delete with `confirmed=true`), and deleted notes go to Notion's trash, recoverable for 30 days.
- **Readable errors.** Expected failures are raised as `ToolError`, so the agent can explain them.
- **Reusable.** It works with any MCP client, not just Pravah.

---

## 📊 Measured, not guessed

Every turn logs latency metrics to `metrics/turns.csv`: transcription delay, end-of-turn delay, LLM time to first token, TTS time to first byte, and end-to-end latency, each tagged with the providers in use. Token and character usage per session goes to `metrics/sessions.csv`.

LLM choice was made by benchmarking time to first token and tool calling (`benchmarks/`):

| Model (Groq) | Time to first token | Tool calls |
|---|---|---|
| `qwen/qwen3.8-27b` | **0.22 s** | ✅ |
| `openai/gpt-oss-120b` | 0.70 s | ✅ |
| `openai/gpt-oss-20b` | 0.87 s | ✅ |

Typical end-to-end voice latency in testing: about **1.2–1.9 s** from when you stop speaking to when Pravah starts replying.

---

## 🛠️ Tech stack and why

| Layer | Choice | Why |
|---|---|---|
| Real-time voice | LiveKit Agents (Python) | Production-grade turn detection, interruptions, plugins |
| Speech-to-text | Deepgram nova-3 (`multi`) | Fast streaming, handles Hindi–English code-switching |
| LLM | Groq: Qwen3 27B (primary), gpt-oss-120b (backup) | Sub-second time to first token, reliable tool calling |
| Text-to-speech | Cartesia | Low time to first byte, natural voice, Hindi support |
| Tools | MCP (own Notion server, Playwright MCP) | Standard protocol, so abilities are pluggable and reusable |
| Notes backend | Notion REST API (`httpx`) | Where my notes already live |
| Quality | Ruff (lint and format) in GitHub Actions | Every PR must be green |

---

## 🚀 Getting started

**Prerequisites:** Python 3.11+, [uv](https://docs.astral.sh/uv/), the [LiveKit CLI](https://docs.livekit.io/home/cli/), Node.js (only for the browser), and API keys for LiveKit, Deepgram, Groq and Cartesia. Notion is optional.

```bash
uv sync
cp .env.example .env.local        # fill in your keys (see below)
uv run python src/agent.py download-files
uv run python src/agent.py console   # talk to Pravah in your terminal (use earphones)
```

### Configuration (`.env.local`)

```ini
# LiveKit
LIVEKIT_URL=...
LIVEKIT_API_KEY=...
LIVEKIT_API_SECRET=...

# Providers
PRAVAH_STT=deepgram          # deepgram | cartesia
PRAVAH_LLM=groq              # groq | google | anthropic | cerebras
PRAVAH_LLM_MODEL=qwen/qwen3.8-27b
PRAVAH_TTS=cartesia
PRAVAH_TTS_LANGUAGE=en       # en | hi
DEEPGRAM_API_KEY=...
GROQ_API_KEY=...
CARTESIA_API_KEY=...

# Features
PRAVAH_NOTES=on              # Notion notes
NOTION_TOKEN=ntn_...         # internal integration secret
NOTION_NOTES_PAGE_ID=...     # 32-char id of the page shared with the integration
PRAVAH_BROWSER=off           # on = Playwright browser (needs the server below)
```

**Notion setup:** create an *internal* integration at notion.so/profile/integrations, create a page called **Pravah Notes**, and share it with the integration (`•••` → Connections).

**Browser (optional):** start the Playwright MCP server in a second terminal, then set `PRAVAH_BROWSER=on`:
```bash
npx -y @playwright/mcp@latest --browser msedge --port 8931 --isolated
```
The browser tools add thousands of tokens per turn, so free-tier LLM rate limits run out quickly.

---

## 📁 Project structure

```text
src/
  agent.py         # voice pipeline, tools wiring, context trimming, spoken errors
  prompts.py       # instructions + per-feature playbooks (notes, browser)
  providers.py     # env-driven STT / LLM / TTS factory
  metrics_log.py   # per-turn latency + usage → CSV
  notion_mcp.py    # Pravah's own Notion MCP server
benchmarks/        # LLM latency & tool-calling benchmarks
.github/workflows/ # Ruff lint + format checks
```

---

## 🧠 Engineering highlights

- **Token budget as a design constraint.** Browser accessibility snapshots blew past rate limits, so I added context trimming in `llm_node`, a feature flag for heavy toolsets, and task-shaped MCP tools.
- **Diagnosing from evidence.** A "tool called with tool_choice=none" error was traced from request *size* (about 900 tokens meant no tools were attached) to a disconnected MCP server and a prompt that still described tools.
- **Voice-specific bugs.** Self-interruption from speaker echo, endpointing tuned for Hindi, and a tool-step budget (`max_tool_steps`) for multi-step browser tasks.
- **Errors users can act on.** The exception chain is mapped to a spoken explanation (rate limit, bad key, missing tool, timeout).

---

## 🗺️ Roadmap

- [x] Real-time voice pipeline with swappable providers and latency metrics
- [x] Browser control via Playwright MCP (behind a flag)
- [x] Notion notes via my own MCP server
- [ ] **Long-term memory** with Mem0: remember preferences and facts across sessions
- [ ] Provider failover (`FallbackAdapter`) and evals in CI
- [ ] Speaker recognition: respond only to the owner's voice
- [ ] Automatic TTS language switching (English ↔ Hindi)

---

## 🙏 Credits

Pravah started from LiveKit's [agent-starter-python](https://github.com/livekit-examples/agent-starter-python) template (MIT). The template scaffolding was removed, and the assistant, tools and MCP server are my own work.
