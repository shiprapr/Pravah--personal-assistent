"""Pravah: a personal voice assistant. Entry point.

Run locally:  uv run src/agent.py console
"""

import logging

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    TurnHandlingOptions,
    cli,
    inference,
)
from livekit.plugins import silero

from prompts import GREETING, INSTRUCTIONS
from livekit.agents import room_io   # add to the existing import list
from livekit.plugins import ai_coustics, silero
load_dotenv(".env.local")
logger = logging.getLogger("pravah")


class Pravah(Agent):
    """The assistant's brain: which LLM, what instructions, which tools."""

    def __init__(self) -> None:
        super().__init__(
            instructions=INSTRUCTIONS,
            llm=inference.LLM(model="openai/gpt-4.1-mini"),
        )


server = AgentServer()


def prewarm(proc: JobProcess) -> None:
    # Load the voice activity detector once per worker, not once per call.
    proc.userdata["vad"] = silero.VAD.load(activation_threshold=0.6)

server.setup_fnc = prewarm


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    # The session is the voice pipeline: ears (STT) -> brain (LLM) -> mouth (TTS).
    session = AgentSession(
        vad=ctx.proc.userdata["vad"],
        stt=inference.STT(model="assemblyai/assemblyai-stt-3-7-realtime-agent"),
        tts=inference.TTS(
            model="fishaudio/s2.1-pro", voice="fa4c9eb3dccc4806b382b40d61c6b10a"
        ),
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
            preemptive_generation={"enabled": True},
        ),
    )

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
