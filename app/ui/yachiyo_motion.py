"""Time-based channels for the 2D puppet. Units are seconds and design pixels."""
from dataclasses import dataclass
from math import exp, pi, sin, tau


WAVE_END = 1.78
TEAR_TURN_END = 2.96
STRETCH_START, STRETCH_END = 8., 11.25
CHIN_RISE = .48
ARM_BLEND = .28
GAZE_SETTLE, GAZE_RELEASE = .16, .24


def smooth(value):
    t = min(1., max(0., value))
    return t * t * (3. - 2. * t)


def pulse(t, start, peak, end):
    return smooth((t - start) / (peak - start)) * smooth((end - t) / (end - peak))


def eyelids(t):
    # Fast close, small hold, slower recovery. Occasionally blink twice.
    phase = t % 15.4
    for start in (3.61, 6.48, 6.76, 11.91):
        age = phase - start
        if 0 <= age < .24:
            return smooth(age / .075) * smooth((.24 - age) / .135)
    return 0.


def speaking_cues(text):
    """A short, silent speaking gesture. Keep punctuation, never retain the text."""
    at = 0.
    beats = []
    for char in text[:90] or '·' * 21:
        if at >= 4.8:
            break
        if char.isspace() or char in '，。！？、：；…,.!?:;—':
            at += .21 if char in '。！？…!?\n' else .115
        elif char not in '“”‘’「」《》()（）*_':
            span = (.19, .16, .21, .17, .165)[len(beats) % 5]
            opening = (.64, .95, .44, .78, .55, .88)[len(beats) % 6]
            # Coarse visual hints for silent text; no phoneme timings are available.
            if char in '哦喔噢呜我说唔嘟屋呼OoUu':
                rounding = .85
            elif char in '咦一你嘻耶嘿里咪EeIi':
                rounding = -.45
            else:
                rounding = 0.
            beats.append((at, span, opening, rounding))
            at += span
    return beats


def speech_shape(cues, age):
    """Blend neighbouring syllables, leaving actual gaps at punctuation."""
    for i, (start, span, opening, rounding) in enumerate(cues):
        if start <= age <= start + span:
            phase = (age - start) / span
            lead = .16 if i and abs(sum(cues[i-1][:2]) - start) < .001 else 0.
            tail = .16 if i+1 < len(cues) and abs(cues[i+1][0] - start - span) < .001 else 0.
            floor = lead + (tail - lead) * smooth(phase)
            emphasis = sin(pi * phase) ** 2
            return floor + (opening - floor) * emphasis, rounding * emphasis
    return 0., 0.


@dataclass
class Pose:
    time: float
    gaze_x: float
    gaze_y: float
    blink: float
    mouth: float
    joy: float
    worry: float
    think: float
    breath: float
    sway: float
    hair: float
    hug: float
    tilt: float
    nod: float
    cry: float = 0.
    wave: float = 0.
    flutter: float = 0.
    chin: float = 0.
    offer: float = 0.
    lean: float = 0.
    stretch: float = 0.
    rounding: float = 0.
    wipe: float = 0.
    dab: float = 0.
    turn: float = 0.


