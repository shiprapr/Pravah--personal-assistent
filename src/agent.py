"""Pravah: a personal voice assistant. Entry point.

Run locally:  uv run src/agent.py console
"""

import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# adding browsing tools
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    ChatContext,
    ErrorEvent,
    JobContext,
    JobProcess,
    ModelSettings,  # add to imports
    RunContext,
    TurnHandlingOptions,
    cli,
    function_tool,
    inference,
    mcp,
    room_io,  # add to the existing import list
)
from livekit.plugins import ai_coustics, silero

from memory import Memory
from metrics_log import MetricsLogger
from prompts import (
    BROWSER_PLAYBOOK,
    GREETING,
    INSTRUCTIONS,
    MEMORY_PLAYBOOK,
    NO_TOOLS_NOTE,
    NOTES_PLAYBOOK,
)
from providers import describe, make_llm, make_stt, make_tts

load_dotenv(".env.local")

BROWSER_ON = os.getenv("PRAVAH_BROWSER", "off").strip().lower() == "on"

NOTES_ON = os.getenv("PRAVAH_NOTES", "on").strip().lower() == "on"
PROJECT_ROOT = Path(__file__).resolve().parent.parent

logger = logging.getLogger("pravah")
# logger.info("browser on: %s", BROWSER_ON)

MAX_OLD = 300  # characters kept from older tool results
MAX_LATEST = 40_000  # cap on the newest one (roughly 10k tokens)

NAMES = {"LLM": "language model", "STT": "speech recognition", "TTS": "voice"}


def explain_error(exc: BaseException, part: str) -> str:
    """Turn an exception chain into one short spoken sentence."""
    root = exc
    while root.__cause__ is not None:  # walk down to the root cause
        root = root.__cause__
    text = str(root).lower()
    status = getattr(root, "status_code", None)

    if status == 429 or "rate limit" in text:
        return (
            f"My {part} hit its rate limit. Please wait about a minute and ask again."
        )
    if status in (401, 403):
        return f"My {part} rejected my API key. Please check the key in the env file."
    if "tool choice is none" in text:
        if BROWSER_ON:
            return "I tried to use the browser, but my browser tools aren't connected. Is the Playwright server running?"
        return "I tried to use a tool, but browsing is switched off right now."
    if "timeout" in text or "timed out" in text:
        return f"My {part} took too long to answer. Please try again."
    if "connect" in text:
        return f"I can't reach my {part}. Please check the internet connection."
    return f"Something went wrong in my {part}: {str(root)[:120]}"


