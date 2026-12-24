"""Fixed-clock checks for the face, using a blank offscreen surface."""
from dataclasses import replace
import unittest

from PySide6.QtGui import QImage, QPainter

from app.ui.yachiyo_head import _eye, _mouth
from app.ui.yachiyo_motion import Motion


def paint(pose, feature):
    surface = QImage(200, 180, QImage.Format_ARGB32_Premultiplied)
    surface.fill(0)
    p = QPainter(surface)
    try:
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(100, 90)
        p.scale(2, 2)
        if feature == 'eye':
            p.translate(-343, -308)
            _eye(p, pose, -1)
        else:
            p.translate(-278, -369)
            _mouth(p, pose)
    finally:
        p.end()
    return surface


class FaceTest(unittest.TestCase):
    def test_smiling_eyes_reopen_before_the_wave_ends(self):
        m = Motion()
        m.greet(0.)
        peak, warm = m.sample(.45), m.sample(1.05)
        self.assertEqual(peak.joy, 1.)
        self.assertEqual(warm.wave, 1.)
        self.assertGreater(warm.joy, .5)
        self.assertNotEqual(paint(peak, 'eye'), paint(warm, 'eye'))
        self.assertGreater(peak.mouth, warm.mouth)
        self.assertLess(warm.mouth, .1)

    def test_two_nearby_greetings_do_not_reset_the_smile(self):
        m = Motion()
        m.greet(0.)
        before = m.sample(.16)
        m.greet(.16)
        after = m.sample(.16)
        self.assertAlmostEqual(before.joy, after.joy)
        self.assertAlmostEqual(before.mouth, after.mouth)

    def test_tiny_mouth_change_does_not_switch_drawings(self):
        pose = Motion().sample(0.)
        a, b = [paint(replace(pose, mouth=v), 'mouth') for v in (.0649, .0651)]
        self.assertLess(sum(abs(x-y) for x,y in zip(bytes(a.bits()), bytes(b.bits()))), 2000)

    def test_speech_joins_syllables_but_pauses_at_a_comma(self):
        m = Motion()
        m.begin('speaking', 0., '你好，今天')
        _, second, third = m.cues[:3]
        self.assertGreater(m.sample(second[0]).mouth, .06)
        self.assertEqual(m.sample((second[0]+second[1]+third[0])/2).mouth, 0.)
        self.assertEqual(m.sample(m.duration).mouth, 0.)

    def test_speaking_rounds_the_lips_then_releases_at_a_pause(self):
        m = Motion()
        m.begin('speaking', 0., '呜，咦')
        rounded = m.sample(.095)
        self.assertGreater(rounded.rounding, .6)
        self.assertEqual(m.sample(.245).rounding, 0.)
        self.assertLess(m.sample(m.cues[1][0] + .08).rounding, 0.)
        self.assertEqual(m.sample(m.duration).rounding, 0.)

    def test_smile_does_not_mute_ongoing_speech(self):
        m = Motion()
        m.begin('speaking', 0., '欢迎回来啦')
        m.greet(0.)
        self.assertGreater(m.sample(.27).mouth, m.sample(.35).mouth + .15)

    def test_reopening_during_a_wave_does_not_restore_mouse_tracking(self):
        m = Motion()
        m.greet(0.)
        m.look(.5, (.8, -.3))
        self.assertEqual(m.sample(.36).blink, 1.)
        self.assertEqual(m.sample(1.05).blink, 0.)
        for t in (1.05, 1.60, 1.77, 1.78):
            pose = m.sample(t)
            self.assertEqual((pose.gaze_x, pose.gaze_y), (0., 0.))
        self.assertTrue(0. < m.sample(1.88).gaze_x < .7)
        self.assertGreater(m.sample(2.1).gaze_x, .7)

    def test_mouse_input_waits_for_the_whole_gesture(self):
        for name, start, end in [('cry', 0., 2.96), ('stretch', 8., 11.25),
                                 ('stretch', 39., 42.25), ('thinking', 0., .48),
                                 ('speaking', 0., None)]:
            with self.subTest(name=name, start=start):
                m = Motion()
                if name == 'cry':
                    m.cry(0.)
                elif name != 'stretch':
                    m.begin(name, 0., '这句话要比摊手的动作更长一点，读完再恢复。')
                stop = end or m.duration
                m.look(start + .05, (1., -.8))
                for t in (start + .25, stop - .12, stop - .01):
                    pose = m.sample(t)
                    self.assertEqual((pose.gaze_x, pose.gaze_y), (0., 0.))
                m.look(stop - .005, (-1., .8))
                self.assertLess(m.sample(stop + .35).gaze_x, -.85)
                self.assertGreater(m.sample(stop + .35).gaze_y, .6)

    def test_pointer_changes_during_interrupted_actions_do_not_move_head_or_eyes(self):
        a, b = Motion(), Motion()
        for m in (a, b):
            m.look(0., (.85, .65))
            before = m.sample(.5)
            m.cry(.5)
            self.assertAlmostEqual(m.sample(.5).gaze_x, before.gaze_x)
        for i in range(140):
            t = .5 + i/60.
            if i == 30:
                a.greet(t)
                b.greet(t)
            a.look(t, ((-1.)**i, .6))
            b.look(t, (1., -.8))
            if t <= 2.78:
                self.assertEqual(a.sample(t), b.sample(t), t)
        self.assertGreater(b.sample(3.1).gaze_x, .8)

    def test_speech_end_callback_and_pointer_leave_do_not_replay_stale_gaze(self):
        m = Motion()
        m.begin('speaking', 0., '你好')
        m.look(.5, (1., 1.))
        end = m.duration
        m.duration = 0.
        m.begin('idle', end)
        self.assertEqual(m.sample(end).gaze_x, 0.)
        self.assertGreater(m.sample(end + .3).gaze_x, .8)
        m.cry(end + .5)
        m.look(end + 2.)
        self.assertLess(abs(m.sample(end + 4.).gaze_x), .01)

    def test_resting_smile_has_two_strokes_that_join_for_speech(self):
        idle = Motion().sample(0.)
        rest = paint(idle, 'mouth')
        speech = paint(replace(idle, mouth=.55), 'mouth')

        def has_ink(image, x):
            return any(image.pixelColor(x, y).alpha() > 80 for y in range(60, 120))

        self.assertTrue(has_ink(rest, 82) and has_ink(rest, 122))
        self.assertFalse(has_ink(rest, 102))
        self.assertTrue(has_ink(speech, 102))

    def test_closed_lid_hides_the_iris_at_both_gaze_extremes(self):
        pose = Motion().sample(0.)
        for blink in (0., .5, 1.):
            left, right = (paint(replace(pose, blink=blink, gaze_x=g), 'eye') for g in (-1., 1.))
            self.assertEqual(left == right, blink == 1.)

    def test_catchlight_is_visible_inside_the_iris_until_the_lid_closes(self):
        pose = Motion().sample(0.)

        def bright_pixels(blink):
            image = paint(replace(pose, blink=blink), 'eye')
            # Central upper iris, excluding the bright sclera and lower rim.
            return sum(min(image.pixelColor(x, y).getRgb()) >= 232
                       for x in range(73, 99) for y in range(75, 96))

        self.assertGreater(bright_pixels(0.), 80)
        self.assertEqual(bright_pixels(1.), 0)

    def test_closed_smile_lifts_the_corners_but_normal_blinks_do_not(self):
        m = Motion()
        m.greet(0.)
        smile = m.sample(.36)
        closed = paint(smile, 'mouth')
        opened = paint(replace(smile, blink=0.), 'mouth')
        def corner_height(image):
            return min(y for y in range(image.height()) for x in range(57, 69)
                       if image.pixelColor(x, y).alpha() > 80)
        self.assertLess(corner_height(closed), corner_height(opened))
        resting = replace(smile, joy=0.)
        self.assertEqual(paint(resting, 'mouth'), paint(replace(resting, blink=0.), 'mouth'))
