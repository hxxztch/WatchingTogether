from array import array
from enum import Enum
from pathlib import Path
import random
import unittest

from app.voice_buffer import VoiceBuffer
from app.voice_protocol import mix_pcm, pack, unpack
from app.ui.voice import audio_enum_equal


class VoiceQualityTests(unittest.TestCase):
    def test_enum_aliases_compare_by_value(self):
        old = Enum('Error', {'NoError': 0})
        new = Enum('Error', {'NoError': 0, 'IOError': 1})
        self.assertNotEqual(old.NoError, new.NoError)
        self.assertTrue(audio_enum_equal(old.NoError, new.NoError))
        self.assertFalse(audio_enum_equal(old.NoError, new.IOError))

    def test_silent_members_do_not_attenuate_speech_and_peaks_are_limited(self):
        speech = array('h', [10000] * 960).tobytes()
        self.assertEqual(mix_pcm([speech] + [bytes(1920)] * 4), speech)
        samples = array('h')
        samples.frombytes(mix_pcm([speech] * 5))
        self.assertEqual(max(samples), 30000)

    def test_sequence_gap_requests_plc_and_large_gap_resets_decoder(self):
        buffer = VoiceBuffer()
        buffer.put(0, b'first', 10)
        self.assertEqual(buffer.take(.05), b'first')
        buffer.put(.06, b'next', 12)
        self.assertEqual(buffer.take(.06), b'')
        self.assertEqual(buffer.take(.08), b'next')
        buffer.put(.09, b'after outage', 50)
        self.assertEqual(buffer.take(.10), b'after outage')
        self.assertTrue(buffer.needs_reset)

    def test_framing_rejects_nonfinite_and_truncated_timestamps(self):
        self.assertEqual(unpack(pack(1, 2, 3.5, b'audio')), (1, 2, 3.5, b'audio'))
        for packet in (b'bad', pack(1, 2, float('nan'), b'audio')):
            with self.assertRaises(ValueError):
                unpack(packet)

    def test_capture_deadline_applies_while_waiting_in_playback_buffer(self):
        buffer = VoiceBuffer()
        buffer.put(1, b'nearly expired', 1, expires=1.01)
        self.assertIsNone(buffer.take(1.02))
        self.assertEqual(buffer.dropped, 1)

    @unittest.skipUnless((Path(__file__).resolve().parents[1] / 'tools/speexdsp/Library/bin/speexdsp.dll').is_file(), 'Native speech component not downloaded')
    def test_native_echo_processing_attenuates_known_reference(self):
        from app.voice_processing import SpeechProcessor
        processor = SpeechProcessor()
        rng = random.Random(17)
        before = after = 0
        try:
            for i in range(200):
                ref = array('h', (rng.randrange(-8000, 8000) for _ in range(960)))
                echo = array('h', (int(x * .6) for x in ref))
                result = array('h')
                result.frombytes(processor.process(echo.tobytes(), reference=ref.tobytes()))
                if i >= 150:
                    before += sum(x*x for x in echo)
                    after += sum(x*x for x in result)
            self.assertLess(after, before * .25)
        finally:
            processor.close()