class Motion:
    def __init__(self):
        self.state = 'idle'
        self.started = 0.
        self.greeting = -10.
        self.tears = -10.
        self.cues = []
        self.duration = 0.
        self._previous = (0., 0.)
        self._target = (0., 0.)
        self._pointer_start = (0., 0., 0.)
        self._pointer_goal = (0., 0., 0.)
        self._moved = 0.
        self._held_pointer = (0., 0., 0.)
        self._state_end = -10.
        self._arm_start = -10.
        self._arm_from = (0.,) * 8

    def _rest_phase(self, now):
        return (now - max(self.started, self.greeting, self.tears)) % 31.

    def _arms(self, now):
        # Capture the current pose when interrupted, even half-way through a wave.
        age = now - self.started
        hello = now - self.greeting
        wave = smooth(hello / .37) * smooth((WAVE_END - hello) / .47)
        flutter = wave * sin((hello - .24) * 12.)
        # Lift the sleeve once, then make two small contacts before lowering it.
        tears = now - self.tears
        turn = smooth(tears / .66) * smooth((TEAR_TURN_END - tears) / .69)
        wipe = smooth((tears - .16) / .62) * smooth((2.65 - tears) / .65)
        dab = pulse(tears, .71, .99, 1.34) + .84 * pulse(tears, 1.47, 1.79, 2.1)
        available = (1. - wave) * (1. - wipe) * smooth((tears - 2.43) / .52)
        chin = available * smooth(age / CHIN_RISE) if self.state == 'thinking' else 0.
        stretch = 0.
        if self.state == 'idle':
            rest = self._rest_phase(now)
            stretch = smooth((rest - STRETCH_START) / .84) * smooth((STRETCH_END - rest) / .93)
        offer = 0.
        if self.state == 'speaking':
            span = min(self.duration, 2.3)
            offer = available * smooth(age / .32) * smooth((span - age) / .43)
        mix = smooth((now - self._arm_start) / ARM_BLEND)
        return tuple(a + (b - a) * mix for a, b in
                     zip(self._arm_from, (wave, flutter, chin, offer, stretch, wipe, dab, turn)))

    def _redirect_arms(self, now):
        self._held_pointer = self._gaze_input(now)
        self._arm_from = self._arms(now)
        self._arm_start = now

    def _mood(self, now):
        blend = smooth((now - self.started) / .38)
        return tuple(a + blend * (b - a) for a, b in zip(self._previous, self._target))

    def begin(self, state, now, text=''):
        self._redirect_arms(now)
        was_error = self.state == 'error'
        self._previous = self._mood(now)
        self._target = (float(state == 'thinking'), float(state == 'error'))
        self.state, self.started = state, now
        if state == 'error':
            self.cry(now)
        elif was_error or state in ('thinking', 'speaking'):
            self.tears = -10.
        self.cues = speaking_cues(text) if state == 'speaking' else []
        if state == 'speaking':
            self.duration = max(1., sum(self.cues[-1][:2]) + .18) if self.cues else 1.
        elif state == 'happy':
            self.duration = 1.8
            self.greet(now)
        else:
            self.duration = 0.

        # A held thinking pose is stationary after the chin lift. Speech keeps
        # animating after the offering arm drops. Qt clears duration on finish.
        if state in ('happy', 'speaking'):
            self._state_end = now + self.duration
        elif state == 'thinking':
            self._state_end = now + CHIN_RISE
        elif any(self._arm_from):
            self._state_end = now + ARM_BLEND
        else:
            self._state_end = min(now, self._state_end)

    def greet(self, now):
        # A click and an emotion event can describe the same greeting.
        if 0 <= now - self.greeting < WAVE_END:
            return
        self._redirect_arms(now)
        self.tears = -10.
        self.greeting = now

    def cry(self, now):
        self._redirect_arms(now)
        self.greeting = -10.
        self.tears = now

    def _pointer(self, now):
        k = exp(-max(0., now - self._moved) * 13.)
        return tuple(b + k * (a - b) for a, b in zip(self._pointer_start, self._pointer_goal))

    def look(self, now, pos=None):
        self._pointer_start = self._pointer(now)
        self._pointer_goal = (*pos, 1.) if pos is not None else (0., 0., 0.)
        self._moved = now

    def _gaze_input(self, now):
        """Keep receiving mouse events, but let the gesture direct the eyes."""
        end = max(self._state_end, self.greeting + WAVE_END, self.tears + TEAR_TURN_END)
        rest = self._rest_phase(now) if self.state == 'idle' else None
        if rest is not None and rest >= STRETCH_START:
            end = max(end, now - rest + STRETCH_END)

        if now < end:
            # Ease the gaze captured at the start towards centre. No live mouse
            # samples enter the pose until the last gesture has finished.
            x, y, follow = self._held_pointer
            weight = 1. - smooth((now - self._arm_start) / GAZE_SETTLE)
        else:
            x, y, follow = self._pointer(now)
            weight = smooth((now - end) / GAZE_RELEASE)
            if rest is not None and rest < STRETCH_START:
                weight *= smooth((STRETCH_START - rest) / GAZE_SETTLE)
        # At zero weight look straight ahead and suppress the idle glance too.
        return x * weight, y * weight, 1. - (1. - follow) * weight

    def sample(self, now):
        age = now - self.started
        greet = now - self.greeting
        tear_age = now - self.tears
        cry = smooth(tear_age / .46) * smooth((2.95 - tear_age) / .62)
        sob = pulse(tear_age, .5, .65, .87) + .8 * pulse(tear_age, 1.65, 1.78, 2.08)
        # Cheeks rise first. Reopen the eyes while the smile is still warm.
        joy = smooth(greet / .27) * smooth((1.68 - greet) / .65)
        squint = smooth((greet - .12) / .095) * smooth((.675 - greet) / .155)
        wave, flutter, chin, offer, stretch, wipe, dab, turn = self._arms(now)
        hug = cry * (.80 + .19 * sob)
        think, worry = self._mood(now)
        think *= 1. - max(wave, cry)
        worry *= 1. - max(wave, cry)
        breath = sin(tau * now / 3.9)
        sway = .65 * sin(tau * now / 5.6) + .3 * sin(tau * now / 3.85)
        bounce = pulse(greet, 0., .19, .46) + .5 * pulse(greet, .44, .61, .87)
        # Look at the speaker, glance up while considering, then settle back.
        x, y, following = self._gaze_input(now)
        drift = now % 10.6
        gx = (.44 * pulse(drift, 1.6, 1.82, 3.8) - .37 * pulse(drift, 6.62, 6.91, 8.))
        gx += think * (.62 + .13 * sin(now * 2.)) - worry * .38
        gy = .14 * sin(now * 1.57) - .69 * think + worry * .68
        attention = (1. - .95 * squint) * (1. - cry)
        gx = (.94 * x + (1. - following) * gx) * attention
        gy = (.84 * y + (1. - following) * gy) * attention
        spoken, rounding = speech_shape(self.cues, age)
        smile = .62 * pulse(greet, .025, .32, .92)
        mouth = (spoken + (1. - spoken) * smile) * (1. - cry)
        mouth += .49 * stretch * stretch * (1 - joy - cry) * (1 - mouth)
        lean = -3.1 * wave + .7 * flutter + 2.2 * chin - 1.8 * offer
        lean += stretch * 2. * sin(2.1 * now)
        tilt = 1.35 * sway + 2.9 * gx + 5. * think - 4. * worry - 7. * hug + 2. * bounce
        tilt -= 3. * wave
        nod = 2.6 * gy + 5. * worry - 10. * bounce + 3.1 * hug + 1.9 * mouth
        # Turn the shoulders under the bowed head. Roll toward the raised sleeve
        # just enough to keep both closed eyes visible, including on the second dab.
        lean += 3.8 * turn
        tear_tilt = -22.8 - 1.55 * dab - .6 * sob - .28 * sin(tear_age * 15.)
        tilt += turn * (tear_tilt - tilt)
        nod += turn * (10. + 2. * dab - 3. * sob)
        nod -= 9 * stretch
        hair = .38 * sin(tau * now / 5.6 - .8) + .17 * sin(now * 3.)
        hair += .39 * hug + .42 * sin(greet * 9.) * wave - .32 * gx
        return Pose(now, min(1., max(-1., gx)), min(1., max(-1., gy)),
                    max(eyelids(now), squint, smooth(cry / .55), stretch**2), mouth, joy, worry, think, breath, sway,
                    min(1., max(-1., hair)), hug, tilt, nod, cry,
                    wave, flutter, chin, offer, lean, stretch, rounding * (1. - cry), wipe, dab, turn)
