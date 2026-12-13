# Step 1: Foundation

## Goal

At the end of this step:

- The repo holds only Pravah's code. The LiveKit template scaffolding is gone, and your voiceprints are no longer tracked by git.
- You run one command, Pravah greets you, and you can have a short spoken conversation with it in your terminal.

No tools, no memory yet. A clean, working voice loop is the base every later step plugs into.

---

## Theory

### 1. How a voice assistant hears and talks: the cascaded pipeline

A voice assistant is four models in a row, plus a referee:

| Part | Job | In Pravah |
|---|---|---|
| **VAD** (voice activity detection) | "Is someone speaking right now?" Cheap, runs on every audio frame. | Silero VAD, runs on your machine |
| **STT** (speech to text) | Turns your audio into words, streaming, while you speak | AssemblyAI via LiveKit Inference |
| **LLM** (large language model) | Reads the words plus its instructions and decides what to say (later: which tool to call) | GPT-4.1 mini via LiveKit Inference |
| **TTS** (text to speech) | Turns the reply into audio, streaming, so speech starts before the full reply is written | Fish Audio via LiveKit Inference |
| **Turn detector** (the referee) | "Has the user finished, or just paused to think?" | LiveKit's turn detector model |

The turn detector matters more than it looks. Silence alone is a bad signal: people pause mid-sentence ("open the... uh... Notion page"). A model that reads the words so far and predicts "sentence complete?" is what keeps the assistant from interrupting you or answering too late.

**Latency is the whole game.** Every part streams into the next, so you hear the first words of a reply roughly a second after you stop talking. That is why each part is chosen for speed, not only quality.

### 2. The alternative: speech-to-speech ("realtime") models

Models like OpenAI's realtime models take audio in and give audio out directly, skipping STT and TTS. They feel more natural and react faster, but you get less control: you cannot easily swap the voice, inspect the transcript between stages, or pick a cheaper brain. For an assistant whose main job is **calling tools reliably**, the cascaded pipeline is easier to debug and to reason about, so Pravah uses it. LiveKit lets you switch later by replacing the LLM with a realtime model, so this choice is not a trap.

### 3. LiveKit's model: rooms, participants, agents

LiveKit is real-time audio and video infrastructure (WebRTC). Its vocabulary:

- **Room**: a live call. You join it from a browser, phone or your terminal.
- **Participant**: anyone in the room. You are one, Pravah is another.
- **Agent server (worker)**: your Python program. It registers with LiveKit Cloud and waits.
- **Job / session**: when a room needs an agent, LiveKit hands a job to your worker, which runs `entrypoint()` for that room.

So Pravah is not "a script that records your mic". It is a participant in a call. That is why the same code later works from a phone or a web page without changes.

**Console mode** (`console`) is a shortcut for development: it wires your local microphone and speakers straight into the session, so you can talk to it in a terminal with no web page.

### 4. Why the repo had to be cleaned

The template ships with files for *its* workflow, not yours: instructions for AI coding editors (`.agents/`, `.claude/`, `.gemini/`, `AGENTS.md`), CI that checks the template itself, a task runner, and a duplicate dependency list. A reviewer reading your repo cannot tell which code is yours. After cleanup, every file is either your code, your docs, or standard project config.

The old `src/speakers.json` held voiceprints, numbers derived from people's voices. That is biometric data and should never sit in a public repo. The cleanup stops tracking it and `.gitignore` blocks it from coming back. **Note:** it is still in the repo's *history* on GitHub. If you want it gone completely, that needs a history rewrite later; ask and we will do it as its own step.

---

## Choices (and alternatives)

| Decision | Chosen | Why | Alternatives considered |
|---|---|---|---|
| Voice framework | **LiveKit Agents** | Already in your repo; handles WebRTC, turn detection, interruptions; built-in MCP support for Steps 3 and 4 | **Pipecat** (similar, open source, more DIY); **Vapi / Retell** (hosted, fast to start, less to learn and less to show) |
| Model provider | **LiveKit Inference** | One set of keys for STT, LLM and TTS; swap models by changing a string | Your own OpenAI / Deepgram / ElevenLabs keys through LiveKit plugins (more accounts to manage) |
| LLM | **GPT-4.1 mini** | Fast and cheap, and strong at *tool calling*, which Steps 2 to 4 depend on | Gemma 4 (what the template used; weaker at picking and filling tools), GPT-4.1 (smarter, slower, pricier), Claude or Gemini models |
| STT | AssemblyAI streaming | Good accuracy on accented English, built for agents | Deepgram, Speechmatics (what you used for diarization; back in a later step for speaker recognition) |
| TTS | Fish Audio | Natural voice, low latency | Cartesia, ElevenLabs |
| VAD | Silero | Tiny, local, free, the standard choice | WebRTC VAD (older, less accurate) |
| Package manager | **uv** | Fast, one lock file, already used by the template | pip + venv (slower, no lock by default), Poetry |

