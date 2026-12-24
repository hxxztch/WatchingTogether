"""Check which hand moves and what happens to the toy in local body space."""
import unittest
from dataclasses import replace
from unittest.mock import patch

from PySide6.QtGui import QPainter, QPicture

from app.ui import ai_pet, yachiyo_head, yachiyo_body as body
from app.ui.yachiyo_motion import Motion


def capture(pose):
    """Collect the toy and palm transforms without comparing rasterized pixels."""
    picture = QPicture()
    painter = QPainter(picture)
    parts = []

    def record(name):
        return lambda p, *args: parts.append((name, p.worldTransform()))

    try:
        with patch.object(body, '_grip', record('grip')), \
                patch.object(body, '_open_hand', record('open')), \
                patch.object(body, '_octopus', record('toy')):
            body._plush(painter, pose)
            body._arm(painter, pose, False)
            body._arm(painter, pose, True)
    finally:
        painter.end()
    return parts


class GreetingTest(unittest.TestCase):
    def test_wave_keeps_the_supporting_arm_and_toy_in_the_cradle(self):
        motion = Motion()
        motion.greet(0.)
        for frame in range(121):
            pose = motion.sample(frame / 60.)
            # The existing one-handed offering pose provides the grip reference.
            reference = replace(pose, offer=pose.wave, wave=0., flutter=0.)
            parts = capture(pose)
            self.assertEqual(parts[:2], capture(reference)[:2], frame)
            self.assertEqual(parts[2][0], 'open' if pose.wave > .45 else 'grip', frame)

    def test_repeat_does_not_move_the_supporting_wrist_with_flutter(self):
        motion = Motion()
        motion.begin('happy', 0.)
        motion.greet(.55)
        for t in (.55, .65, .9, 1.5):
            pose = motion.sample(t)
            front = capture(replace(pose, flutter=1.))
            back = capture(replace(pose, flutter=-1.))
            self.assertEqual([name for name, _ in front], ['toy', 'grip', 'open'])
            self.assertEqual(front[:2], back[:2])
            self.assertNotEqual(front[2], back[2])

    def test_idle_stretch_still_opens_both_hands(self):
        parts = capture(Motion().sample(9.))
        self.assertEqual([name for name, _ in parts], ['toy', 'open', 'open'])


class CryingTest(unittest.TestCase):
    def test_wipe_lifts_one_wrist_and_keeps_the_plush_supported(self):
        motion = Motion()
        motion.cry(0.)
        for t in (.4, .85, 1.5, 1.9, 2.33):
            pose = motion.sample(t)
            parts = capture(pose)
            reference = replace(pose, offer=pose.wipe, wipe=0., dab=0.)
            self.assertEqual(parts[:2], capture(reference)[:2])
            self.assertEqual(parts[1][0], 'grip')
            self.assertGreater(parts[1][1].dy(), 580)
            self.assertLess(parts[2][1].dy(), parts[1][1].dy())
        self.assertLess(capture(motion.sample(.9))[2][1].dy(), 385)

    def test_chin_stays_over_the_neck_during_turn_and_recovery(self):
        motion = Motion()
        motion.cry(0.)
        # Capture the actual two paint transforms, including the shoulder shear.
        for frame in range(91):
            pose = motion.sample(frame / 30.)
            picture = QPicture()
            painter = QPainter(picture)
            frames = {}
            try:
                with patch.object(body, '_torso', lambda p, _: frames.update(torso=p.worldTransform())), \
                        patch.object(yachiyo_head, '_face', lambda p, _: frames.update(face=p.worldTransform())):
                    ai_pet.draw_character(painter, pose)
            finally:
                painter.end()
            chin = frames['face'].map(277. - 16 * pose.turn, 401.)
            local_x, local_y = frames['torso'].inverted()[0].map(*chin)
            # The straps start at x=238 and 315. Leave space on both sides.
            self.assertLess(abs(local_x - 278.), 14., frame)
            self.assertTrue(396 < local_y < 423, (frame, local_y))

    def test_turn_settles_before_the_first_dab_and_releases_after_lowering(self):
        motion = Motion()
        motion.cry(0.)
        self.assertEqual(motion.sample(0.).turn, 0.)
        for t in (.98, 1.79):
            pose = motion.sample(t)
            self.assertEqual(pose.turn, 1.)
            # Match the oblique eye line while keeping both eyelids in view.
            self.assertTrue(-18 < pose.tilt + pose.lean + 7.55 < -8)
            self.assertEqual(pose.blink, 1.)
        self.assertGreater(motion.sample(2.45).turn, motion.sample(2.45).wipe)
        self.assertEqual(motion.sample(3.).turn, 0.)

    def test_two_dabs_and_release(self):
        m = Motion()
        m.cry(0.)
        self.assertEqual(m.sample(.1).wipe, 0.)
        first, pause, second = (m.sample(t) for t in (1., 1.38, 1.81))
        self.assertGreater(first.dab, pause.dab + .5)
        self.assertGreater(second.dab, pause.dab + .5)
        self.assertNotEqual(capture(first)[2], capture(pause)[2])
        self.assertEqual(m.sample(2.8).wipe, 0.)
        self.assertEqual(capture(m.sample(3.)), capture(Motion().sample(3.)))

    def test_interrupted_wipe_blends_into_a_wave(self):
        m = Motion()
        m.cry(0.)
        before = m.sample(1.)
        m.greet(1.)
        after = m.sample(1.)
        self.assertEqual(before.turn, after.turn)
        self.assertEqual(m.sample(1.5).turn, 0.)
        self.assertEqual((before.wipe, before.dab), (after.wipe, after.dab))
        for frame in range(30):
            pose = m.sample(1. + frame/60.)
            self.assertLessEqual(pose.wave + pose.wipe, 1.00001)
        self.assertEqual(m.sample(1.5).wave, 1.)
        self.assertEqual(m.sample(1.5).wipe, 0.)


if __name__ == '__main__':
    unittest.main()
