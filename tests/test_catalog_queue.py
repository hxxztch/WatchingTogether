"""Room queue compare-and-swap, viewer opt-in, and cache-stall receipts."""
import queue
import unittest

from app.catalog_protocol import CAPABILITY, command
from app.network import NetworkClient
from test_catalog_room import MEDIA, RoomHarness, receive, send

QUEUE = "catalog_queue_v1"
SECOND = dict(MEDIA, episode="第3集")


class InflightTests(unittest.TestCase):
    def test_unconfirmed_queue_edit_cannot_hide_a_room_pause(self):
        client = NetworkClient()
        client._session = {"room": "1234"}
        client._protocol = 2
        client._ws = object()
        client._ready = True
        client._send_queue = queue.Queue()
        events = []
        client.signals.message_received.connect(events.append)
        client._enqueue_command(dict(type="catalog_queue", room="1234", selection_id=0,
                                     queue_revision=0, items=[MEDIA]), client._generation)
        self.assertEqual(client._send_queue.qsize(), 1)
        client._handle_message(dict(type="sync_state", state={"playing": False, "version": 2}))
        self.assertEqual(len(events), 1)
        self.assertFalse(events[0]["state"]["playing"])


class QueueTests(RoomHarness, unittest.IsolatedAsyncioTestCase):
    capabilities = [CAPABILITY, QUEUE]

    async def update(self, items, revision=0, number=0):
        await send(self.host, "catalog_queue", room=self.code, selection_id=number,
                   queue_revision=revision, items=items)
        result = await receive(self.host, "catalog_state",
                               lambda msg: msg["catalog"].get("queue_revision") == revision + 1)
        return result["catalog"]

    async def test_private_fields_duplicate_episodes_and_limits(self):
        self.assertIn(QUEUE, self.guest_info["capabilities"])
        for items in (None, [dict(MEDIA, url="private")], [dict(MEDIA, title="token=private")],
                      [MEDIA, dict(MEDIA, episode="EP02")], [MEDIA] * 51, [dict(MEDIA, vod_id=1)]):
            with self.assertRaises(ValueError):
                command(dict(type="catalog_queue", room=self.code, selection_id=0, queue_revision=0, items=items))
        for fields in [dict(queue_revision=True), dict(queue_revision=-1), dict(url="private")]:
            with self.assertRaises(ValueError):
                command(dict(dict(type="catalog_queue", room=self.code, selection_id=0,
                                  queue_revision=0, items=[]), **fields))
        for target, options in ((self.guest, {}), (self.host, {"items": [dict(MEDIA, url="private")]})):
            args = dict(room=self.code, selection_id=0, queue_revision=0, items=[MEDIA])
            await send(target, "catalog_queue", **dict(args, **options))
            self.assertNotIn("private", str(await receive(target, "error")))
        self.assertEqual(self.guest_info["catalog"]["queue"], [])
        first = await self.update([MEDIA, SECOND])
        shared = await receive(self.guest, "catalog_state", lambda x: x["catalog"].get("queue_revision") == 1)
        self.assertEqual(first["queue"], shared["catalog"]["queue"])
        self.assertEqual(len(first["queue"]), 2)
        await send(self.host, "catalog_queue", room=self.code, selection_id=0, queue_revision=0, items=[])
        await receive(self.host, "error")
        self.assertEqual(len(self.room.pending), 2)

    async def test_queue_reconnect_legacy_and_owner_lifetime(self):
        self.assertIn(QUEUE, self.guest_info["capabilities"])
        await self.update([MEDIA, SECOND])
        state = await self.update([SECOND, MEDIA], 1)
        legacy, old = await self.enter("join_room", name="v1", room=self.code, capabilities=[CAPABILITY])
        self.assertNotIn("queue", old["catalog"])
        await send(legacy, "catalog_queue", room=self.code, selection_id=0, queue_revision=2, items=[])
        await receive(legacy, "error")
        late, info = await self.enter("join_room", name="late", room=self.code)
        await self.guest.close()
        resumed, restored = await self.enter("resume_room", room=self.code, token=self.guest_info["token"])
        for result in info, restored:
            self.assertEqual(result["catalog"]["queue"], state["queue"])
            self.assertEqual(result["catalog"]["queue_revision"], 2)
        await send(self.host, "leave_room")
        cleared = await receive(resumed, "catalog_state", lambda m: m["catalog"].get("queue") == [])
        self.assertGreater(cleared["catalog"]["queue_revision"], 2)

    async def test_only_host_can_advance_current_epoch_once(self):
        self.assertIn(QUEUE, self.guest_info["capabilities"])
        await self.update([MEDIA, SECOND])
        number = await self.select()
        self.assertEqual(len(self.room.pending), 1)
        await self.start(number)
        args = dict(room=self.code, selection_id=number, queue_revision=self.room.queue_revision,
                    completed=True, version=self.room.version)
        for target, override in ((self.guest, {}), (self.host, {"version": 0}),
                                 (self.host, {"queue_revision": 0}), (self.host, {"completed": 1})):
            await send(target, "catalog_next", **dict(args, **override))
            await receive(target, "error")
        await send(self.host, "catalog_next", **args)
        changed = await receive(self.guest, "catalog_state", lambda m: m["catalog"]["selection_id"] == 2)
        self.assertEqual(changed["catalog"]["continues_from"], 1)
        self.assertTrue(changed["catalog"]["from_queue"])
        self.assertFalse(changed["catalog"]["started"])
        self.assertEqual(changed["catalog"]["queue"], [])
        self.assertEqual(changed["catalog"]["media"]["episode"], SECOND["episode"])
        await send(self.host, "catalog_next", **args)
        await receive(self.host, "error")
        self.assertEqual(self.room.selection_seq, 2)
        await self.start(2)
        await send(self.host, "catalog_next", room=self.code, selection_id=2, completed=True,
                   queue_revision=self.room.queue_revision, version=self.room.version)
        final = await receive(self.host, "sync_state", lambda m: not m["state"]["playing"])
        self.assertEqual(final["state"]["position"], SECOND["duration"])
        self.assertFalse(self.room.playing)

    async def test_clock_end_requires_elapsed_playback_not_a_seek_or_pause(self):
        number = await self.select()
        await self.start(number)
        duration = MEDIA["duration"]
        self.assertFalse(self.room.snapshot().get("clock_ended"))
        version = self.room.version
        self.room.updated_at -= duration + 3
        await send(self.host, "load")
        end = (await receive(self.host, "sync_state"))["state"]
        self.assertTrue(end.get("clock_ended"))
        self.assertEqual(end["version"], version)
        self.assertTrue(end["playing"])
        for kind, fields in [("seek", {"position": duration}),
                             ("seek_rel", {"duration": duration, "delta": 50}),
                             ("pause", {"position": duration})]:
            self.room.update(duration - 2, True)
            await send(self.host, kind, selection_id=number, **fields)
            state = (await receive(self.host, "sync_state"))["state"]
            self.assertFalse(state.get("clock_ended"))
            self.assertFalse(state["playing"])
            self.assertEqual(state["position"], duration)

    async def test_stall_replies_only_for_same_playing_version(self):
        self.assertIn(QUEUE, self.guest_info["capabilities"])
        number = await self.select()
        await self.start(number)
        waiting = [number, self.room.version]
        await send(self.guest, "sync_request", request_id="a", buffering_at=waiting)
        receipt = await receive(self.guest, "sync_receipt")
        self.assertEqual(receipt["request_id"], "a")
        self.assertEqual(set(receipt["state"]), {"server_time"})
        await send(self.host, "pause", position=10, selection_id=number)
        await receive(self.host, "sync_state")
        await send(self.guest, "sync_request", request_id="b", buffering_at=waiting)
        state = await receive(self.guest, "sync_state", lambda m: m.get("request_id") == "b")
        self.assertFalse(state["state"]["playing"])
        self.assertEqual(state["state"]["position"], 10)
