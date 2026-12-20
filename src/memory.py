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
        self._profiles: dict[str, list[str]] = {}  # user_id -> all their facts (cache)
        self._session: dict[
            str, list[str]
        ] = {}  # user_id -> what they said this session

    async def _get(self) -> AsyncMemoryClient:
        if self._client is None:
            # the constructor pings Mem0 with a blocking request, so run it off the event loop
            self._client = await asyncio.to_thread(AsyncMemoryClient)
        return self._client

    async def warmup(self, user_id: str | None = None) -> None:
        """At session start: create the Mem0 client (~3 s) and preload one person's facts."""
        if not self.enabled:
            return
        try:
            await self._get()
            logger.info("memory client ready")
            if user_id:
                await self.profile(user_id)
        except Exception as e:
            logger.warning("memory warmup failed: %r", e)

    async def profile(self, user_id: str, limit: int = 30) -> list[str]:
        """All facts about one person: ONE Mem0 lookup per person per session, then cache.

        When it touches Mem0:
          - session start (warmup) for the owner, or the first time a person is recognised
          - never on normal turns, never after "remember this" (the cache is updated locally)
        A personal assistant has tens of facts per person, not thousands, so loading them
        all once is cheaper than a ~1.5-2 s search on every turn, and saves retrievals
        (free tier: 1,000 a month). New facts from Mem0's own extraction show up next session.
        """
        if not self.enabled:
            return []
        if user_id not in self._profiles:
            try:
                facts = await asyncio.wait_for(self._load_all(user_id), timeout=6.0)
            except Exception as e:
                logger.warning("memory profile load failed: %r", e)
                return []  # not cached, so the next turn tries again
            self._profiles[user_id] = facts
            logger.info("loaded %d memories for user_id=%s", len(facts), user_id)
        return self._profiles[user_id][:limit]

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
        found = [m["memory"] for m in res.get("results", []) if m.get("memory")]
        logger.info("recalled %d memories for user_id=%s", len(found), user_id)
        return found

    def remember_later(self, user_id: str, text: str, refresh: bool = False) -> None:
        """Save what the user said.

        refresh=True (explicit "remember this"): saved to Mem0 right away and added to
        this session's cached facts, with no Mem0 lookup.
        Otherwise (normal turns): only collected here, and sent to Mem0 as ONE add when
        the session ends (flush). Each add costs LLM calls on the BYOK model, and free
        OpenRouter models allow only 50 requests a day, so per-turn adds don't fit.
        """
        if not self.enabled:
            return
        if not refresh:
            if len(text.split()) >= 3:  # skip "ok", "yes", "hmm"
                self._session.setdefault(user_id, []).append(text)
            return
        if user_id in self._profiles and text not in self._profiles[user_id]:
            self._profiles[user_id].insert(0, text)
        task = asyncio.create_task(
            self._add(user_id, [{"role": "user", "content": text}])
        )
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    def discard_recent(self, user_id: str, turns: int = 1) -> None:
        """Don't save the last turn(s) to Mem0. Call it from the forget tools: otherwise
        the request itself ("forget that I'm vegetarian") gets saved as a new fact."""
        texts = self._session.get(user_id)
        if texts:
            del texts[-turns:]

    async def _add(self, user_id: str, messages: list[dict]) -> None:
        try:
            client = await self._get()
            # add() and delete_all() take user_id directly;
            # search() and get_all() need it inside filters (Mem0 API v3)
            res = await client.add(messages, user_id=user_id)
            logger.info("memory save sent for %s: %s", user_id, str(res)[:300])
        except Exception as e:
            logger.warning("memory save failed: %r", e)

    async def everything(self, user_id: str) -> list[str]:
        """All memories of one person (for "what do you know about me?"), from the cache."""
        if not self.enabled:
            return []
        await self.profile(user_id)
        return list(self._profiles.get(user_id, []))

    async def _load_all(self, user_id: str) -> list[str]:
        """The only place that fetches a person's whole memory from Mem0."""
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

    async def forget_one(self, memory_id: str, text: str | None = None) -> None:
        """Delete one memory, plus older versions it replaced (and drop it from the cache)."""
        client = await self._get()
        await client.delete(memory_id, delete_linked=True)
        if text:
            for facts in self._profiles.values():
                if text in facts:
                    facts.remove(text)

    async def forget_all(self, user_id: str) -> None:
        if self.enabled:
            client = await self._get()
            await client.delete_all(user_id=user_id)
            self._profiles[user_id] = []

    async def flush(self) -> None:
        """On shutdown: send each person's session as one add, then wait for all saves."""
        session, self._session = self._session, {}
        for user_id, texts in session.items():
            msgs = [{"role": "user", "content": t} for t in texts[-40:]]
            logger.info("saving session (%d turns) for user_id=%s", len(msgs), user_id)
            self._pending.add(asyncio.create_task(self._add(user_id, msgs)))
        if self._pending:
            await asyncio.gather(*self._pending, return_exceptions=True)
