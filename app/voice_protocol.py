"""Negotiated voice framing; timestamps use the relay's monotonic clock."""
import math
import struct

PROTOCOL = 2
HEADER = struct.Struct('!IId')  # encoder session, sequence, capture time
MAX_AGE = .30


def pack(session, sequence, timestamp, audio):
    return HEADER.pack(session, sequence, timestamp) + audio


def unpack(frame):
    if not HEADER.size < len(frame) <= HEADER.size + 256:
        raise ValueError('Invalid voice frame size')
    session, sequence, timestamp = HEADER.unpack_from(frame)
    if not math.isfinite(timestamp):
        raise ValueError('Invalid voice timestamp')
    return session, sequence, timestamp, frame[HEADER.size:]


def mix_pcm(frames):
    """Preserve speech level when other members send silence; limit peaks."""
    from array import array
    if not frames:
        return bytes(1920)
    mixed = [0] * 960
    for pcm in frames:
        samples = array('h')
        samples.frombytes(pcm)
        if len(samples) != 960:
            continue
        for i, sample in enumerate(samples):
            mixed[i] += sample
    peak = max(1, max(abs(sample) for sample in mixed))
    gain = min(1.0, 30000 / peak)
    return array('h', (int(sample * gain) for sample in mixed)).tobytes()
