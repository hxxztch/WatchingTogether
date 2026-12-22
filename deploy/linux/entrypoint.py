"""Use the unmodified standalone server, or verify a disposable room."""
import asyncio
import json
import runpy
import sys

from websockets.asyncio.client import connect
from app.cloud import HOST_PATH, is_guest_path


async def receive(ws, kind):
    while True:
        message = json.loads(await ws.recv())
        if message["type"] == "error":
            raise RuntimeError("Unexpected server error during " + kind)
        if message["type"] == kind:
            return message


async def check(url):
    options = dict(open_timeout=6, close_timeout=2)
    async with connect(url + HOST_PATH, **options) as host:
        await host.send(json.dumps(dict(type="create_room", name="check-owner", protocol=2)))
        created = await receive(host, "room_created")
        room = created["room"]
        if not is_guest_path(created.get("guest_path")):
            raise RuntimeError("Missing room invitation")
        invitation = url + created["guest_path"]
        async with connect(invitation, **options) as guest:
            await guest.send(json.dumps(dict(type="join_room", name="check-viewer", room=room, protocol=2)))
            joined = await receive(guest, "room_joined")
            await host.send(json.dumps(dict(type="seek", position=37, id="check-seek")))
            state = (await receive(guest, "sync_state"))["state"]
            if state["position"] != 37 or len(joined["members"]) != 2:
                raise RuntimeError("Room state mismatch")
            await guest.send(json.dumps(dict(type="chat", message="check", id="check-chat")))
            if (await receive(host, "chat"))["message"] != "check":
                raise RuntimeError("Chat delivery failed")
        async with connect(invitation, **options) as resumed:
            await resumed.send(json.dumps(dict(type="resume_room", room=room, protocol=2, token=joined["token"])))
            reply = await receive(resumed, "room_joined")
            if not reply.get("resumed") or reply["state"]["position"] != 37:
                raise RuntimeError("Session restore failed")
            await host.send('{"type":"leave_room"}')
            await receive(host, "left_room")
            await receive(resumed, "room_closed")


if sys.argv[1:] in (["--check"], ["--check-stdin"]):
    endpoint = sys.stdin.readline().strip() if sys.argv[1] == "--check-stdin" else "ws://127.0.0.1:9877"
    try:
        asyncio.run(asyncio.wait_for(check(endpoint), timeout=25))
    except Exception as exc:
        # A private endpoint or session token must never be echoed in an error.
        sys.exit("Room check failed: " + type(exc).__name__)
    print("Room creation, invitation, join, seek, chat, resume and owner disband passed.")
else:
    runpy.run_module("server", run_name="__main__")
