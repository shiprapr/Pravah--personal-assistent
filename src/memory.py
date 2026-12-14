"""Long-term memory for Pravah, backed by Mem0 (hosted platform).

Every memory belongs to one person (`user_id`). Today that is always the owner;
in Step 4b the speaker-recognition module will pass the id of whoever is talking,
so each person gets their own memories.

Flow per user turn (wired up in agent.py):
    recall()          -> search memories relevant to what was just said (fast, with timeout)
    remember_later()  -> send the turn to Mem0 in the background; Mem0's own LLM
                         extracts facts ("likes filter coffee", "sister is Riya")
"""

from __future__ import annotations

import asyncio
import logging
import os

from mem0 import AsyncMemoryClient

logger = logging.getLogger("pravah.memory")


class Memory:
    def __init__(self, timeout: float = 1.5) -> None:
        self.enabled = bool(os.getenv("MEM0_API_KEY"))
        self.timeout = timeout  # never let memory slow a reply by more than this
        self._client: AsyncMemoryClient | None = None
        self._pending: set[asyncio.Task] = set()  # keep background saves alive

    async def _get(self) -> AsyncMemoryClient:
        if self._client is None:
            # the constructor pings Mem0 with a blocking request, so run it off the event loop
            self._client = await asyncio.to_thread(AsyncMemoryClient)
        return self._client

    async def recall(self, user_id: str, query: str, top_k: int = 5) -> list[str]:
        """Memories relevant to `query`. Returns [] on any error or timeout."""
        if not self.enabled or not query.strip():
            return []
        try:
            client = await self._get()
            res = await asyncio.wait_for(
                client.search(query, filters={"user_id": user_id}, top_k=top_k),
                timeout=self.timeout,
            )
        except Exception as e:  # memory must never break the conversation
            logger.warning("memory recall failed: %r", e)
            return []
        return [m["memory"] for m in res.get("results", []) if m.get("memory")]

    def remember_later(self, user_id: str, text: str) -> None:
        """Save what the user said, without waiting for it."""
        if not self.enabled or len(text.split()) < 3:  # skip "ok", "yes", "hmm"
            return
        task = asyncio.create_task(self._save(user_id, text))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def _save(self, user_id: str, text: str) -> None:
        try:
            client = await self._get()
            # add() and delete_all() take user_id directly;
            # search() and get_all() need it inside filters (Mem0 API v3)
            await client.add([{"role": "user", "content": text}], user_id=user_id)
        except Exception as e:
            logger.warning("memory save failed: %r", e)

    async def everything(self, user_id: str) -> list[str]:
        """All memories of one person (for "what do you know about me?")."""
        if not self.enabled:
            return []
        client = await self._get()
        res = await client.get_all(filters={"user_id": user_id}, page_size=50)
        return [m["memory"] for m in res.get("results", []) if m.get("memory")]

    async def find(self, user_id: str, query: str, top_k: int = 3) -> list[dict]:
        """Memories matching `query`, with their ids: [{"id": ..., "memory": ...}]."""
        if not self.enabled:
            return []
        client = await self._get()
        res = await client.search(query, filters={"user_id": user_id}, top_k=top_k)
        return [
            {"id": m["id"], "memory": m["memory"]}
            for m in res.get("results", [])
            if m.get("id") and m.get("memory")
        ]

    async def forget_one(self, memory_id: str) -> None:
        """Delete one memory, plus older versions it replaced."""
        client = await self._get()
        await client.delete(memory_id, delete_linked=True)

    async def forget_all(self, user_id: str) -> None:
        if self.enabled:
            client = await self._get()
            await client.delete_all(user_id=user_id)

    async def flush(self) -> None:
        """Wait for background saves (call on shutdown so nothing is lost)."""
        if self._pending:
            await asyncio.gather(*self._pending, return_exceptions=True)
