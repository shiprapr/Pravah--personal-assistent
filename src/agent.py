"""Pravah: a personal voice assistant. Entry point.

Run locally:  uv run src/agent.py console
"""

import logging

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    ChatContext,
    JobContext,
    JobProcess,
    TurnHandlingOptions,
    cli,
    inference,
)
from livekit.plugins import silero

from prompts import GREETING, INSTRUCTIONS, BROWSER_PLAYBOOK
from livekit.agents import room_io   # add to the existing import list
from livekit.plugins import ai_coustics, silero
# adding browsing tools 
import shutil
from livekit.agents import mcp 

from livekit.agents import ModelSettings, llm   # add to imports

from metrics_log import MetricsLogger
from providers import describe, make_llm, make_stt, make_tts
from livekit.agents import ErrorEvent  
import os

load_dotenv(".env.local")
load_dotenv(".env.local")
BROWSER_ON = os.getenv("PRAVAH_BROWSER", "off").strip().lower() == "on"

logger = logging.getLogger("pravah")
logger.info("browser on: %s", BROWSER_ON)

MAX_OLD = 300        # characters kept from older tool results
MAX_LATEST = 40_000  # cap on the newest one (roughly 10k tokens)

NAMES = {"LLM": "language model", "STT": "speech recognition", "TTS": "voice"}

def explain_error(exc: BaseException, part: str) -> str:
    """Turn an exception chain into one short spoken sentence."""
    root = exc
    while root.__cause__ is not None:          # walk down to the root cause
        root = root.__cause__
    text = str(root).lower()
    status = getattr(root, "status_code", None)

    if status == 429 or "rate limit" in text:
        return f"My {part} hit its rate limit. Please wait about a minute and ask again."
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
        tools=[]
        instructions = INSTRUCTIONS
        if BROWSER_ON:
            tools.append(mcp.MCPToolset(
                id="playwright",
                mcp_server=mcp.MCPServerHTTP(
                    "http://localhost:8931/mcp",
                    transport_type="streamable_http",
                    client_session_timeout_seconds=30,
                ),
            ))
            instructions += "\n" + BROWSER_PLAYBOOK
        super().__init__(
            instructions=instructions,
            
            tools=tools
        )
    async def llm_node(self, chat_ctx: ChatContext, tools, model_settings: ModelSettings):
        chat_ctx = chat_ctx.copy()
        outputs = [i for i in chat_ctx.items if i.type == "function_call_output"]
        for i, item in enumerate(outputs):
            limit = MAX_LATEST if i == len(outputs) - 1 else MAX_OLD
            if len(item.output) > limit:
                item.output = item.output[:limit] + " ...[trimmed]"
        async for chunk in Agent.default.llm_node(self, chat_ctx, tools, model_settings):
            yield chunk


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
        stt=stt, llm=llm, tts=tts,
        max_tool_steps=10,          # new: browser tasks need several steps
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
            preemptive_generation={"enabled": True},
            endpointing={"min_delay": 0.4, "max_delay": 1.5},
            interruption={"min_duration": 0.8, "min_words": 2}
        ),  # keep yours as is
    )
    metrics = MetricsLogger(session, describe(stt, llm, tts))
    ctx.add_shutdown_callback(metrics.write_session_summary)

    @session.on("error")
    def _on_error(ev: ErrorEvent):
        if not ev.error.recoverable:
            source = ev.error.type.replace("_error", "").upper()   # LLM / STT / TTS
            logger.error("%s failed: %r", source, ev.error.error)
            if source != "TTS":                                     # can't speak if TTS itself broke
                session.say(explain_error(ev.error.error, NAMES.get(source, source)))   

    await session.start(
        agent=Pravah(),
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
