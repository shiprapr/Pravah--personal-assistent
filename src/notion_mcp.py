"""Pravah's own Notion MCP server.

A small MCP server that gives any MCP client (Pravah, Claude Desktop, Cursor...)
seven simple note tools backed by the Notion REST API:

    save_note     create a new note page
    add_to_note   append text to an existing note
    rename_note   change a note's title
    remove_from_note  remove one line (e.g. a finished to-do)
    delete_note   delete a whole note (asks for confirmation first)
    find_notes    list notes matching a word
    read_note     read a note's text

Every note lives as a child page under one parent page ("Pravah Notes"), which
is the only page shared with the Notion integration.

Run it directly to test:  uv run python src/notion_mcp.py
Pravah starts it itself over stdio (see agent.py).

Needs in .env.local:  NOTION_TOKEN=ntn_...   NOTION_NOTES_PAGE_ID=<32-char id>
"""

from __future__ import annotations

import functools
import os

import httpx
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

load_dotenv(".env.local")

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2025-09-03"
MAX_TEXT = 1900  # Notion caps one rich_text item at 2000 characters
READ_LIMIT = 3000  # characters returned by read_note, to keep LLM context small

server = MCPServer(
    name="pravah-notion",
    instructions="Save, append to, find and read the user's notes in Notion.",
)


# ---------- helpers (plain Python, not exposed as tools) ----------


def _client() -> httpx.Client:
    token = os.environ.get("NOTION_TOKEN")
    if not token:
        raise ToolError("NOTION_TOKEN is missing from .env.local")
    return httpx.Client(
        base_url=NOTION_API,
        headers={
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
        },
        timeout=15,
    )


def _parent_id() -> str:
    pid = os.environ.get("NOTION_NOTES_PAGE_ID", "").replace("-", "")
    if len(pid) != 32:
        raise ToolError("NOTION_NOTES_PAGE_ID must be the 32-character page id")
    return pid


def _check(resp: httpx.Response) -> dict:
    """Turn Notion's error JSON into one readable sentence."""
    if resp.status_code >= 400:
        try:
            msg = resp.json().get("message", resp.text)
        except ValueError:
            msg = resp.text
        raise ToolError(f"Notion error {resp.status_code}: {msg[:200]}")
    return resp.json()


def _blocks(text: str) -> list[dict]:
    """Plain text -> Notion blocks. Lines starting with '- ' become bullets."""
    blocks = []
    for line in text.splitlines() or [text]:
        line = line.rstrip()
        if not line:
            continue
        kind = "paragraph"
        if line.startswith(("- ", "* ")):
            kind, line = "bulleted_list_item", line[2:]
        for i in range(0, len(line), MAX_TEXT):
            blocks.append(
                {
                    "object": "block",
                    "type": kind,
                    kind: {
                        "rich_text": [
                            {
                                "type": "text",
                                "text": {"content": line[i : i + MAX_TEXT]},
                            }
                        ]
                    },
                }
            )
    return blocks[:100]  # Notion accepts at most 100 blocks per request


def _title_of(page: dict) -> str:
    for prop in page.get("properties", {}).values():
        if prop.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in prop["title"]) or "Untitled"
    return "Untitled"


def _my_notes(http: httpx.Client, query: str, limit: int) -> list[dict]:
    """Search pages, keep only the ones directly under the notes page."""
    data = _check(
        http.post(
            "/search",
            json={
                "query": query,
                "filter": {"property": "object", "value": "page"},
                "sort": {"direction": "descending", "timestamp": "last_edited_time"},
                "page_size": 50,
            },
        )
    )
    parent = _parent_id()
    notes = [
        p
        for p in data.get("results", [])
        if p.get("parent", {}).get("page_id", "").replace("-", "") == parent
    ]
    return notes[:limit]


def _block_text(block: dict) -> str:
    body = block.get(block.get("type", ""), {})
    return "".join(t.get("plain_text", "") for t in body.get("rich_text", []))


def _find_one(http: httpx.Client, title: str) -> dict:
    notes = _my_notes(http, title, limit=10)
    if not notes:
        raise ToolError(f"No note found with a title like '{title}'")
    exact = [n for n in notes if _title_of(n).lower() == title.lower()]
    return (exact or notes)[0]


