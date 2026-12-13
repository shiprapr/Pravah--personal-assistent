"""Log per-turn latency and per-session usage to CSV files in ./metrics/.

turns.csv     one row per assistant reply: how long each stage took
sessions.csv  one row per model per session: tokens and characters used

Open the CSVs in Google Sheets or Excel to compare providers and models.
"""

import csv
import logging
import time
from pathlib import Path

from livekit.agents import (
    AgentSession,
    ChatMessage,
    ConversationItemAddedEvent,
    SessionUsageUpdatedEvent,
)

logger = logging.getLogger("pravah.metrics")

LOG_DIR = Path("metrics")

TURN_FIELDS = [
    "time",
    "session_id",
    "stt",
    "llm",
    "tts",
    "transcription_delay_s",
    "end_of_turn_delay_s",
    "llm_ttft_s",
    "llm_tokens_per_s",
    "tts_ttfb_s",
    "e2e_latency_s",
    "user_words",
    "reply_words",
]

SESSION_FIELDS = [
    "time",
    "session_id",
    "kind",
    "provider",
    "model",
    "input_tokens",
    "output_tokens",
    "characters",
]


def _append(path: Path, fields: list[str], row: dict) -> None:
    path.parent.mkdir(exist_ok=True)
    new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        if new_file:
            writer.writeheader()
        writer.writerow(row)


def _sec(value) -> str:
    return f"{value:.3f}" if isinstance(value, (int, float)) else ""


class MetricsLogger:
    def __init__(self, session: AgentSession, setup: dict[str, str]) -> None:
        self.session_id = time.strftime("%Y%m%d-%H%M%S")
        self.setup = setup
        self._last_user: dict = {}
        self._last_user_words = 0
        session.on("conversation_item_added", self._on_item)
        session.on("session_usage_updated", self._on_usage)
        self._usage = None

    def _on_item(self, ev: ConversationItemAddedEvent) -> None:
        item = ev.item
        if not isinstance(item, ChatMessage):
            return
        m = item.metrics or {}
        words = len((item.text_content or "").split())

        if item.role == "user":
            self._last_user = m
            self._last_user_words = words
            return
        if item.role != "assistant":
            return

        row = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "session_id": self.session_id,
            **self.setup,
            "transcription_delay_s": _sec(self._last_user.get("transcription_delay")),
            "end_of_turn_delay_s": _sec(self._last_user.get("end_of_turn_delay")),
            "llm_ttft_s": _sec(m.get("llm_node_ttft")),
            "llm_tokens_per_s": _sec(m.get("llm_node_tps")),
            "tts_ttfb_s": _sec(m.get("tts_node_ttfb")),
            "e2e_latency_s": _sec(m.get("e2e_latency")),
            "user_words": self._last_user_words,
            "reply_words": words,
        }
        _append(LOG_DIR / "turns.csv", TURN_FIELDS, row)
        logger.info(
            "turn: e2e=%ss ttft=%ss tts_ttfb=%ss",
            row["e2e_latency_s"],
            row["llm_ttft_s"],
            row["tts_ttfb_s"],
        )

    def _on_usage(self, ev: SessionUsageUpdatedEvent) -> None:
        self._usage = ev.usage  # cumulative; we write it once at shutdown

    async def write_session_summary(self) -> None:
        if self._usage is None:
            return
        for u in self._usage.model_usage:
            _append(
                LOG_DIR / "sessions.csv",
                SESSION_FIELDS,
                {
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "session_id": self.session_id,
                    "kind": getattr(u, "type", ""),
                    "provider": getattr(u, "provider", ""),
                    "model": getattr(u, "model", ""),
                    "input_tokens": getattr(u, "input_tokens", ""),
                    "output_tokens": getattr(u, "output_tokens", ""),
                    "characters": getattr(u, "characters_count", ""),
                },
            )
