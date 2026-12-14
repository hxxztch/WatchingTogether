"""SpeexDSP speech processing, owned and used on the audio UI thread only."""
import ctypes as c
from pathlib import Path
import sys
import time

from app.voice_codec import RATE, SAMPLES


class SpeechProcessor:
    def __init__(self):
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
        relative = 'tools/speexdsp/speexdsp.dll' if getattr(sys, 'frozen', False) else 'tools/speexdsp/Library/bin/speexdsp.dll'
        self.lib = c.CDLL(str(root / relative))
        self.echo = self.preprocess = None
        signatures = {
            'speex_echo_state_init': (c.c_void_p, [c.c_int, c.c_int]),
            'speex_echo_state_destroy': (None, [c.c_void_p]),
            'speex_echo_ctl': (c.c_int, [c.c_void_p, c.c_int, c.c_void_p]),
            'speex_echo_capture': (None, [c.c_void_p, c.c_void_p, c.c_void_p]),
            'speex_echo_playback': (None, [c.c_void_p, c.c_void_p]),
            'speex_echo_cancellation': (None, [c.c_void_p, c.c_void_p, c.c_void_p, c.c_void_p]),
            'speex_preprocess_state_init': (c.c_void_p, [c.c_int, c.c_int]),
            'speex_preprocess_state_destroy': (None, [c.c_void_p]),
            'speex_preprocess_ctl': (c.c_int, [c.c_void_p, c.c_int, c.c_void_p]),
            'speex_preprocess_run': (c.c_int, [c.c_void_p, c.c_void_p]),
        }
        for name, (result, arguments) in signatures.items():
            fn = getattr(self.lib, name)
            fn.restype, fn.argtypes = result, arguments
        try:
            self.echo = self.lib.speex_echo_state_init(SAMPLES, RATE // 5)
            self.preprocess = self.lib.speex_preprocess_state_init(SAMPLES, RATE)
            if not self.echo or not self.preprocess:
                raise OSError('Speech processing initialization failed')
            rate = c.c_int(RATE)
            if self.lib.speex_echo_ctl(self.echo, 24, c.byref(rate)):
                raise OSError('Speech processing rate setup failed')
            # Denoise, conservative AGC, and residual voice echo suppression.
            for request, value in ((0, 1), (18, -20), (2, 1), (46, 8000), (30, 12), (26, 6), (28, 30)):
                number = c.c_int(value)
                if self.lib.speex_preprocess_ctl(self.preprocess, request, c.byref(number)):
                    raise OSError('Speech processing setup failed')
            if self.lib.speex_preprocess_ctl(self.preprocess, 24, self.echo):
                raise OSError('Echo processing setup failed')
        except Exception:
            self.close()
            raise
        self.last_playback = 0.0

    @staticmethod
    def samples(pcm):
        if len(pcm) != SAMPLES * 2:
            raise ValueError('Invalid speech processing frame')
        return (c.c_int16 * SAMPLES).from_buffer_copy(pcm)

    def playback(self, pcm):
        self.lib.speex_echo_playback(self.echo, self.samples(pcm))
        self.last_playback = time.monotonic()

    def process(self, pcm, reference=None):
        source = self.samples(pcm)
        output = (c.c_int16 * SAMPLES)()
        if reference is not None:
            self.lib.speex_echo_cancellation(self.echo, source, self.samples(reference), output)
        elif time.monotonic() - self.last_playback < .2:
            self.lib.speex_echo_capture(self.echo, source, output)
        else:
            output = source
        self.lib.speex_preprocess_run(self.preprocess, output)
        return bytes(output)

    def close(self):
        if self.preprocess:
            self.lib.speex_preprocess_state_destroy(self.preprocess)
            self.preprocess = None
        if self.echo:
            self.lib.speex_echo_state_destroy(self.echo)
            self.echo = None
