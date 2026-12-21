"""Layered cel artwork for the young Yachiyo avatar, in 568-unit portrait space."""

from functools import lru_cache
from math import sin

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient,
)

_INK = "#242140"
_LINE = "#344063"
_FINE = "#6679aa"
_HAIR = "#eef7ff"
_WHITE = "#ffffff"
_LASH = "#2b203e"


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
    silver = _linear(148, 6, 210, 141, (0, _WHITE), (.34, "#e2edff"),
                     (.7, "#bdcdee"), (1, "#8c97c7"))
    _cel(p, silver, (129, 147), (88, 135, 86, 43, 135, 14),
         (183, -13, 251, 11, 251, 82), (226, 104),
         (224, 49, 199, 35, 169, 39), (124, 44, 119, 113, 160, 132),
         (129, 147), line=_INK, w=3.6)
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
    _stroke(p, _WHITE, 3.8, (133, 32), (147, 20, 166, 19))
    _oval(p, _WHITE, 175, 19, 4, 2.2)


def _tail(p, swing):
    # Local right-hand ponytail. The inner pink layer follows the outer one.
    d = swing * 13
    k = swing * 19
    rose = _linear(418, 213, 462, 443, (0, "#7783ba"), (.34, "#bf9cce"),
                   (.64, "#ffc1d7"), (1, "#eb9fbe"))
    _cel(p, rose, (404, 149), (469, 174, 533+d, 374, 472+d, 437),
         (463+d, 441, 454+d, 440), (469+d, 425, 470+d, 397),
         (464+d, 432, 445+d, 442), (422+d, 446, 409+d, 439),
         (423+d, 413, 429+d, 380, 428, 354), (422+d, 402, 396+d, 433),
         (380+d, 431), (417, 341, 378, 240, 404, 149), line=_INK, w=3.6)
    _cel(p, "#9d81af", (405, 173), (408, 262, 441, 326, 451, 345),
         (440, 331, 421, 298), (425, 352, 415+d, 385, 391+d, 425),
         (423, 344, 391, 228, 405, 173))
    _cel(p, "#c081a8", (432, 346), (440+d, 381, 437+d, 417, 422+d, 441),
         (412+d, 438), (423+d, 417, 431+d, 383, 432, 346))
    _cel(p, "#ffe0e9", (456, 321), (484+d, 367, 481+d, 419, 468+d, 435),
         (493+d, 418, 495+d, 363, 456, 321))
    _stroke(p, "#674064", 2, (457, 363), (463+d, 406, 446+d, 440))
    _stroke(p, "#674064", 1.6, (476+d, 381), (478+d, 416, 464+d, 438))
    _stroke(p, "#fff0ed", 2.3, (437+d, 371), (443+d, 392, 436+d, 413))
    _cel(p, _linear(423, 154, 487, 404, (0, "#a6bce5"), (.4, "#cbdfff"),
                    (.76, "#e5f7ff"), (1, "#abc1e8")),
         (377, 154), (404, 122, 425, 123, 439, 143),
         (478, 200, 508+k, 320, 505+k, 394), (502+k, 424, 499+k, 429),
         (501+k, 357, 453, 287, 420, 236), (399, 269, 377, 154),
         line=_INK, w=3.6)
    _cel(p, "#8ea0cf", (420, 157), (442, 218, 475+k, 312, 498+k, 358),
         (476+k, 302, 445, 271, 416, 223))
    _cel(p, _WHITE, (435, 147), (481, 217, 496+k, 311, 500+k, 349),
         (476+k, 249, 464, 206, 435, 147))
    _stroke(p, _LINE, 2, (456, 265), (493+k, 314, 503+k, 370))
    _stroke(p, _LINE, 1.7, (425, 245), (435, 274, 447, 325))
    _cel(p, "#fff8fc", (458, 252), (466, 265), (468, 282),
         (458, 268), (454, 243))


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
        gold = _linear(*mid, *end, (0, "#fff5c9"), (.38, "#eec480"),
                       (.55, "#d2a563"), (1, "#926243"))
        _cel(p, gold, high, mid, tip, end, edge, high, line=_INK, w=3)
        _cel(p, "#ffe8a0", high, mid, tip, base)
        _stroke(p, "#fffae4", 1.8, (mid[0]+1, mid[1]+2), (high[0], high[1]+2))
        a, b, c, d = rhombus
        _cel(p, "#f1cb80", a, b, c, d, a, line=_INK, w=2.7)
        _cel(p, "#b07c4c", a, c, d)
        _stroke(p, "#fff6ce", 1.7, (b[0]+1, b[1]+2), (c[0]+2, c[1]-3))
    p.restore()


