"""Pravah: a personal voice assistant. Entry point.

Run locally:  uv run src/agent.py console
"""

import asyncio
import logging
import os
import sys
import time
from collections.abc import AsyncIterable
from pathlib import Path

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    ChatContext,
    ErrorEvent,
    JobContext,
    JobProcess,
    ModelSettings,
    RunContext,
    TurnHandlingOptions,
    cli,
    function_tool,
    get_job_context,
    inference,
    mcp,
    room_io,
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

import voice_id
from providers import describe, make_llm, make_stt, make_tts

load_dotenv(".env.local")

BROWSER_ON = os.getenv("PRAVAH_BROWSER", "off").strip().lower() == "on"
NOTES_ON = os.getenv("PRAVAH_NOTES", "on").strip().lower() == "on"
VOICE_ON = os.getenv("PRAVAH_VOICE", "off").strip().lower() == "on"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
logger = logging.getLogger("pravah")

MAX_OLD = 300  # characters kept from older tool results
MAX_LATEST = 40_000  # cap on the newest one (roughly 10k tokens)

NAMES = {"LLM": "language model", "STT": "speech recognition", "TTS": "voice"}
NOT_RECOGNISED = (
    "This voice isn't recognised, so nothing about this person may be saved "
    "or revealed, in memory or in Notion notes. Just continue the conversation."
)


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


def guest_view(items: list, guest_from: str) -> list:
    """What the LLM may see while an unrecognised voice is talking.

    Keeps the system instructions and everything from the guest's first message on,
    and drops the owner's earlier turns, so the model cannot repeat the owner's name
    or facts from chat history. A prompt rule alone was not enough (it leaked).
    """
    start = next((i for i, it in enumerate(items) if it.id == guest_from), None)
    if start is None:  # guest message not found: start from the latest user message
        users = [i for i, it in enumerate(items) if getattr(it, "role", None) == "user"]
        start = users[-1] if users else len(items)
    rules = [
        it
        for it in items[:start]
        if it.type == "message" and it.role in ("system", "developer")
    ]
    return rules + list(items[start:])


