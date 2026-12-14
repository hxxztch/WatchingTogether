"""Ephemeral audio streams tied to live room memberships."""
import asyncio
import logging
import json
import secrets
import time
from dataclasses import dataclass

from websockets.exceptions import ConnectionClosed
from app.voice_protocol import pack, unpack, MAX_AGE

VOICE_LIMIT = 6
MAX_FRAME = 256


@dataclass
class Stream:
    slot: int
    queue: asyncio.Queue
    task: asyncio.Task
    protocol: int = 1


class VoiceRelay:
    def __init__(self):
        self.tickets = {}
        self.streams = {}

    def issue(self, member):
        self.revoke(member)
        ticket = secrets.token_urlsafe(32)
        self.tickets[ticket] = member
        member.voice_ticket = ticket
        return ticket

    def revoke(self, member):
        ticket = getattr(member, 'voice_ticket', None)
        self.tickets.pop(ticket, None)
        stream = self.streams.pop(ticket, None)
        if stream:
            stream.task.cancel()
        member.voice_ticket = None

    async def _write(self, ws, queue):
        while True:
            created, frame = await queue.get()
            if time.monotonic() - created < .12:
                try:
                    await asyncio.wait_for(ws.send(frame), .8)
                except asyncio.TimeoutError:
                    logging.info('Voice relay send stalled; closing only the voice connection')
                    await ws.close(1011)
                    return

    async def handle(self, ws, room):
        stream = None
        ticket = None
        tasks = []
        try:
            ticket = await asyncio.wait_for(ws.recv(), 3)
            protocol = 1
            if isinstance(ticket, str) and ticket.startswith('{'):
                auth = json.loads(ticket)
                if not isinstance(auth, dict) or auth.get('protocol') != 2:
                    await ws.close(1008)
                    return
                ticket, protocol = auth.get('ticket'), 2
            member = self.tickets.get(ticket) if isinstance(ticket, str) else None
            if not member or member.peer is None or room.members.get(member.token) is not member:
                await ws.close(1008)
                return
            slots = {item.slot for item in self.streams.values()}
            slot = next((i for i in range(VOICE_LIMIT) if i not in slots), None)
            if slot is None or ticket in self.streams:
                await ws.close(1013)
                return
            stream = Stream(slot, asyncio.Queue(maxsize=VOICE_LIMIT * 3), asyncio.current_task(), protocol)
            self.streams[ticket] = stream
            await ws.send(json.dumps({'type': 'ready', 'protocol': 2}) if protocol == 2 else 'ready')
            tasks = [asyncio.create_task(self._write(ws, stream.queue)),
                     asyncio.create_task(self._read(ws, ticket, slot, protocol))]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        except (ConnectionClosed, asyncio.TimeoutError, ValueError, TypeError):
            pass
        finally:
            if stream is not None and self.streams.get(ticket) is stream:
                del self.streams[ticket]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await ws.close()

    async def _read(self, ws, ticket, slot, protocol=1):
        allowance = 15
        last = time.monotonic()
        last_clock = 0
        legacy_session = secrets.randbits(32)
        legacy_sequence = 0
        async for frame in ws:
            now = time.monotonic()
            allowance = min(15, allowance + (now - last) * 55)
            last = now
            if protocol == 2 and isinstance(frame, str):
                try:
                    request = json.loads(frame)
                    nonce = request.get('nonce')
                    if request.get('type') != 'clock' or not isinstance(nonce, int) or not 0 <= nonce < 2**32:
                        raise ValueError()
                except (ValueError, AttributeError):
                    await ws.close(1008)
                    return
                if now - last_clock >= 1:
                    last_clock = now
                    await ws.send(json.dumps({'type': 'clock', 'nonce': nonce, 'time': now}))
                continue
            if not isinstance(frame, bytes) or not 1 <= len(frame) <= MAX_FRAME + (16 if protocol == 2 else 0):
                await ws.close(1008)
                return
            if allowance < 1:
                continue
            allowance -= 1
            if protocol == 2:
                try:
                    session, sequence, captured, audio = unpack(frame)
                except ValueError:
                    await ws.close(1008)
                    return
                if not -.10 <= now - captured <= MAX_AGE:
                    continue
            else:
                audio = frame
                frame = pack(legacy_session, legacy_sequence, now, frame)
                legacy_sequence = (legacy_sequence + 1) & 0xffffffff
            for key, target in self.streams.items():
                if key != ticket:
                    if target.queue.full():
                        target.queue.get_nowait()
                    payload = frame if target.protocol == 2 else audio
                    target.queue.put_nowait((now, bytes([slot]) + payload))