def _back(p, pose):
    _loop(p)
    p.save()
    p.translate(638, 43)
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
    _tail(p, -pose.hair)
    p.restore()
    _pins(p, pose.hair * 1.3)
    p.save()
    p.translate(612, 51)
    p.scale(-.98, 1)
    p.rotate(-5)
    _pins(p, -pose.hair * 1.3)
    p.restore()

def _iris(p, pose, side):
    p.save()
    p.translate(2 + pose.gaze_x * side * 7.6, -1 + pose.gaze_y * 5)
    water = _linear(0, -19, 0, 22, (0, "#241d45"), (.32, "#453567"),
                    (.52, "#46659e"), (.78, "#3ed7cd"), (1, "#b6fff1"))
    _oval(p, water, 0, 0, 19.3, 22.8, "#302b52", 2.4)
    _cel(p, "#31315e", (-18, -5), (-17, -27, 16, -25, 18, -6),
         (9, -13, -12, -10, -18, -5))
    _cel(p, "#4e4b87", (-16, -4), (-13, -14, -3, -11, 0, -9),
         (-9, -8, -13, -3, -15, 2))
    _oval(p, "#252245", 0, -3, 7.8, 13)
    _oval(p, "#484779", 0, 4, 5.3, 5.7)
    _cel(p, "#73f6eb", (-16, 5), (-11, 17, 10, 17, 16, 4),
         (14, 25, -12, 29, -16, 5))
    _cel(p, "#dcfff3", (-11, 13), (-1, 20, 9, 16, 13, 10),
         (8, 21, -4, 23, -11, 13))
    _stroke(p, "#90fff3", 1.7, (-13, 1), (-12, 6))
    _stroke(p, "#90fff3", 1.7, (12, -1), (11, 4))
    _oval(p, "#e8c2f5", 12 * side, 7, 2.4, 3.1)
    _oval(p, "#fffef3", -9 * side, -8, 4.3, 5)
    _oval(p, _WHITE, -4 * side, -13, 1.7, 1.6)
    _oval(p, _WHITE, 4 * side, 12, 1.5, 1.2)
    p.restore()


def _tear(p, pose, side):
    # The eyelid closes first. A thin trail then gathers into a round drop.
    amount = max(0., (pose.cry - .45) / .55)
    if not amount:
        return
    p.save()
    p.setOpacity(p.opacity() * min(1., 2 * amount))
    p.translate(-7, 10)
    p.scale(.46 + .54 * amount, amount)
    tremor = sin(pose.time * 16 + side)
    height = 32 + side * 2.5 + tremor * 1.25
    x = 2 + .85 * sin(pose.time * 13 + side)
    water = _linear(0, 2, 0, height+15, (0, "#97d4fb"), (.35, "#caefff"),
                    (.75, "#b3e6ff"), (1, "#86cef8"))
    _cel(p, water, (-3.8, -2), (-3.3, 8, x-4, height-16, x-6, height-14),
         (x-20, height-9, x-19, height+15, x, height+15),
         (x+19, height+15, x+20, height-9, x+6, height-14),
         (x+4, height-16, 3.3, 8, 3.8, -2), line="#68b4e9", w=1.6)
    _stroke(p, "#eafaff", 1.5, (-1.5, 3), (x-2, height-15))
    _oval(p, "#fbffff", x-side*6, height-6, 3.7, 3.1)
    _oval(p, "#faffff", x, height-9, 1.4, 1.4)
    _stroke(p, "#e4faff", 2.2, (x+2, height+11), (x+8, height+10, x+11, height+4))
    p.restore()


