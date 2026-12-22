# Pravah 🎙️🌊

**Pravah** (प्रवाह, *"flow"*) is a real-time **personal voice assistant** that remembers you, recognises your voice, and does things for you. You talk to it in English, Hindi or Hinglish. It keeps your notes in **Notion**, remembers facts about you across sessions, and keeps your private data away from anyone else who talks to it.

It runs on **LiveKit Agents** and the **Model Context Protocol (MCP)**, with its own Notion MCP server, on-device **speaker verification**, and a **React + three.js** web client whose 3D water sphere moves with the voice.

> **Live demo:** _link coming soon_ (passcode protected, 5-minute calls)

---

## ✨ What it can do

| You say… | What happens |
|---|---|
| "Note this: buy milk and call the plumber" | Creates a note in your Notion |
| "Add eggs to my shopping note" / "Plumber's done, remove it" | Appends to a note, or removes one line from it |
| "What notes do I have?" / "Read my to-do note" | Finds and reads notes back to you |
| "Delete my to-do note" → "yes" | Deletes only after you confirm (goes to Notion's trash) |
| "Remember that I'm vegetarian" / "Forget that" | Saves or removes a long-term memory (Mem0) |
| "What's my name?" (next week) | Recalls what it learned about you in earlier sessions |
| A friend talks to it | Recognised as a **guest**: no access to your memories, notes or past conversation |
| "अच्छा, एक joke सुनाओ" | Understands and replies in Hindi or Hinglish |
| "Open YouTube and play Kesariya" *(optional)* | Drives a real browser through Playwright MCP |

**It explains its own failures.** If the LLM, speech recognition, TTS or a tool fails, Pravah says what went wrong ("my language model hit its rate limit") instead of going silent.

---

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser (React + three.js)"]
        UI["Water-sphere UI<br/>transcript · chat · mic picker"]
    end

    subgraph Token["Token service"]
        TS["Vercel function / FastAPI<br/>passcode · rate limit · 15-min token"]
    end

    subgraph LK["LiveKit Cloud (WebRTC)"]
        Room(("Room"))
    end

    subgraph Agent["Pravah agent (Python, Docker)"]
        VAD["Silero VAD +<br/>turn detector"] --> STT["STT<br/>Deepgram nova-3 (multi)"]
        STT --> LLM["LLM<br/>Groq / Cerebras / Gemini / Claude"]
        LLM --> TTS["TTS<br/>Sarvam Bulbul v3<br/>↳ Deepgram fallback"]
        VID["Voice ID<br/>SpeechBrain ECAPA"] --> GATE{"Owner<br/>or guest?"}
        GATE --> LLM
        MEM[("Mem0<br/>long-term memory")] <--> LLM
        LLM <--> MCP["MCP tools"]
        MCP --> NOTION["Own Notion MCP server<br/>(7 tools, stdio)"]
        MCP -.optional.-> PW["Playwright MCP<br/>(browser)"]
        LLM --> MET["metrics → CSV<br/>TTFT · e2e latency"]
    end

    UI -- "1. POST /api/token" --> TS
    TS -- "token + agent dispatch" --> UI
    UI <-- "2. audio · text · attributes" --> Room
    Room <--> Agent
```

**How one turn flows.** The browser streams your microphone to a LiveKit room. The agent detects the end of your turn, transcribes it, and in parallel embeds the same audio to check *who* is speaking. The LLM gets the transcript, your memories (owner only) and the tools you're allowed to use, and its reply streams sentence by sentence into TTS, so speech starts before the whole answer is written. The agent publishes its state, the speaker (owner/guest) and the measured latency as participant attributes, which the UI shows live.

### Design decisions

- **Swappable providers.** STT, LLM and TTS are picked by environment variables (`src/providers.py`), with no code changes. A `FallbackAdapter` switches TTS to Deepgram if Sarvam fails.
- **Tools over MCP.** The agent is an MCP *client*, so new abilities plug in as MCP servers without touching the voice loop.
- **Privacy is enforced in code, not only in the prompt.** A custom `llm_node` hides the owner's chat history from guests and removes the Notion tools from the tool list, so the LLM can't leak what it never sees.
- **Context trimming.** Old tool outputs (for example large browser snapshots) are shrunk before each LLM call, which keeps tokens and latency down.
- **Memory without per-turn latency.** Each person's Mem0 profile loads once per session into a cache, and new facts are written through in the background.
- **Explicit agent dispatch.** The token asks LiveKit for a named agent (`pravah` in the cloud, `pravah-dev` on a laptop), so calls never land on the wrong worker.

---

## 🧠 Speaker verification (`src/voice_id.py`)

Pravah knows the difference between its owner and everyone else.

- The audio of each turn is tapped from the STT stream, gated by loudness, and capped at 8 s.
- A **SpeechBrain ECAPA-TDNN** model turns it into a 192-dimensional voice embedding, in a worker thread so the voice loop never blocks.
- The embedding is compared by cosine similarity with enrolled voiceprints. In testing, the owner scored **0.45–0.75** and other voices **0.09–0.40**, with the threshold at 0.45.
- Unknown speakers get **no memories, no notes tools and no owner history**.
- Voiceprints are biometric data: they are created only with consent (`scripts/enroll_voice.py`), stored locally in `voiceprints/`, and never committed.

---

## 🧩 The Notion MCP server (`src/notion_mcp.py`)

A small MCP server written with the official MCP Python SDK, with **7 task-shaped tools**: `save_note`, `add_to_note`, `rename_note`, `remove_from_note`, `delete_note`, `find_notes`, `read_note`.

Why build one instead of using Notion's own server?
- **Token-efficient.** 7 small tools instead of about 22 raw-API tools, whose descriptions would be sent on every LLM turn.
- **Least privilege.** The integration sees only one shared page ("Pravah Notes"), and results are filtered to its children.
- **Safe destructive actions.** `remove_from_note` refuses ambiguous matches. `delete_note` is two-step (find, ask, then delete with `confirmed=true`) and uses Notion's trash.
- **Readable errors.** Expected failures are raised as `ToolError`, so the agent can say what happened.
- **Reusable.** It works with any MCP client (Claude Desktop, Cursor…), not just Pravah.

---

## 🌊 Web client (`web/`)

A custom React + TypeScript app (Vite), built on the LiveKit client SDK, with no UI template.

- **Audio-reactive water sphere** (vanilla three.js): a transparent, noise-displaced sphere whose tides follow four frequency bands of the agent's voice and whose ripples follow your microphone. Droplets splash on spoken syllables.
- **Deep-sea video background**, rendered as the scene background so the water refracts it.
- **Soap-bubble controls:** mic toggle, microphone picker, text chat, end call, deep/shallow theme.
- **Live transcript** from LiveKit text streams, plus chips for connection, **owner/guest voice** and **end-to-end latency**.

---

## 📊 Measured, not guessed

Every turn logs transcription delay, end-of-turn delay, LLM time to first token, TTS time to first byte and end-to-end latency to `metrics/turns.csv`, tagged with the providers in use. Usage per session goes to `metrics/sessions.csv`. Provider choices were made from these numbers and the benchmarks in `benchmarks/`:

| Measurement | Result |
|---|---|
| LLM time to first token (Groq `qwen/qwen3.8-27b`) | **0.22 s** (gpt-oss-120b: 0.70 s) |
| TTS time to first byte (Sarvam Bulbul v3) | **0.2–0.3 s** |
| End-to-end, end of speech → first audio | **about 1 s** in the web client |

---

## 🛠️ Tech stack

| Layer | Choice | Why |
|---|---|---|
| Real-time voice | LiveKit Agents 1.8 (Python) | Turn detection, interruptions, preemptive generation, WebRTC |
| Speech-to-text | Deepgram nova-3 (`multi`) | Fast streaming, handles Hindi–English code-switching |
| LLM | Groq / Cerebras (Qwen3, gpt-oss), Gemini or Claude | Sub-second first token and reliable tool calling; switchable by env var |
| Text-to-speech | Sarvam Bulbul v3, Deepgram Aura fallback | Natural Indian English and Hindi voices, low first-byte latency |
| Memory | Mem0 (bring your own LLM key) | Extracts and recalls facts per person |
| Speaker ID | SpeechBrain ECAPA-TDNN | Accurate, runs on CPU, no cloud upload of voice data |
| Tools | MCP: own Notion server, Playwright MCP | Standard protocol, pluggable and reusable |
| Web client | React 19, TypeScript, Vite, three.js, LiveKit components | Custom 3D UI with no framework overhead |
| Token service | FastAPI (local), Vercel function (demo) | API secret never reaches the browser |
| Deployment | Docker on LiveKit Cloud, Vercel | Agent and UI scale separately |
| Quality | Ruff lint and format in GitHub Actions | Every PR must be green |

---

## 🚀 Run it yourself

Pravah is **self-hosted, bring your own keys**: you run it with your own API keys, and your keys, memories and voiceprints stay with you.

**You need:** Python 3.11+, [uv](https://docs.astral.sh/uv/), Node.js 20+, and keys for LiveKit, Deepgram, an LLM provider (Groq or Cerebras) and Sarvam. Mem0 and Notion are optional.

### 1. Agent

```bash
uv sync
cp .env.example .env.local          # then fill in your keys (below)
uv run python src/agent.py download-files
uv run src/agent.py console         # talk in the terminal (use earphones)
```

### 2. Enroll your voice (optional)

```bash
uv run python scripts/enroll_voice.py --name owner   # must match PRAVAH_OWNER_ID
```
Then set `PRAVAH_VOICE=on`.

### 3. Web client

```bash
cd web && npm install && npm run build && cd ..
uv run src/agent.py dev             # terminal 1: the agent
uv run src/web_server.py            # terminal 2: token server + UI → http://localhost:8000
```
For UI work, run `npm run dev` in `web/` as well and open http://localhost:5173. The background video isn't in the repo (stock licence): put any MP4 at `web/public/media/deep-sea.mp4`, or the UI falls back to a plain deep-blue background.

### Configuration (`.env.local`)

```ini
# LiveKit
LIVEKIT_URL=wss://<your-project>.livekit.cloud
LIVEKIT_API_KEY=...
LIVEKIT_API_SECRET=...
PRAVAH_AGENT_NAME=pravah-dev        # use a different name from the cloud agent

# Providers
PRAVAH_STT=deepgram
PRAVAH_LLM=groq                     # groq | cerebras | google | anthropic
PRAVAH_LLM_MODEL=qwen/qwen3.8-27b
PRAVAH_TTS=sarvam
PRAVAH_TTS_VOICE=priya
PRAVAH_TTS_LANGUAGE=hi-IN
PRAVAH_TTS_FALLBACK=deepgram
DEEPGRAM_API_KEY=...
GROQ_API_KEY=...
SARVAM_API_KEY=...

# Memory (optional)
MEM0_API_KEY=...

# Voice ID (optional)
PRAVAH_VOICE=on
PRAVAH_OWNER_ID=owner
PRAVAH_VOICE_THRESHOLD=0.45

# Notes (optional)
PRAVAH_NOTES=on
NOTION_TOKEN=ntn_...
NOTION_NOTES_PAGE_ID=...            # 32-char id of the page shared with the integration

# Browser (optional, uses many tokens per turn)
PRAVAH_BROWSER=off
```

**Notion setup:** create an *internal* integration at notion.so/profile/integrations, create a page called **Pravah Notes**, and share it with the integration (`•••` → Connections).

**Browser (optional):** start Playwright MCP in another terminal, then set `PRAVAH_BROWSER=on`:
```bash
npx -y @playwright/mcp@latest --browser msedge --port 8931 --isolated
```

---

## ☁️ Public demo deployment

- **Agent → LiveKit Cloud.** The `Dockerfile` builds a CPU-only image (the ECAPA model is baked in at build time). Deploy with `lk agent create --secrets-file .env.cloud`, then `lk agent deploy` for updates.
- **UI and token → Vercel.** `web/api/token.ts` checks the passcode in constant time, rate-limits by IP, and issues a 15-minute token that dispatches the `pravah` agent.
- **Demo guard rails:** `PRAVAH_DEMO_PASSCODE`, `PRAVAH_MAX_CALL_MIN` (the agent says goodbye and closes the room), and guests never get the Notion tools.

---

## 🔒 Privacy and security

- API keys live only in `.env.local` (gitignored) or the hosting provider's secret store.
- The browser never sees the LiveKit secret; it receives a short-lived, single-room token.
- Voiceprints, metrics and model files are gitignored, and voice enrollment needs consent.
- Guests are isolated in code: no owner history, no memories, no notes tools.

---

## 📁 Project structure

```text
src/
  agent.py          # voice pipeline, guest isolation, context trimming, spoken errors, UI attributes
  providers.py      # env-driven STT / LLM / TTS factory with TTS failover
  memory.py         # Mem0 long-term memory with a per-session profile cache
  voice_id.py       # ECAPA speaker verification
  notion_mcp.py     # Pravah's own Notion MCP server
  prompts.py        # instructions and per-feature playbooks
  metrics_log.py    # per-turn latency and usage → CSV
  web_server.py     # local token server, serves the built UI
scripts/
  enroll_voice.py   # create, list or delete voiceprints
web/
  src/water/        # three.js water sphere, droplets, noise
  src/components/   # top bar, transcript, controls, mic picker
  api/token.ts      # Vercel token function (demo)
benchmarks/         # LLM latency and tool-calling benchmarks
tests/              # agent tests
Dockerfile          # LiveKit Cloud image
```

---

## 🙏 Credits

Pravah started from LiveKit's [agent-starter-python](https://github.com/livekit-examples/agent-starter-python) template (MIT). The template scaffolding was removed; the assistant, MCP server, speaker verification and web client are my own work.
