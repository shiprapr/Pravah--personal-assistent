"""Pravah web server: gives the browser a LiveKit token and serves the built UI.

The browser never sees your LiveKit API secret. It asks this server for a short-lived
token; the token lets it join one new room, and asks LiveKit to send the "pravah" agent
into that room (explicit dispatch, matching @server.rtc_session(agent_name="pravah")).

Run (from the project root):
    uv run src/web_server.py          -> http://localhost:8000  (serves web/dist after `npm run build`)
While developing the UI, also run `npm run dev` in web/ and open http://localhost:5173.

Security: the /api/token route has no login, so this server only listens on 127.0.0.1
(this computer). Do not expose it to the internet without adding authentication.
"""

import os
import secrets
from datetime import timedelta
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from livekit import api

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env.local")

AGENT_NAME = os.getenv("PRAVAH_AGENT_NAME", "pravah")
WEB_DIST = ROOT / "web" / "dist"
HOST = "127.0.0.1"
PORT = int(os.getenv("PRAVAH_WEB_PORT", "8000"))

app = FastAPI(title="Pravah web", docs_url=None, redoc_url=None)


@app.post("/api/token")
async def token() -> dict:
    """Create a fresh room + participant token, with the Pravah agent dispatched into it.

    The client (livekit-client TokenSource.endpoint) also sends room/agent options in the
    request body; we ignore them on purpose so the browser can't pick another agent or room.
    """
    url = os.getenv("LIVEKIT_URL")
    key = os.getenv("LIVEKIT_API_KEY")
    secret = os.getenv("LIVEKIT_API_SECRET")
    if not (url and key and secret):
        raise HTTPException(
            500,
            "LIVEKIT_URL, LIVEKIT_API_KEY or LIVEKIT_API_SECRET is missing in .env.local",
        )

    room = f"pravah-{secrets.token_hex(4)}"
    identity = f"user-{secrets.token_hex(3)}"
    jwt = (
        api.AccessToken(key, secret)
        .with_identity(identity)
        .with_name("You")
        # the token is only needed to join; the call itself can run longer
        .with_ttl(timedelta(minutes=15))
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,  # for typed chat messages
            )
        )
        .with_room_config(
            api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=AGENT_NAME)])
        )
        .to_jwt()
    )
    return {
        "server_url": url,
        "participant_token": jwt,
        "room_name": room,
        "participant_name": "You",
    }


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "agent": AGENT_NAME, "ui_built": WEB_DIST.exists()}


# Serve the built React app (web/dist) at "/". Mounted last so /api/* wins.
if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")


if __name__ == "__main__":
    print(f"Pravah web: http://localhost:{PORT}")
    if not WEB_DIST.exists():
        print(
            "  (UI not built yet: run `npm run dev` in web/ and open http://localhost:5173)"
        )
    uvicorn.run(app, host=HOST, port=PORT)