def _eye(p, pose, side):
    # Inner corner at positive x. Lids track a common curve at full closure.
    blink = min(1., max(pose.blink, pose.joy ** 1.8))
    happy = pose.joy
    worry = pose.worry
    cry = pose.cry
    slit = 1 - blink
    p.save()
    p.translate(227 if side > 0 else 343, 294 if side > 0 else 308)
    p.rotate(6.5)
    p.scale(side, 1)

    # A short tapered brow and the double eyelid below the bangs.
    rise = -6 * pose.think * side - 6 * worry + 3 * happy
    p.save()
    p.setOpacity(p.opacity() * (1 - cry))
    _cel(p, "#68526a", (-28, -46 + worry * 9),
         (-16, -60 + rise, 12, -60 + rise, 31, -47 + rise - 11*worry),
         (33, -44 + rise - 11*worry),
         (12, -55 + rise, -14, -56 + rise, -28, -46 + worry * 9))
    fold = blink * 19 - 7 * happy
    _stroke(p, "#986776", 1.55, (-21, -26 + fold),
            (0, -38 + fold, 23, -23 + fold))

    p.restore()
    if cry:
        p.save()
        p.setOpacity(p.opacity() * cry)
        _cel(p, "#674c65", (-15, -7), (1, -14, 19, -11, 24, -5),
             (14, -9, 3, -10, -15, -4))
        p.restore()
        _tear(p, pose, side)

    outer = -8 * slit + (8 - 5*happy)*blink + 3*worry - 3*cry
    inner = 4 + 4*blink - 3*happy + 2*cry
    arch = 17 - 29 * happy - 3*cry
    a = (-30 + 7*worry) * slit + arch * blink
    b = (-26 - 5*worry) * slit + arch * blink
    c = 29 * slit + arch * blink - 4*happy*slit
    d = 34 * slit + arch * blink - 4*happy*slit
    if slit > .02:
        lid = _path((-27, outer), (-12, a, 15, b, 27, inner),
                    (15, c, -12, d, -27, outer))
        p.save()
        p.setClipPath(lid, Qt.ClipOperation.IntersectClip)
        white = _linear(0, -20, 0, 20, (0, "#ac99bf"), (.47, "#ffeff2"),
                        (.78, _WHITE), (1, "#fffdfb"))
        p.fillPath(lid, white)
        _iris(p, pose, side)
        _cel(p, "#44262a51", (-27, outer), (-12, a, 15, b, 27, inner),
             (14, b+10, -10, a+11, -27, outer))
        p.restore()
        p.save()
        p.setOpacity(p.opacity() * min(1, slit*2))
        _cel(p, "#463149", (-27, outer),
             (-12, d, 15, c, 27, inner), (16, c+1, -13, d+4, -27, outer))
        _cel(p, _LASH, (-14, d*.58), (-12, d*.75), (-6, d*.65))
        _oval(p, "#643d4a", -23, d*.55, 1.4, 1.25)
        p.restore()

    # Raised corners and a tapered outer flick remain on the closed eyelid.
    _cel(p, _LASH, (-27, outer), (-13, a, 15, b, 28, inner+1),
         (23, b-8+2*blink, -10, a-17+4*blink, -26, outer-7),
         (-30, outer-4, -36, outer-8, -38, outer-11),
         (-36, outer-5, -33, outer+1, -27, outer+2),
         (-25, outer+8, -20, outer+11), (-21, outer+2, -18, outer-4))
    _cel(p, "#1f1a34", (-29, outer-4), (-23, outer-8, -24, outer-15),
         (-20, outer-12, -20, outer-8))
    _stroke(p, "#5c3c60", 1.3, (-32, outer-5), (-29, outer-1, -25, outer-4))
    if cry:
        p.setOpacity(p.opacity() * cry)
        _cel(p, _LASH, (-27, 2), (-9, 7, -4, 5), (15, 3), (28, 11),
             (13, 10, 6, 13, 0, 14), (-6, 13, -22, 11, -27, 8))
        _cel(p, _LASH, (-5, 8), (0, 15, -2, 23),
             (3, 19, 5, 12, 7, 9))
    p.restore()


def _mouth(p, pose):
    p.save()
    p.translate(278, 369)
    p.rotate(5)
    cry = pose.cry
    op = pose.mouth * (1 - cry)
    curve = 5 + pose.joy*3 - pose.worry*10 - 5*cry
    width = 17 + 5*pose.joy - 3*pose.worry
    if op < .065:
        quiver = cry * (.65 * sin(pose.time * 19) + 4)
        _stroke(p, "#652e45", 2.55, (-width, -curve), (-10, quiver-.5, -4, 1-cry*3))
        _stroke(p, "#652e45", 2.4, (3, 1-cry*3), (10, quiver-.5, width, -curve))
    else:
        base = 2 + 16*op
        top = -curve - op*3
        opening = _path((-width, -curve), (0, top, width, -curve),
                        (width*.7, base, -width*.7, base, -width, -curve))
        p.fillPath(opening, _color("#842f55"))
        p.save()
        p.setClipPath(opening, Qt.ClipOperation.IntersectClip)
        _oval(p, "#ff8996", 1, base, width, op*11+2)
        _oval(p, "#ffc4b6", -3, base-8*op, 5*op, 2*op)
        _cel(p, "#fffdf3", (-width, -curve), (0, top, width, -curve),
             (width*.76, -curve+op*5), (-width*.67, -curve+op*4))
        p.restore()
        p.strokePath(opening, _pen("#662741", 2.25))
    _stroke(p, "#fffefd", 2.2, (-4, 7+op*10), (2, 7+op*10))
    p.restore()