def _friendly(fn):
    """Network problems become a readable ToolError instead of a generic crash."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except httpx.HTTPError as e:
            raise ToolError(f"Could not reach Notion: {e}") from e

    return wrapper


# ---------- tools (what the LLM sees) ----------


@server.tool()
@_friendly
def save_note(title: str, content: str) -> str:
    """Create a new note in the user's Notion. Use a short title.
    Put each point on its own line; start a line with '- ' for a bullet."""
    with _client() as http:
        page = _check(
            http.post(
                "/pages",
                json={
                    "parent": {"page_id": _parent_id()},
                    "properties": {
                        "title": {"title": [{"text": {"content": title[:200]}}]}
                    },
                    "children": _blocks(content),
                },
            )
        )
    return f"Saved note '{title}'. Link: {page.get('url', '')}"


@server.tool()
@_friendly
def add_to_note(title: str, content: str) -> str:
    """Append text to the end of an existing note, found by its title."""
    with _client() as http:
        note = _find_one(http, title)
        _check(
            http.patch(
                f"/blocks/{note['id']}/children", json={"children": _blocks(content)}
            )
        )
    return f"Added to note '{_title_of(note)}'."


@server.tool()
@_friendly
def rename_note(old_title: str, new_title: str) -> str:
    """Change the title of an existing note, found by its current title."""
    with _client() as http:
        note = _find_one(http, old_title)
        _check(
            http.patch(
                f"/pages/{note['id']}",
                json={
                    "properties": {
                        "title": {"title": [{"text": {"content": new_title[:200]}}]}
                    }
                },
            )
        )
    return f"Renamed note '{_title_of(note)}' to '{new_title}'."


@server.tool()
@_friendly
def remove_from_note(title: str, item: str) -> str:
    """Remove one finished or unwanted line from a note, e.g. a done to-do item.
    `item` is a few words from that line. Only call when the user asked for it."""
    with _client() as http:
        note = _find_one(http, title)
        data = _check(
            http.get(f"/blocks/{note['id']}/children", params={"page_size": 100})
        )
        matches = [
            b for b in data.get("results", []) if item.lower() in _block_text(b).lower()
        ]
        if not matches:
            raise ToolError(f"No line containing '{item}' in note '{_title_of(note)}'.")
        if len(matches) > 1:
            lines = "; ".join(_block_text(b) for b in matches[:5])
            raise ToolError(
                f"'{item}' matches {len(matches)} lines ({lines}). Ask which one."
            )
        _check(http.delete(f"/blocks/{matches[0]['id']}"))
    return f"Removed '{_block_text(matches[0])}' from '{_title_of(note)}'."


@server.tool()
@_friendly
def delete_note(title: str, confirmed: bool = False) -> str:
    """Delete a whole note (moves it to Notion's trash, recoverable for 30 days).
    Only when the user explicitly asks. First call with confirmed=false, ask the
    user to confirm, then call again with confirmed=true."""
    with _client() as http:
        note = _find_one(http, title)
        name = _title_of(note)
        if not confirmed:
            return f"Found note '{name}'. Ask the user to confirm deleting it."
        _check(http.patch(f"/pages/{note['id']}", json={"in_trash": True}))
    return f"Deleted note '{name}' (it is in Notion's trash for 30 days)."


@server.tool()
@_friendly
def find_notes(query: str = "", limit: int = 5) -> str:
    """List the user's notes whose title or text matches the query, newest first.
    An empty query lists the most recently edited notes."""
    with _client() as http:
        notes = _my_notes(http, query, limit=max(1, min(limit, 10)))
    if not notes:
        return "No matching notes."
    return "\n".join(
        f"- {_title_of(n)} (edited {n['last_edited_time'][:10]})" for n in notes
    )


@server.tool()
@_friendly
def read_note(title: str) -> str:
    """Read the text of one note, found by its title."""
    with _client() as http:
        note = _find_one(http, title)
        data = _check(
            http.get(f"/blocks/{note['id']}/children", params={"page_size": 100})
        )
    lines = []
    for block in data.get("results", []):
        text = _block_text(block)
        if text:
            prefix = "- " if block["type"] == "bulleted_list_item" else ""
            lines.append(prefix + text)
    out = "\n".join(lines) or "(empty note)"
    return f"{_title_of(note)}:\n{out[:READ_LIMIT]}"


if __name__ == "__main__":
    server.run()  # stdio transport by default