---

## Code walkthrough

Only two source files remain.

### `src/prompts.py`

All the words that shape Pravah's behaviour. Kept apart from code so you can tune the personality without touching the pipeline. Note the rules: no lists, markdown or emojis, because everything is spoken aloud; short replies, because long ones are tiring to listen to; and never invent facts about the user, which matters once memory arrives.

### `src/agent.py`

Read it top to bottom alongside this:

1. `load_dotenv(".env.local")` loads your LiveKit keys from a file git ignores.
2. The `*_MODEL` constants are the one place to swap models.
3. `class Pravah(Agent)` is the **brain**: instructions and LLM. Steps 2 to 5 add tools, MCP servers and memory here.
4. `prewarm()` loads the VAD once per worker process, so each new conversation starts quickly.
5. `entrypoint()` runs once per conversation. It builds the `AgentSession` (the **pipeline**: VAD, STT, TTS, turn detector), starts it with the Pravah agent in the room, and asks the LLM to greet you.
6. `cli.run_app(server)` gives you the `console`, `dev`, `start` and `download-files` commands.

The split between **Agent** (what to think) and **AgentSession** (how audio flows) is the key design idea: you will change the agent in every step and almost never the session.

### Other changes

- `pyproject.toml`: renamed the package to `pravah`, removed the template's Speechmatics and noise-cancellation dependencies, added the `mcp` extra we need in Step 3.
- `uv.lock`: regenerated to match.
- `.env.example`: lists every key Pravah will need (see below).
- `.gitignore`: also ignores `src/speakers.json`.
- `README.md`, `LICENSE`: describe Pravah and credit the template correctly.

---

## Run it (Windows, PowerShell, from `D:\livekit_agents\pravah_agent`)

### 1. Remove the template scaffolding

The new files are already in your folder. This script removes the old ones with `git rm`, so you can see exactly what goes:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\step1_cleanup.ps1
```

It prints each removed path and ends with `git status`. Nothing is committed.

### 2. Check your keys

Open `.env.local` (never share or commit it). Step 1 needs only these three, from LiveKit Cloud, under your project's **Settings → API keys**:

```text
LIVEKIT_URL=wss://<your-project>.livekit.cloud
LIVEKIT_API_KEY=...
LIVEKIT_API_SECRET=...
```

`MEM0_API_KEY` and `PRAVAH_USER_NAME` are for Step 5; leave them for now. Step 4 will add a Notion token.

### 3. Install and run

```powershell
uv sync
uv run python src/agent.py download-files
uv run python src/agent.py console
```

- `uv sync` creates `.venv` and installs exactly what `uv.lock` says.
- `download-files` fetches the VAD and turn detector model files once.
- `console` starts a conversation using your microphone and speakers. Press `Ctrl+C` to stop.

Always run from the repo root, because `.env.local` is found relative to where you run the command.

### 4. Commit when it works

```powershell
git add -A
git status          # read the list before committing
git commit -m "Step 1: clean template scaffolding, fresh voice skeleton, docs"
```

Do not push yet unless you want to; nothing here depends on GitHub.

---

## Checkpoint 1

You are done with Step 1 when all of these are true:

- [ ] `git status` after the cleanup shows the template files as deleted and `src/speakers.json` as untracked.
- [ ] `uv sync` finishes without errors.
- [ ] In `console`, Pravah greets you by itself as Pravah.
- [ ] You ask "what can you do?" and get a short spoken answer, with no lists read aloud.
- [ ] You interrupt it mid-sentence and it stops talking and listens.

### If something goes wrong

| Symptom | Likely cause |
|---|---|
| `401` / `unauthorized` / `invalid API key` | A typo in `.env.local`, or you ran the command from another folder |
| No sound or it never hears you | Windows picked the wrong mic or speaker; set the defaults in Sound settings and restart |
| `ModuleNotFoundError: prompts` | You ran `python agent.py` from inside `src`; run `uv run python src/agent.py console` from the root |
| Model files missing | Run `download-files` again |
| It answers in lists or long paragraphs | Tune `src/prompts.py`; this is normal prompt work |

**Paste the terminal output in the thread if anything fails**, and we fix it before Step 2.

---

## What you learned

- The cascaded voice pipeline (VAD, STT, LLM, TTS, turn detection) and why streaming makes it feel fast.
- LiveKit's room and agent model, and why Pravah is a call participant, not a mic script.
- Separating the agent (behaviour) from the session (audio plumbing).
- Keeping a repo honest: only your code, credited template, no biometric data.

**Next, Step 2:** your first tool. You will write a Python function, and Pravah will decide by itself when to call it. That is the core idea MCP builds on.