def _face(p, pose):
    for x, y, direction in ((194, 316, 1), (370, 332, -1)):
        p.save()
        p.translate(x, y)
        p.scale(direction, 1)
        _cel(p, "#ffdfd4", (8,-18), (-19,-35,-30,0,-3,19),
             (6,25,15,20,18,16), line="#563a51", w=2.5)
        _cel(p, "#eaa7a8", (2,7), (-4,-2,-10,-1,-11,-15),
             (-17,-4,-12,7,-5,12))
        p.restore()
    skin = _glow(275, 344, 151, (0, "#fff4ed"), (.54, "#ffebe5"),
                 (.76, "#ffd8ce"), (1, "#ebafad"))
    outline = _path((178, 270), (186, 309, 202, 347, 216, 367),
                    (228, 377, 263, 397, 274, 401),
                    (277, 402, 279, 401), (298, 395, 331, 385, 340, 376),
                    (361, 355, 388, 317, 394, 291),
                    (413, 101, 156, 102, 178, 270))
    p.fillPath(outline, skin)
    p.strokePath(outline, _pen("#52364a", 3.2))
    p.save()
    p.setClipPath(outline, Qt.ClipOperation.IntersectClip)
    for x, y in ((219, 334), (341, 346)):
        p.save()
        p.translate(x, y)
        p.rotate(6)
        p.scale(1, .58)
        blush = _glow(0, 0, 38, (0, "#20ed9796"), (.55, "#10f4aaa4"),
                      (1, "#00f4aaa4"))
        _oval(p, blush, 0, 0, 39, 39)
        p.restore()
    nose = _glow(280, 337, 11, (0, "#30cc8c83"), (1, "#00e98985"))
    _oval(p, nose, 280, 337, 11, 11)
    _cel(p, "#904759", (271, 341), (276, 342), (275, 346))
    _oval(p, _WHITE, 277, 334, 2.1, 1.4)
    p.restore()
    _eye(p, pose, 1)
    _eye(p, pose, -1)
    _mouth(p, pose)

def _locks(p, pose):
    for side, x, y, length in ((1, 180, 292, 146), (-1, 376, 311, 154)):
        d = pose.hair * 12 + 1.4 * sin(pose.time*2.2 + side)
        p.save()
        p.translate(x, y)
        _cel(p, "#abbee5", (0, 0), (14, 43, 18+d, 103, 9+d, length),
             (24+d, 110, 19, 41, 7, 0), line=_LINE, w=2)
        _stroke(p, _HAIR, 1.9, (7, 14), (15, 53, 15+d*.75, 97))
        p.restore()