class Pravah(Agent):
    """The assistant's brain: which LLM, what instructions, which tools."""

    def __init__(self) -> None:
        self.memory = Memory()
        self.speaker_id = os.getenv(
            "PRAVAH_OWNER_ID", "owner"
        )  # 4b will set this per turn
        tools = []
        instructions = INSTRUCTIONS
        if BROWSER_ON:
            tools.append(
                mcp.MCPToolset(
                    id="playwright",
                    mcp_server=mcp.MCPServerHTTP(
                        "http://localhost:8931/mcp",
                        transport_type="streamable_http",
                        client_session_timeout_seconds=30,
                    ),
                )
            )
            instructions += "\n" + BROWSER_PLAYBOOK
        if NOTES_ON:
            tools.append(
                mcp.MCPToolset(
                    id="notion",
                    mcp_server=mcp.MCPServerStdio(
                        command=sys.executable,
                        args=["src/notion_mcp.py"],
                        cwd=PROJECT_ROOT,
                        client_session_timeout_seconds=20,
                    ),
                )
            )
            instructions += "\n" + NOTES_PLAYBOOK
        if not tools:
            instructions += "\n" + NO_TOOLS_NOTE
        instructions += "\n" + MEMORY_PLAYBOOK
        super().__init__(instructions=instructions, tools=tools)

    async def llm_node(
        self, chat_ctx: ChatContext, tools, model_settings: ModelSettings
    ):
        chat_ctx = chat_ctx.copy()
        outputs = [i for i in chat_ctx.items if i.type == "function_call_output"]
        for i, item in enumerate(outputs):
            limit = MAX_LATEST if i == len(outputs) - 1 else MAX_OLD
            if len(item.output) > limit:
                item.output = item.output[:limit] + " ...[trimmed]"
        async for chunk in Agent.default.llm_node(
            self, chat_ctx, tools, model_settings
        ):
            yield chunk

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        text = new_message.text_content or ""
        facts = await self.memory.recall(self.speaker_id, text)
        if facts:
            turn_ctx.add_message(
                role="assistant",
                content="What you remember about this person:\n- " + "\n- ".join(facts),
            )
        self.memory.remember_later(self.speaker_id, text)

    @function_tool
    async def what_do_you_remember(self, context: RunContext) -> str:
        """List everything you remember about the person speaking."""
        facts = await self.memory.everything(self.speaker_id)
        return "\n".join(facts) or "Nothing remembered yet."

    @function_tool
    async def forget_everything(
        self, context: RunContext, confirmed: bool = False
    ) -> str:
        """Erase all memories of the person speaking. Only when they explicitly ask."""
        if not confirmed:
            return (
                "Ask the user to confirm they want you to forget everything about them."
            )
        await self.memory.forget_all(self.speaker_id)
        return "All memories of this person were deleted."

    @function_tool
    async def forget_fact(
        self, context: RunContext, about: str, confirmed: bool = False
    ) -> str:
        """Forget ONE specific thing about the person (e.g. a secret), keeping all other memories.
        First call without confirmed to find it, ask the user, then call again with confirmed=true."""
        if not confirmed:
            matches = await self.memory.find(self.speaker_id, about)
            if not matches:
                return "Nothing like that is remembered."
            self._forget_candidate = matches[0]
            return f"Closest memory: '{matches[0]['memory']}'. Ask the user to confirm forgetting it."
        cand = getattr(self, "_forget_candidate", None)
        if cand is None:
            return "Call forget_fact without confirmed first."
        await self.memory.forget_one(cand["id"])
        self._forget_candidate = None
        return "Forgotten."

    @function_tool
    async def remember(self, context: RunContext, fact: str) -> str:
        """Save a personal fact about the person speaking (name, preferences, family,
        habits) to long-term memory. Use this, never Notion notes, for facts about them."""
        self.memory.remember_later(self.speaker_id, fact)
        return "Remembered."


server = AgentServer()


def prewarm(proc: JobProcess) -> None:
    # Load the voice activity detector once per worker, not once per call.
    proc.userdata["vad"] = silero.VAD.load(activation_threshold=0.6)


server.setup_fnc = prewarm


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    stt, llm, tts = make_stt(), make_llm(), make_tts()
    session = AgentSession(
        vad=ctx.proc.userdata["vad"],
        stt=stt,
        llm=llm,
        tts=tts,
        max_tool_steps=10,  # new: browser tasks need several steps
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
            preemptive_generation={"enabled": True},
            endpointing={"min_delay": 0.4, "max_delay": 1.5},
            interruption={"min_duration": 0.8, "min_words": 2},
        ),  # keep yours as is
    )
    metrics = MetricsLogger(session, describe(stt, llm, tts))
    ctx.add_shutdown_callback(metrics.write_session_summary)

    @session.on("error")
    def _on_error(ev: ErrorEvent):
        if not ev.error.recoverable:
            source = ev.error.type.replace("_error", "").upper()  # LLM / STT / TTS
            logger.error("%s failed: %r", source, ev.error.error)
            if source != "TTS":  # can't speak if TTS itself broke
                session.say(explain_error(ev.error.error, NAMES.get(source, source)))

    pravah = Pravah()
    ctx.add_shutdown_callback(pravah.memory.flush)
    await session.start(
        agent=pravah,
        room=ctx.room,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=ai_coustics.audio_enhancement(
                    model=ai_coustics.EnhancerModel.QUAIL_VF_S
                ),
            ),
        ),
    )
    await ctx.connect()
    await session.generate_reply(instructions=GREETING)


if __name__ == "__main__":
    cli.run_app(server)
