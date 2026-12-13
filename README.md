# Pravah 🎙️🧠

**Pravah** (meaning *"flow"* in Sanskrit/Hindi) is a real-time, personalized AI voice assistant built with **LiveKit** and **Mem0**. Unlike stateless voice assistants, Pravah remembers facts, preferences, and context across conversations, allowing for natural, continuous, and deeply personalized interactions.

---

## ✨ Features

- **Real-Time Voice Interaction:** Ultra-low latency audio streaming, turn detection, and interruption handling powered by LiveKit Agents.
- **Long-Term Persistent Memory:** Integrated with **Mem0** to automatically extract, store, and retrieve user-specific details (preferences, past conversations, facts) across sessions.
- **Natural Conversation Flow:** Context-aware responses that adapt to your history without needing to repeat yourself.
- **Modular Architecture:** Easily swap out STT (Speech-to-Text), LLM, and TTS (Text-to-Speech) providers.

---

## 🛠️ Tech Stack

- **Voice & Real-Time Transport:** [LiveKit](https://livekit.io) / LiveKit Agents SDK
- **Memory Layer:** [Mem0](https://mem0.ai)
- **LLM / STT / TTS:** LiveKit Inference (Gemma 4 / AssemblyAI / Fish Audio), configurable in `.env.local`
- **Speaker recognition:** Speechmatics diarization
- **Language:** Python 3.10+

---

## 🏗️ How It Works

```text
User (Voice) ──► LiveKit Room ──► STT ──► Retrieve Memories (Mem0)
                                                 │
User (Audio) ◄── TTS ◄── LLM (Prompt + Context) ◄┘
                          │
                          └──► Extract & Save New Memories (Mem0)
```

1. **Listen:** LiveKit captures incoming audio and transcribes it via STT.
2. **Recall:** Before generating a response, Pravah queries **Mem0** using your `user_id` to fetch relevant memories.
3. **Respond:** The LLM generates a response enriched with your personal context and streams it back via TTS.
4. **Remember:** Conversation turns are asynchronously processed by Mem0 to update your long-term memory profile.

---

## 🚀 Getting Started

### Prerequisites

- Python 3.10 or higher
- A [LiveKit Cloud](https://livekit.io) account (or self-hosted LiveKit server)
- A [Mem0](https://mem0.ai) API key (or self-hosted Mem0 setup)
- [uv](https://docs.astral.sh/uv/) and the [LiveKit CLI](https://docs.livekit.io/home/cli/)

### Run it

```bash
uv sync
cp .env.example .env.local   # then fill in your keys
uv run python src/agent.py download-files
lk agent console              # talk to Pravah in your terminal
```

---

## 🙏 Credits

Pravah started from LiveKit's [agent-starter-python](https://github.com/livekit-examples/agent-starter-python) template (MIT). The memory, speaker naming and assistant logic are my own.