def _fringe(p, pose):
    d = 4.5 * pose.hair
    e = d * .6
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
    p.translate(1, 7)
    p.fillPath(cap, _color("#50b06381"))
    p.restore()
    silver = _linear(276, 70, 273, 327, (0, "#d8e4fc"), (.36, "#f0f7ff"),
                     (.62, "#e1ebfc"), (.83, "#c6d8f5"), (1, "#a6b9e3"))
    p.fillPath(cap, silver)
    p.save()
    p.setClipPath(cap, Qt.ClipOperation.IntersectClip)
    _cel(p, "#b0c5e9", (271, 72), (319, 67, 399, 131, 409, 202),
         (414, 187, 412, 163), (433, 220, 423, 276, 395+d, 308),
         (405+d, 299, 410, 292), (402, 325, 378+d, 353), (446, 341),
         (457, 76), (291, 46))
    _cel(p, "#90a5d4", (407, 165), (422, 185, 421, 201, 427, 226),
         (434, 217, 423, 173, 415, 157))
    _cel(p, "#f8fcff", (303, 78), (354, 84, 397, 124, 407, 170),
         (386, 132, 355, 101, 303, 78))
    _cel(p, "#9ab3e0", (143, 235), (152, 273, 172+d, 297, 191+d, 298),
         (190+d, 297, 205+d, 334), (147, 331))
    _cel(p, "#a3bbe2", (218, 172), (184, 258, 195+d, 275, 211+d, 310),
         (174+d, 297, 189, 221, 218, 172))
    _cel(p, "#b5c7ed", (235, 151), (246, 119, 279, 108, 303, 113),
         (280, 115, 258, 127, 235, 151))
    _cel(p, "#bfd1ef", (335, 138), (358, 149, 390, 228, 379+d, 291),
         (375+d, 261, 364, 169, 335, 138))
    _cel(p, "#a6bbe3", (337, 192), (345, 238, 361, 267, 380+d, 287),
         (385+d, 319, 372+d, 338), (318, 297), (332, 247, 337, 192))
    _cel(p, "#f3faff", (324, 139), (350, 188, 342, 225, 370+d, 263),
         (357, 209, 362, 184, 324, 139))
    _cel(p, "#8fa7d7", (315, 219), (307, 250, 290+e, 291, 278+e, 302),
         (310+e, 299), (319, 259, 315, 219))
    _cel(p, "#a3bbe3", (247, 201), (245, 226, 220+d, 265, 199+d, 274),
         (190+d, 302), (212+d, 304))
    _cel(p, "#f1f8ff", (290, 134), (264, 160, 266, 202, 246+d, 250),
         (282, 193, 267, 171, 290, 134))
    # Reflected sky along the crown breaks into streaks following the part.
    _cel(p, "#fffef7", (132, 303), (138, 218, 202, 99, 267, 82),
         (239, 85, 224, 94), (251, 66, 286, 67), (117, 95), (95, 293))
    _cel(p, "#f9fdff", (151, 249), (169, 167, 221, 125, 252, 106),
         (195, 162, 167, 202, 151, 249))
    _cel(p, "#f9fdff", (173, 205), (181, 184), (201, 172), (192, 187))
    _cel(p, "#f8fcff", (218, 179), (235, 150), (249, 144), (244, 155),
         (262, 148), (252, 169))
    _cel(p, "#fcffff", (277, 168), (288, 146), (299, 146), (294, 154),
         (312, 146), (328, 149), (329, 162), (316, 161), (318, 155))
    _cel(p, _WHITE, (358, 155), (374, 164), (382, 186), (366, 176))
    _oval(p, _WHITE, 337, 157, 3, 4.5)
    _oval(p, _WHITE, 385, 185, 3.2, 4.7)
    _stroke(p, _WHITE, 2.3, (165, 234), (174, 211, 190, 200))
    _stroke(p, _HAIR, 2.6, (196+d, 279), (223, 227, 245, 191))
    _stroke(p, _HAIR, 2, (296+e, 284), (311, 245, 317, 196))
    _stroke(p, _HAIR, 2.7, (388+d, 317), (405, 263, 399, 211))
    p.restore()

    p.strokePath(cap, _pen(_LINE, 2.9))
    _stroke(p, _INK, 3.65, (141, 296), (125, 277, 132, 229, 149, 194),
            (170, 132, 234, 60, 307, 69), (347, 72, 388, 100, 406, 139),
            (417, 157, 429, 191, 426, 220), (437, 260, 433+d, 302, 420+d, 331))
    # The centre tuft has a soft, almost uninked bottom edge.
    _stroke(p, "#c1d4f5", 3.6, (291+e, 298), (277+e, 299, 261+e, 297, 246+e, 294))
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
    _cel(p, _LINE, (287, 219), (278, 252, 262+e, 280, 245+e, 300),
         (255+e, 280, 270, 261, 287, 219))
    _stroke(p, _LINE, 2, (337, 214), (337, 193))
    _stroke(p, _LINE, 2.2, (359, 210), (369, 238, 376+d, 279, 379+d, 309))
    _stroke(p, _LINE, 2.25, (384, 238), (383+d, 286, 376+d, 323))
    _stroke(p, _LINE, 2, (394, 278), (390+d, 325, 382+d, 337))


def draw_head(p: QPainter, pose, *, back=False):
    """Paint the two head layers around the costume in the same head transform."""
    p.save()
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if back:
            _back(p, pose)
        else:
            _face(p, pose)
            _locks(p, pose)
            _fringe(p, pose)
    finally:
        p.restore()
