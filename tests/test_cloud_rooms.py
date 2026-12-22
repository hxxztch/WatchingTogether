"""Exercise the public server protocol on loopback with no external dependencies."""
import asyncio
import json
import unittest
from unittest.mock import patch

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

from app.cloud import HOST_PATH, CloudHost, is_guest_path
from server import Server, cloud_handshake


async def request(ws, kind, **fields):
    await ws.send(json.dumps(dict(type=kind, protocol=2, **fields)))


async def receive(ws, kind):
    async def read():
        while True:
            data = json.loads(await ws.recv())
            if data["type"] == kind:
                return data
            if data["type"] in ("error", "session_expired", "room_closed"):
                raise AssertionError("Unexpected event " + data["type"])
    return await asyncio.wait_for(read(), 3)


class CloudRoomsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.rooms = Server(cloud=True)
        await self.rooms.__aenter__()
        self.listener = await serve(self.rooms.handle, "127.0.0.1", 0, process_request=cloud_handshake)
        self.base = "ws://127.0.0.1:" + str(self.listener.sockets[0].getsockname()[1])

    async def asyncTearDown(self):
        self.listener.close()
        await self.listener.wait_closed()
        await self.rooms.__aexit__()

    async def socket(self, path):
        ws = await connect(self.base + path)
        await receive(ws, "hello")
        return ws

    async def create(self):
        owner = await self.socket(HOST_PATH)
        await request(owner, "create_room", name="host")
        room = await receive(owner, "room_created")
        self.assertTrue(is_guest_path(room["guest_path"]))
        self.assertNotIn(room["token"], room["guest_path"])
        return owner, room

    async def join(self, room):
        guest = await self.socket(room["guest_path"])
        await request(guest, "join_room", name="guest", room=room["room"])
        joined = await receive(guest, "room_joined")
        self.assertNotIn("guest_path", joined)
        return guest, joined

    async def test_room_path_and_role_are_required_for_join_and_resume(self):
        owner, first = await self.create()
        other, second = await self.create()
        self.assertNotEqual(first["guest_path"], second["guest_path"])
        guest, joined = await self.join(first)
        wrong = await self.socket(second["guest_path"])
        await request(wrong, "join_room", room=first["room"])
        await receive(wrong, "error")
        await request(wrong, "resume_room", room=first["room"], token=joined["token"])
        await receive(wrong, "session_expired")
        direct = await self.socket(HOST_PATH)
        await request(direct, "join_room", room=first["room"])
        await receive(direct, "error")
        await request(direct, "resume_room", room=first["room"], token=joined["token"])
        await receive(direct, "error")
        invite = await self.socket(first["guest_path"])
        await request(invite, "create_room")
        await receive(invite, "error")
        await request(invite, "resume_room", room=first["room"], token=first["token"])
        await receive(invite, "error")
        await request(owner, "leave_room")
        await receive(guest, "room_closed")
        self.assertEqual(list(self.rooms.rooms), [second["room"]])
        second_guest, _ = await self.join(second)
        await request(other, "seek", position=7)
        self.assertEqual((await receive(second_guest, "sync_state"))["state"]["position"], 7)

    async def test_disconnect_resumes_same_host_and_intentional_exit_revokes_invitation(self):
        owner, room = await self.create()
        guest, _ = await self.join(room)
        await owner.close()
        await receive(guest, "member_left")
        resumed = await self.socket(HOST_PATH)
        await request(resumed, "resume_room", room=room["room"], token=room["token"])
        restored = await receive(resumed, "room_joined")
        self.assertTrue(restored["resumed"])
        self.assertEqual(restored["guest_path"], room["guest_path"])
        await request(resumed, "leave_room")
        await receive(guest, "room_closed")
        self.assertFalse(self.rooms.rooms)
        # Reusing the short display code must not reactivate the old invitation.
        with patch.object(self.rooms, "_generate_code", return_value=room["room"]):
            _, replacement = await self.create()
        self.assertNotEqual(room["guest_path"], replacement["guest_path"])
        stale = await self.socket(room["guest_path"])
        await request(stale, "join_room", room=room["room"])
        await receive(stale, "error")
        await guest.close()
        await self.join(replacement)

    async def test_only_the_missing_owners_room_expires(self):
        owner, first = await self.create()
        _, second = await self.create()
        guest, _ = await self.join(first)
        self.rooms.grace_period = 0
        await owner.close()
        await receive(guest, "member_left")
        self.rooms._expire()
        await receive(guest, "room_closed")
        self.assertEqual(list(self.rooms.rooms), [second["room"]])

    async def test_capacity_is_bounded_and_reconnect_still_works(self):
        self.rooms.MAX_CLOUD_ROOMS = 1
        self.rooms.MAX_CLOUD_MEMBERS = 2
        _, first = await self.create()
        extra = await self.socket(HOST_PATH)
        await request(extra, "create_room")
        await receive(extra, "error")
        guest, joined = await self.join(first)
        new = await self.socket(first["guest_path"])
        await request(new, "join_room", room=first["room"])
        await receive(new, "error")
        await guest.close()
        await request(new, "resume_room", room=first["room"], token=joined["token"])
        self.assertTrue((await receive(new, "room_joined"))["resumed"])

    async def test_malformed_routes_and_browser_origins_are_rejected(self):
        for path in ("/", "/room/", "/room/short", "/room/" + "a" * 43 + "?x=1", "/host/"):
            with self.assertRaises(InvalidStatus):
                await connect(self.base + path)
        with self.assertRaises(InvalidStatus):
            await connect(self.base + HOST_PATH, origin="https://example.org")
        with self.assertRaises(ValueError):
            CloudHost().guest_endpoint("wss://example.org/room/" + "a" * 43)