class Pravah(Agent):
    """The assistant's brain: which LLM, what instructions, which tools."""

    def __init__(self, voice_model=None) -> None:
        self.memory = Memory()
        self.voices = voice_id.VoiceBook(voice_model) if voice_model else None
        self.turn_audio = voice_id.TurnAudio()
        self.speaker_id = (
            voice_id.UNKNOWN if self.voices else os.getenv("PRAVAH_OWNER_ID", "owner")
        )
        self._forget_candidate = None
        # id of the first message from an unrecognised voice; while set, the LLM
        # sees only the instructions and the guest's own part of the conversation
        self._guest_from: str | None = None
        self._ui_tasks: set[asyncio.Task] = set()  # keeps UI updates alive until sent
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

    def publish(self, **info: str) -> None:
        """Show live info in the web UI, e.g. publish(speaker="owner").

        Sent as participant attributes named "pravah.<key>"; the browser reads them from
        the agent participant. Fire-and-forget, so a slow update never delays a reply.
        """
        ctx = get_job_context(required=False)
        if ctx is None:
            return

        async def send() -> None:
            try:
                await ctx.room.local_participant.set_attributes(
                    {f"pravah.{k}": v for k, v in info.items()}
                )
            except Exception as e:  # console mode has no real room: nothing to update
                logger.debug("UI update skipped: %s", e)

        task = asyncio.create_task(send())
        self._ui_tasks.add(task)
        task.add_done_callback(self._ui_tasks.discard)

    async def llm_node(
        self, chat_ctx: ChatContext, tools, model_settings: ModelSettings
    ):
        chat_ctx = chat_ctx.copy()
        if self._guest_from:
            chat_ctx.items = guest_view(chat_ctx.items, self._guest_from)
        outputs = [i for i in chat_ctx.items if i.type == "function_call_output"]
        for i, item in enumerate(outputs):
            limit = MAX_LATEST if i == len(outputs) - 1 else MAX_OLD
            if len(item.output) > limit:
                item.output = item.output[:limit] + " ...[trimmed]"
        async for chunk in Agent.default.llm_node(
            self, chat_ctx, tools, model_settings
        ):
            yield chunk

    async def stt_node(
        self, audio: AsyncIterable[rtc.AudioFrame], model_settings: ModelSettings
    ):
        # copy each mic frame into the turn buffer, then pass it on to Deepgram unchanged
        async def tee():
            async for frame in audio:
                if self.voices:
                    self.turn_audio.feed(
                        frame.data, frame.sample_rate, frame.num_channels
                    )
                yield frame

        async for event in Agent.default.stt_node(self, tee(), model_settings):
            yield event

    async def _identify_speaker(self) -> None:
        if not self.voices:
            return
        audio = self.turn_audio.take()
        if audio is None:  # turn too short ("haan", "ok"): keep the last speaker
            return
        start = time.perf_counter()
        name, score = await asyncio.to_thread(self.voices.identify, audio)
        logger.info(
            "speaker=%s score=%.2f in %.0f ms",
            name,
            score,
            (time.perf_counter() - start) * 1000,
        )
        self.speaker_id = name

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        previous = self.speaker_id
        await self._identify_speaker()
        if self.voices:  # web UI badge: owner or guest
            self.publish(
                speaker="guest" if self.speaker_id == voice_id.UNKNOWN else "owner"
            )
        if self.speaker_id == voice_id.UNKNOWN:
            if previous != voice_id.UNKNOWN or self._guest_from is None:
                self._guest_from = new_message.id  # hide everything before this
            turn_ctx.add_message(
                role="system",
                content=(
                    "SPEAKER CHECK: the person speaking now is NOT the owner; their voice "
                    "is not recognised. Nothing said earlier in this conversation about the "
                    "owner (name, facts) applies to them, so never reveal it. Do not save "
                    "anything about them anywhere: no memory tools and no Notion notes. If "
                    "they say their name, just use it while talking."
                ),
            )
            return
        self._guest_from = None  # owner is back: full history again
        if previous == voice_id.UNKNOWN:
            turn_ctx.add_message(role="system", content="The owner is speaking again.")
        turn_ctx.add_message(
            role="assistant", content=f"(Current speaker: {self.speaker_id})"
        )
        text = new_message.text_content or ""
        facts = await self.memory.profile(self.speaker_id)  # cached, no network call
        if facts:
            turn_ctx.add_message(
                role="assistant",
                content="What you know about this person:\n- " + "\n- ".join(facts),
            )
        self.memory.remember_later(self.speaker_id, text)

    @function_tool
    async def what_do_you_remember(self, context: RunContext) -> str:
        """List everything you remember about the person speaking."""
        if self.speaker_id == voice_id.UNKNOWN:
            return NOT_RECOGNISED
        facts = await self.memory.everything(self.speaker_id)
        return "\n".join(facts) or "Nothing remembered yet."

    @function_tool
    async def forget_everything(
        self, context: RunContext, confirmed: bool = False
    ) -> str:
        """Erase all memories of the person speaking. Only when they explicitly ask."""
        if self.speaker_id == voice_id.UNKNOWN:
            return NOT_RECOGNISED
        self.memory.discard_recent(self.speaker_id)  # don't save the request itself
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
        """Forget ONE specific thing about the person (e.g. a secret), keeping all other
        memories. First call without confirmed to find it, ask the user, then call again
        with confirmed=true."""
        if self.speaker_id == voice_id.UNKNOWN:
            return NOT_RECOGNISED
        self.memory.discard_recent(self.speaker_id)  # don't save the request itself
        if not confirmed:
            matches = await self.memory.find(self.speaker_id, about)
            if not matches:
                return "Nothing like that is remembered."
            self._forget_candidate = matches[0]
            return (
                f"Closest memory: '{matches[0]['memory']}'. "
                "Ask the user to confirm forgetting it."
            )
        cand = self._forget_candidate
        if cand is None:
            return "Call forget_fact without confirmed first."
        await self.memory.forget_one(cand["id"], cand["memory"])
        self._forget_candidate = None
        return "Forgotten."

    @function_tool
    async def remember(self, context: RunContext, fact: str) -> str:
        """Save a personal fact about the person speaking (name, preferences, family,
        habits) to long-term memory. Use this, never Notion notes, for facts about them."""
        if self.speaker_id == voice_id.UNKNOWN:
            return NOT_RECOGNISED
        self.memory.remember_later(self.speaker_id, fact, refresh=True)
        return "Remembered."


server = AgentServer(initialize_process_timeout=60)  # the voice model needs >10 s


def prewarm(proc: JobProcess) -> None:
    # Load the voice activity detector once per worker, not once per call.
    proc.userdata["vad"] = silero.VAD.load(activation_threshold=0.6)
    if VOICE_ON:
        proc.userdata["voice_model"] = voice_id.load_model()


server.setup_fnc = prewarm


@server.rtc_session(agent_name="pravah")  # named: explicit dispatch + Insights
async def entrypoint(ctx: JobContext) -> None:
    stt, llm, tts = make_stt(), make_llm(), make_tts()
    session = AgentSession(
        vad=ctx.proc.userdata["vad"],
        stt=stt,
        llm=llm,
        tts=tts,
        max_tool_steps=10,
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
            preemptive_generation={"enabled": True},
            endpointing={"min_delay": 0.4, "max_delay": 1.5},
            interruption={"min_duration": 0.8, "min_words": 2},
        ),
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

    pravah = Pravah(voice_model=ctx.proc.userdata.get("voice_model"))

    @session.on("user_state_changed")
    def _on_user_state(ev):
        if ev.new_state == "speaking":  # chatter between turns isn't the next speaker
            pravah.turn_audio.clear()

    @session.on("conversation_item_added")
    def _on_item(ev):
        # web UI latency chip: end of your speech -> first audio of Pravah's reply
        item = ev.item
        e2e = (getattr(item, "metrics", None) or {}).get("e2e_latency")
        if getattr(item, "role", None) == "assistant" and e2e:
            pravah.publish(latency_ms=str(round(e2e * 1000)))

    ctx.add_shutdown_callback(pravah.memory.flush)  # saves this session's memories
    first_user = "owner" if pravah.voices else pravah.speaker_id
    warmup = asyncio.create_task(pravah.memory.warmup(first_user))
    pravah.memory._pending.add(warmup)  # keep a reference so it isn't garbage-collected
    warmup.add_done_callback(pravah.memory._pending.discard)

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
