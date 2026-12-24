"""Layered cel artwork for the young Yachiyo avatar, in 568-unit portrait space."""

from functools import lru_cache
from math import sin

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient,
)

_INK = "#242140"
_LINE = "#344063"
_HAIR = "#eef7ff"
_WHITE = "#ffffff"


@lru_cache(maxsize=256)
def _color(value):
    return QColor(value)


def _ramp(gradient, stops):
    for offset, color in stops:
        gradient.setColorAt(offset, _color(color))
    return QBrush(gradient)


def _linear(x, y, x2, y2, *stops):
    return _ramp(QLinearGradient(x, y, x2, y2), stops)


def _glow(x, y, radius, *stops):
    return _ramp(QRadialGradient(x, y, radius), stops)


@lru_cache(maxsize=768)
def _path(start, *segments):
    """Pairs are endpoints. Four and six coordinates specify quadratic and cubic curves."""
    result = QPainterPath()
    result.moveTo(*start)
    for coords in segments:
        if len(coords) == 6:
            result.cubicTo(*coords)
        elif len(coords) == 4:
            result.quadTo(*coords)
        else:
            result.lineTo(*coords)
    return result


@lru_cache(maxsize=64)
def _pen(color, width):
    if not color:
        return Qt.PenStyle.NoPen
    return QPen(_color(color), width, Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def _paint(p, fill, outline=None, width=2):
    p.setPen(_pen(outline, width))
    if isinstance(fill, str):
        fill = _color(fill)
    p.setBrush(fill if fill is not None else Qt.BrushStyle.NoBrush)


def _cel(p, fill, *points, line=None, w=2):
    _paint(p, fill, line, w)
    p.drawPath(_path(*points))


def _stroke(p, line, width, *points):
    _cel(p, None, *points, line=line, w=width)


def _oval(p, fill, x, y, rx, ry, line=None, w=2):
    _paint(p, fill, line, w)
    p.drawEllipse(QPointF(x, y), rx, ry)


def _loop(p):
    # A single bent lock wrapped around an open centre.
    silver = "#bfd4f0"
    _cel(p, silver, (129, 147), (88, 135, 86, 43, 135, 14),
         (183, -13, 251, 11, 251, 82), (226, 104),
         (224, 49, 199, 35, 169, 39), (124, 44, 119, 113, 160, 132),
         (129, 147), line=_INK, w=2.55)
    _cel(p, "#8ba0ce", (131, 82), (137, 22, 208, 14, 223, 73),
         (206, 26, 143, 23, 131, 82))
    _cel(p, "#8493be", (120, 93), (121, 116, 136, 127, 155, 131),
         (130, 143), (116, 130, 120, 93))
    _cel(p, _WHITE, (107, 120), (85, 41, 146, -18, 210, 14),
         (158, 1, 118, 30, 110, 81), (107, 70), (103, 93, 107, 120))
    _cel(p, "#99b8e1", (207, 16), (245, 31, 245, 81, 245, 81),
         (226, 99), (223, 79, 223, 70), (228, 33, 207, 16))
    _cel(p, _LINE, (192, 14), (213, 20, 223, 43, 222, 68),
         (218, 44, 211, 30, 192, 14))
    _stroke(p, _LINE, 2, (220, 28), (228, 42, 225, 61))
    _stroke(p, _LINE, 2, (111, 121), (109, 98, 126, 72))
    _stroke(p, _LINE, 1.7, (126, 133), (118, 111, 124, 86))


def _tail(p, swing, *, lit=False):
    # Local right-hand ponytail. The inner pink layer follows the outer one.
    d = swing * 13
    k = swing * 19
    rose = _linear(418, 213, 462, 443, (0, "#7783ba"), (.34, "#bf9cce"),
                   (.64, "#efb9d5"), (1, "#df9fbe"))
    _cel(p, rose, (404, 149), (469, 174, 533+d, 374, 472+d, 437),
         (463+d, 441, 454+d, 440), (469+d, 425, 470+d, 397),
         (464+d, 432, 445+d, 442), (422+d, 446, 409+d, 439),
         (423+d, 413, 429+d, 380, 428, 354), (422+d, 402, 396+d, 433),
         (380+d, 431), (417, 341, 378, 240, 404, 149), line=_INK, w=2.55)
    _cel(p, "#9d81af", (405, 173), (408, 262, 441, 326, 451, 345),
         (440, 331, 421, 298), (425, 352, 415+d, 385, 391+d, 425),
         (423, 344, 391, 228, 405, 173))
    _cel(p, "#c081a8", (432, 346), (440+d, 381, 437+d, 417, 422+d, 441),
         (412+d, 438), (423+d, 417, 431+d, 383, 432, 346))
    _stroke(p, "#674064", 2, (457, 363), (463+d, 406, 446+d, 440))
    _stroke(p, "#674064", 1.6, (476+d, 381), (478+d, 416, 464+d, 438))
    _cel(p, "#bed4f1",
         (377, 154), (404, 122, 425, 123, 439, 143),
         (478, 200, 508+k, 320, 505+k, 394), (502+k, 424, 499+k, 429),
         (501+k, 357, 453, 287, 420, 236), (399, 269, 377, 154),
         line=_INK, w=2.55)
    _cel(p, "#8ea0cf", (420, 157), (442, 218, 475+k, 312, 498+k, 358),
         (476+k, 302, 445, 271, 416, 223))
    if lit:
        _cel(p, "#fffaf3", (435, 147), (481, 217, 496+k, 311, 500+k, 349),
             (476+k, 249, 464, 206, 435, 147))
    _stroke(p, _LINE, 2, (456, 265), (493+k, 314, 503+k, 370))
    _stroke(p, _LINE, 1.7, (425, 245), (435, 274, 447, 325))


def _pins(p, tilt):
    p.save()
    p.translate(167, 154)
    p.rotate(tilt)
    p.translate(-167, -154)
    for high, mid, tip, end, edge, base, rhombus in (
        ((191, 128), (86, 152), (77, 164), (92, 179), (185, 151),
         (188, 140), ((78, 166), (63, 161), (58, 178), (72, 186))),
        ((184, 154), (84, 199), (76, 214), (95, 225), (174, 178),
         (180, 165), ((78, 217), (60, 213), (58, 232), (77, 237))),
    ):
        gold = _linear(*mid, *end, (0, "#fff2c4"), (.38, "#dfbd80"),
                       (.55, "#d4b177"), (1, "#ad865c"))
        _cel(p, gold, high, mid, tip, end, edge, high, line=_INK, w=2.35)
        _cel(p, "#ffe8a0", high, mid, tip, base)
        _stroke(p, "#fffae4", 1.8, (mid[0]+1, mid[1]+2), (high[0], high[1]+2))
        a, b, c, d = rhombus
        _cel(p, "#f1cb80", a, b, c, d, a, line=_INK, w=2.2)
        _cel(p, "#b07c4c", a, c, d)
        _stroke(p, "#fff6ce", 1.7, (b[0]+1, b[1]+2), (c[0]+2, c[1]-3))
    p.restore()


def _back(p, pose):
    _loop(p)
    p.save()
    p.translate(638 - 12*pose.turn, 43 - 8*pose.turn)
    p.scale(-.99, 1)
    _loop(p)
    p.restore()
    # The right knot sits lower, so its base shows above the hairpin.
    _cel(p, "#9db1dd", (454, 179), (467, 180, 482, 175, 495, 163),
         (489, 178, 489, 194, 493, 205), (452, 197),
         line=_LINE, w=2.3)
    _tail(p, pose.hair)
    p.save()
    p.translate(602, -7)
    p.scale(-1, .97)
    _tail(p, -pose.hair, lit=True)
    p.restore()
    _pins(p, pose.hair * 1.3)
    p.save()
    p.translate(612, 51 + 17 * pose.turn)
    p.scale(-.98, 1)
    p.rotate(-5)
    _pins(p, -pose.hair * 1.3)
    p.restore()


def _iris(p, pose, side):
    """Keep the catchlights inside the lid clip, with a cool reflected crescent below."""
    p.save()
    p.translate(side * pose.gaze_x * 5.8, -.4 + pose.gaze_y * 4.)
    p.scale(side, 1)  # Keep the light source on the same side in both eyes.
    iris = _linear(0, -19, 0, 20, (0, "#2c284a"), (.36, "#53528b"),
                   (.65, "#578fbd"), (1, "#8edde1"))
    _oval(p, iris, 0, 0, 18.8, 20.4, "#2a2949", 1.85)
    _cel(p, "#454477", (-17.8, -3), (-12, -22, 12, -24, 18, -3),
         (13, -5, 9, -5), (3, -1), (-5, -3), (-12, 1, -17.8, -3))
    _oval(p, _linear(0, -13, 0, 10, (0, "#292441"), (1, "#4c5389")),
          -.6, -2.8, 8.2, 12.8)
    _cel(p, "#73dadd", (-15.7, 8), (-10, 10, -5, 13, 2, 10),
         (8, 7, 11, 12, 15.7, 8), (11, 23, -10, 24, -15.7, 8))
    _cel(p, "#bffbf1", (-11, 14), (-6, 16, 4, 13, 10, 14),
         (5, 19, -5, 19, -11, 14))
    _cel(p, "#979ddb", (9, -4), (14, -6, 16, -3, 15, 1),
         (12, 2), (10, 1, 9, -4))
    p.restore()


def _catchlights(p, pose, side):
    # The light lies above the lid shadow and travels less than the iris.
    p.save()
    p.scale(side, 1)
    p.translate(4.3 * pose.gaze_x, -.4 + 2.9 * pose.gaze_y)
    _oval(p, "#84d0dfff", -7.5, -5.6, 6.15, 5.25)
    _oval(p, "#fffefa", -8.1, -5., 4.65, 4.15)
    _oval(p, "#ffffff", -1.9, -9.8, 1.45, 1.5)
    _oval(p, "#f1ffff", 11.8, 6.7, 2.45, 2.35)
    p.restore()


def _tear(p, pose, side):
    amount = max(0., (pose.cry - .45) / .55)
    if not amount:
        return
    p.save()
    p.setOpacity(p.opacity() * min(1., 2 * amount))
    p.translate(-10 + (6 if side > 0 else 1)*pose.turn, 9)
    p.scale(.76 + .24 * amount, amount)
    # The near drop compresses against the knuckles and gathers again on release.
    contact = pose.dab if side < 0 else 0.
    p.scale(1. - .22 * contact, 1. - .25 * contact)
    h = 29 + side * 1.5 + 1.2 * sin(pose.time * 5 + side)
    # The drop hangs below a short, nearly straight trail, like the closed-eye pose.
    water = _linear(0, 0, 0, h, (0, "#acd0ebff"), (1, "#e0b6e2fc"))
    _cel(p, water, (-4, -2), (-3, 10, -3, h-12, -7, h-10),
         (-17, h-4, -14, h+12, -1, h+12),
         (14, h+13, 16, h-3, 8, h-9), (4, h-12, 3, 9, 4, -2))
    _oval(p, "#f6fdff", -5., h-4, 2.5, 2.1)
    _stroke(p, "#dcf7ff", 1.7, (side*9, h+4), (side*7, h+8, side*2, h+8))
    p.restore()


def _eye(p, pose, side):
    happy, worry, cry = pose.joy, pose.worry, pose.cry
    blink = pose.blink
    smile = happy * blink
    slit = 1. - blink
    p.save()
    # The far eye recedes towards the silhouette. Keep the near eye full size.
    turn = pose.turn
    if side > 0:
        p.translate(228 - 12*turn, 296 + 9*turn)
        p.scale(1 - .18*turn, 1)
    else:
        p.translate(341 - 23*turn, 311 + 4*turn)
    p.rotate(7.55)
    p.scale(side, 1)

    rise = -4.5 * pose.think * side - 5 * worry - 2.5 * happy
    brow = -37 + rise - 4 * worry - 3 * cry
    tail = -38 + 6 * worry + 12 * cry
    _cel(p, "#58465d", (-27, tail), (-12, -45 + rise, 13, brow - 5, 29, brow),
         (26, brow+1.7), (9, brow-1.5, -12, -42+rise, -27, tail))
    fold = 20 * blink - 5 * happy + 1.4 * pose.gaze_y - 4 * smile + 3 * cry
    _cel(p, "#a365576c", (-19, -26 + fold), (-9, -34 + fold, 12, -32 + fold, 21, -24 + fold),
         (8, -30 + fold, -7, -31 + fold, -19, -26 + fold))

    # A slight difference between the corner heights keeps the gaze relaxed.
    # Blend the upper and lower contours toward the same closed lash.
    outer = (1 + 3*worry) * slit + (8 + happy) * blink
    inner = (3 + worry) * slit + (5 + 2*happy + 3*cry) * blink
    arch = 13 - 18 * happy - 2 * cry
    follow = 2.1 * pose.gaze_y
    a = (-24 + 6*worry + follow) * slit + arch * blink
    b = (-22 - 4*worry + follow) * slit + arch * blink
    c = (24 - 6*happy + pose.gaze_y) * slit + arch * blink
    d = (31 - 7*happy + pose.gaze_y) * slit + arch * blink
    # Lift the outer half first and taper the inner tip toward the nose.
    a += 4 * cry - 5.5 * smile
    b += 1.5 * smile - 5 * cry
    upper = (-17, a, 12, b, 28, inner)
    if slit > .005:
        lid = _path((-30, outer), upper, (17, c, -14, d, -30, outer))
        p.save()
        p.setClipPath(lid, Qt.ClipOperation.IntersectClip)
        p.fillPath(lid, _color("#fffafa"))
        _iris(p, pose, side)
        _cel(p, "#32373053", (-30, outer), upper,
             (11, b+10*slit, -16, a+11*slit, -30, outer))
        _catchlights(p, pose, side)
        p.restore()
        p.save()
        p.setOpacity(p.opacity() * min(1., slit * 2))
        # Only the outer section is inked. A single tapered lash lifts off the rim.
        base = (outer + inner + 3*(c+d)) / 8.
        _cel(p, "#332742", (-23, base-6*slit), (-13, base+.9, -4, base+1, 9, base-1),
             (-1, base+4, -13, base+4, -23, base-6*slit))
        _cel(p, "#332742", (-13, base-.8), (-13, base+2, -16, base+5),
             (-11, base+2, -9, base))
        p.restore()

    lash = "#292137"
    _cel(p, lash, (-30, outer+1.5), upper,
         (16, b-5+blink+smile, -18, a-12+3*blink, -31+4*smile, outer-6+smile),
         (-35+6*smile, outer-3, -37+3*smile, outer-4+4*smile),
         (-34+2*smile, outer+1, -30, outer+1.5))
    _cel(p, lash, (-30+6*smile, outer-3-2*smile),
         (-28+2*smile, outer-7+smile, -30, outer-12+4*smile),
         (-25+3*smile, outer-8+3*smile, -24+3*smile, outer-5-3*smile))
    if blink:
        p.save()
        p.setOpacity(p.opacity() * blink**3 * (1 - happy))
        root = (outer + inner + 3*(a+b)) / 8 + .10*(outer-inner)
        _cel(p, lash, (-3, root-3), (-4, root+2, -6, root+9),
             (1, root+5, 2, root-2))
        p.restore()
    if cry:
        p.save()
        p.setOpacity(p.opacity() * cry)
        _cel(p, lash, (-33, outer-3), (-28, outer-6, -25, outer-7),
             (-18, 9, -7, 7, 5, 3), (15, 1, 22, 5, 28, inner),
             (18, 8, 5, 10, -5, 12), (-19, 13, -28, 11, -33, outer-3))
        p.restore()
        _tear(p, pose, side)
    p.restore()


def _mouth(p, pose):
    p.save()
    p.translate(279 - 23*pose.turn, 370.5 - 2.8 * pose.cry)
    p.rotate(6)
    op, happy, cry = pose.mouth, pose.joy, pose.cry
    smile = happy * pose.blink
    width = (17.4 + 2.5*happy - 2*smile - 4*pose.worry - 4*pose.think + 1.3*cry) * (1 - .43*pose.rounding)
    lift = 5.35 + .65*happy + 1.7*smile - 8*pose.worry - 5.3*pose.think - 5.8*cry
    lift *= 1 - .75*max(0., pose.rounding)
    tremble = cry * .55 * sin(16 * pose.time)
    left, right = (-width, -lift-.3), (width, -lift+.3)
    ink = "#392b44"
    # Leave a gap at the centre of the resting smile. The gap closes as the
    # mouth opens, without switching to a separate drawing at a fixed threshold.
    blend = min(1., op * 6)
    bow = .18 * lift + tremble
    top = bow - 8*op - .8*smile
    bottom = bow + (20 + 2.5*smile)*op
    curve = width * (.69 + .11*smile)
    upper = (-width*.54, top, width*.54, top, *right)
    lower = (curve, bottom, -curve, bottom, *left)
    if op > 0:
        p.save()
        p.setOpacity(p.opacity() * blend)
        opening = _path(left, upper, lower)
        p.fillPath(opening, _color("#833e59"))
        p.save()
        p.setClipPath(opening, Qt.ClipOperation.IntersectClip)
        _oval(p, "#f58c92", 0, (14-3*smile)*op, width*.79, 9*op)
        p.restore()
        p.strokePath(opening, _pen(ink, 1.65 - .25*smile))
        p.restore()
    if blend < 1:
        p.setOpacity(p.opacity() * (1-blend))
        for direction, end in ((-1, left), (1, right)):
            bend = -lift*.26 + 4.2*cry
            _cel(p, ink, end, (direction*width*.69, bend-1.35, direction*(4.4-2*cry), tremble-1.1),
                 (direction*(2.8-1.4*cry), tremble+1.1),
                 (direction*width*.71, bend+1.3, end[0]+direction*.45, end[1]+1.2),
                 (end[0]+direction*.7, end[1]-.4, *end))
    p.restore()


def face_outline(turn):
    # Move the chin less than the nose to show the near cheek in three-quarter view.
    return _path((178, 270), (189-6*turn, 309, 202-9*turn, 345, 214-12*turn, 364),
                    (217-12*turn, 370, 262-16*turn, 394, 274-16*turn, 400),
                    (277-16*turn, 401.6, 279-16*turn, 401),
                    (296-12*turn, 396, 328-5*turn, 384, 337, 377),
                    (355, 361, 386, 319, 394, 291),
                    (413, 101, 156, 102, 178, 270))


def _face(p, pose):
    for x, y, direction in ((194, 316, 1), (370, 332, -1)):
        p.save()
        p.translate(x, y)
        p.scale(direction, 1)
        _cel(p, "#ffdfda", (8,-18), (-19,-35,-30,0,-3,19),
             (6,25,15,20,18,16), line="#49384e", w=2)
        _cel(p, "#dea6a9", (2,7), (-4,-2,-10,-1,-11,-15),
             (-17,-4,-12,7,-5,12))
        p.restore()
    turn = pose.turn
    outline = face_outline(turn)
    p.fillPath(outline, _color("#fff0ec"))
    p.strokePath(outline, _pen("#383049", 2.15))
    p.save()
    p.setClipPath(outline, Qt.ClipOperation.IntersectClip)
    if turn:
        p.save()
        p.setOpacity(p.opacity() * turn)
        # The bowed fringe casts a narrow cool shadow on the brow.
        _cel(p, "#eadde4", (177, 204), (367, 184), (377, 292),
             (328, 248), (298, 293), (258, 317, 193, 303))
        p.restore()
    _cel(p, "#ffe2de", (182, 312), (205-10*turn, 354, 212-11*turn, 362, 220-12*turn, 371),
         (245-15*turn, 386, 261-16*turn, 393, 278-16*turn, 402), (188, 403))
    if pose.joy or pose.cry:
        for x, y in ((220-15*turn, 330+6*turn), (346-19*turn, 345+4*turn)):
            p.save()
            p.translate(x, y - (3 + 3*pose.blink)*pose.joy)
            p.rotate(7)
            p.scale(1, .46)
            p.setOpacity(p.opacity() * (.38 * pose.joy + .27 * pose.cry))
            _oval(p, _glow(0, 0, 31, (0, "#ff919d"), (1, "#00ff939c")), 0, 0, 32, 32)
            p.restore()
    p.translate(-29*turn, 4*turn)
    _cel(p, "#f5dcd9", (273, 340), (274, 334, 283, 330, 287, 333),
         (282, 334, 281, 340, 278, 343))
    _cel(p, "#47364b", (271.5, 341), (274, 341, 277, 343, 276.5, 345.5),
         (274, 345, 272, 343, 271.5, 341))
    p.restore()
    _eye(p, pose, 1)
    _eye(p, pose, -1)
    _mouth(p, pose)


def _locks(p, pose):
    for side, x, y, length in ((1, 180, 292, 146), (-1, 376, 311, 154)):
        d = pose.hair * 12 + 1.4 * sin(pose.time*2.2 + side)
        p.save()
        p.translate(x, y)
        # The loose strands fall with gravity as the head turns.
        p.rotate((35 if side > 0 else 9) * pose.turn)
        _cel(p, "#abbee5", (0, 0), (14, 43, 18+d, 103, 9+d, length),
             (24+d, 110, 19, 41, 7, 0), line=_LINE, w=2)
        _stroke(p, _HAIR, 1.9, (7, 14), (15, 53, 15+d*.75, 97))
        p.restore()


def _fringe(p, pose):
    d = 4.5 * pose.hair
    e = d * .6 - 13 * pose.turn
    cap = _path(
        (141, 296), (125, 277, 132, 229, 149, 194),
        (170, 132, 234, 60, 307, 69),
        (347, 72, 388, 100, 406, 139),
        (417, 157, 429, 191, 426, 220),
        (437, 260, 433+d, 302, 420+d, 331),
        (424+d, 305, 423, 278),
        (419, 315, 399+d, 334, 389+d, 343),
        (391+d, 330), (384+d, 340, 369+d, 345),
        (381+d, 328, 379+d, 309),
        (361+e, 287, 344, 252, 337, 214),
        (333, 249, 324+e, 282, 313+e, 302),
        (320+e, 279, 324, 250, 325, 234),
        (318+e, 262, 307+e, 286, 294+e, 298),
        (275+e, 300, 261+e, 297, 243+e, 294),
        (256+e, 269, 262, 237, 266, 207),
        (244, 248, 224+d, 277, 196+d, 292),
        (199+d, 299, 205+d, 305),
        (195+d, 301, 191+d, 294),
        (191+d, 311, 200+d, 330),
        (186+d, 323, 180+d, 306),
        (163+d, 304, 148+d, 272, 145, 241),
        (141, 258, 138+d, 274, 141+d, 296))
    p.save()
    p.setClipPath(_path((179, 234), (333, 181), (395, 290), (364, 340),
                        (201, 329), (179, 234)), Qt.ClipOperation.IntersectClip)
    p.translate(1, 5)
    p.fillPath(cap, _color("#40655579"))
    p.restore()
    # Broad flats and just a few shadows following the locks. The key light
    # catches the screen-left silhouette, leaving the centre of the fringe quiet.
    p.fillPath(cap, _color("#c3d8f4"))
    p.save()
    p.setClipPath(cap, Qt.ClipOperation.IntersectClip)
    _cel(p, "#a3bce3", (309, 66), (374, 85, 415, 146, 421, 214),
         (433, 268, 399+d, 320, 378+d, 342), (436, 350), (452, 92))
    _cel(p, "#a6c0e5", (149, 219), (150, 250, 165, 283, 181+d, 296),
         (162+d, 246, 169, 217), (169, 274, 202+d, 317, 202+d, 336),
         (141, 310))
    _cel(p, "#a6bfe4", (343, 231), (356, 266, 371+d, 283, 378+d, 298),
         (382+d, 278, 383, 253), (390, 310, 367+d, 339), (339, 289))
    _cel(p, "#a6c1e7", (264, 214), (248, 251, 217+d, 279, 202+d, 289),
         (203+d, 302), (240, 302), (255, 254, 262, 235, 264, 214))
    _cel(p, "#fdfbf4", (133, 308), (135, 218, 194, 109, 261, 83),
         (232, 90, 226, 94), (254, 65, 285, 65), (117, 95), (100, 295))
    _cel(p, "#eff6ff", (177, 174), (199, 122, 261, 78, 303, 78),
         (249, 91, 201, 128, 177, 174))
    p.restore()

    p.strokePath(cap, _pen(_LINE, 2.1))
    _stroke(p, "#c3d8f4", 3.5, (292+e, 298), (277+e, 299, 261+e, 297, 246+e, 294))
    _cel(p, _LINE, (315, 92), (268, 73, 227, 102, 201, 122),
         (228, 88, 277, 71, 315, 92))
    _stroke(p, _LINE, 2.2, (338, 103), (388, 120, 409, 164, 426, 220))
    _stroke(p, _LINE, 2.1, (407, 165), (414, 154, 420, 151))
    _cel(p, _LINE, (285, 114), (275, 116, 258, 125, 235, 153),
         (243, 136, 268, 111, 285, 114))
    _cel(p, _LINE, (337, 137), (349, 150, 365, 173, 367, 195),
         (362, 181, 348, 152, 337, 137))
    _cel(p, _LINE, (265, 143), (231, 185, 205, 215, 191, 254),
         (192, 234, 239, 167, 265, 143))
    _stroke(p, _LINE, 2.25, (218, 172), (197, 207, 186+d, 252, 191+d, 294))
    _stroke(p, _LINE, 2.1, (247, 205), (229, 240, 217+d, 261, 196+d, 286))
    _stroke(p, _LINE, 2.1, (157, 264), (162, 290, 173+d, 307))
    _stroke(p, _LINE, 2.2, (179, 266), (181+d, 295, 189+d, 310))
    part = 287 - 13 * pose.turn
    _cel(p, _LINE, (part, 219), (part-9, 252, 260+e, 279, 241+e, 300),
         (250+e, 279, part-18, 261, part, 219))
    _stroke(p, _LINE, 2, (337, 214), (337, 193))
    _stroke(p, _LINE, 2.2, (359, 210), (369, 238, 376+d, 279, 379+d, 309))
    _stroke(p, _LINE, 2.25, (384, 238), (383+d, 286, 376+d, 323))
    _stroke(p, _LINE, 2, (394, 278), (390+d, 325, 382+d, 337))


def draw_head(p: QPainter, pose, *, back=False):
    """Paint the two head layers around the costume in the same head transform."""
    p.save()
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # The face stays on the neck pivot. Only hair layers shift during the turn.
        if back:
            p.translate(6 * pose.turn, 0)
            _back(p, pose)
        else:
            _face(p, pose)
            _locks(p, pose)
            p.translate(-6 * pose.turn, 6 * pose.turn)
            _fringe(p, pose)
    finally:
        p.restore()
