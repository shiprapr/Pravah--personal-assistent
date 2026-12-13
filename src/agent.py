"""Pravah: a voice assistant that remembers you.

Voice pipeline: LiveKit Agents (STT -> LLM -> TTS) with Mem0 long-term memory.
"""

import json
import logging
import os
import textwrap

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentConfigUpdate,
    AgentServer,
    AgentSession,
    ChatContext,
    JobContext,
    JobProcess,
    TurnHandlingOptions,
    cli,
    inference,
    room_io,
)
from livekit.plugins import ai_coustics, silero
from mem0 import AsyncMemoryClient

from tools import assign_name_2_speaker_ids

logger = logging.getLogger("pravah")

load_dotenv(".env.local")

USER_NAME = os.getenv("PRAVAH_USER_NAME", "friend")
LLM_MODEL = os.getenv("PRAVAH_LLM_MODEL", "google/gemma-4-31b-it")
STT_MODEL = os.getenv(
    "PRAVAH_STT_MODEL", "assemblyai/assemblyai-stt-3-7-realtime-agent"
)
TTS_MODEL = os.getenv("PRAVAH_TTS_MODEL", "fishaudio/s2.1-pro")
TTS_VOICE = os.getenv("PRAVAH_TTS_VOICE", "fa4c9eb3dccc4806b382b40d61c6b10a")

INSTRUCTIONS = textwrap.dedent(
    """\
    You are Pravah, a helpful personal voice assistant. Talk to the user like a friend.
    Keep replies short and in plain spoken sentences: no lists, markdown or emojis.

    If you recognize a speaker by a speaker ID that has a proper name assigned,
    greet them by name, for example "Hello {name}, nice to see you again!".
    If a speaker only has a temporary ID like "S1" or "S2", ask for their name,
    then save it with the assign_name_2_speaker_ids tool.
    """
)


class Assistant(Agent):
    def __init__(self, chat_ctx: ChatContext | None = None) -> None:
        super().__init__(
            llm=inference.LLM(model=LLM_MODEL),
            instructions=INSTRUCTIONS,
            chat_ctx=chat_ctx or ChatContext(),
            tools=[assign_name_2_speaker_ids],
        )


server = AgentServer()


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


server.setup_fnc = prewarm


async def load_memories(
    mem0: AsyncMemoryClient, user_id: str
) -> tuple[ChatContext, str]:
    """Load the user's saved memories into a starting chat context."""
    ctx = ChatContext()
    results = await mem0.get_all(filters={"user_id": user_id})
    if not (results and results.get("results")):
        return ctx, ""

    memories = [
        {"memory": r["memory"], "updated_at": r["updated_at"]}
        for r in results["results"]
    ]
    memory_str = json.dumps(memories)
    logger.info("Loaded %d memories for %s", len(memories), user_id)
    ctx.add_message(
        role="assistant",
        content=f"The user's name is {user_id}. Relevant context about them: {memory_str}",
    )
    return ctx, memory_str


async def save_memories(
    chat_ctx: ChatContext, mem0: AsyncMemoryClient, user_id: str, memory_str: str
) -> None:
    """Send this session's user and assistant turns to Mem0."""
    messages = []
    for item in chat_ctx.items:
        if isinstance(item, AgentConfigUpdate):
            continue
        content = (
            "".join(item.content)
            if isinstance(item.content, list)
            else str(item.content)
        )
        if memory_str and memory_str in content:
            continue  # skip the memories we injected ourselves
        if item.role in ("user", "assistant"):
            messages.append({"role": item.role, "content": content.strip()})

    if messages:
        await mem0.add(messages, user_id=user_id)
        logger.info("Saved %d messages to memory", len(messages))


@server.rtc_session()
async def pravah(ctx: JobContext) -> None:
    ctx.log_context_fields = {"room": ctx.room.name}

    session = AgentSession(
        stt=inference.STT(model=STT_MODEL),
        tts=inference.TTS(model=TTS_MODEL, voice=TTS_VOICE),
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
            preemptive_generation={"enabled": True},
        ),
        expressive=True,
    )

    mem0 = AsyncMemoryClient()
    initial_ctx, memory_str = await load_memories(mem0, USER_NAME)

    await session.start(
        agent=Assistant(initial_ctx),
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
    ctx.add_shutdown_callback(
        lambda: save_memories(session._agent.chat_ctx, mem0, USER_NAME, memory_str)
    )

    await session.generate_reply(
        instructions=(
            "Greet the user briefly as Pravah, by name if you know it, "
            "and ask how you can help today."
        ),
    )


if __name__ == "__main__":
    cli.run_app(server)
