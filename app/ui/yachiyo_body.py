"""Yachiyo's layered kimono and companions, in the head rig's design space."""
from functools import lru_cache
from math import sin

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainterPath, QPen, QTransform

from app.ui.yachiyo_head import face_outline
from app.ui.yachiyo_motion import smooth


_INK = '#26203f'
_SKIN = '#604452'
_ROSE = '#732b49'
_SEA = '#133453'


@lru_cache(maxsize=384)
def _path(data):
    # Each segment starts with an explicit absolute command.
    path = QPainterPath()
    tokens = iter(data.split())
    commands = {'M': (path.moveTo, 2), 'L': (path.lineTo, 2),
                'Q': (path.quadTo, 4), 'C': (path.cubicTo, 6),
                'Z': (path.closeSubpath, 0)}
    for command in tokens:
        draw, count = commands[command]
        draw(*(float(next(tokens)) for _ in range(count)))
    return path


@lru_cache(maxsize=256)
def _brush(fill):
    if isinstance(fill, str):
        return QBrush(QColor(fill))
    x, y, x2, y2, *colors = fill
    gradient = QLinearGradient(x, y, x2, y2)
    for i, color in enumerate(colors):
        gradient.setColorAt(i / (len(colors) - 1), QColor(color))
    return QBrush(gradient)


@lru_cache(maxsize=128)
def _pen(color, width):
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap)
    return pen


def _shape(p, data, fill=None, edge=None, width=3.6):
    path = _path(data)
    if fill:
        p.fillPath(path, _brush(fill))
    if edge:
        p.strokePath(path, _pen(edge, width))


def _oval(p, x, y, rx, ry, fill, edge=None, width=2.5):
    p.setBrush(_brush(fill))
    p.setPen(_pen(edge, width) if edge else Qt.NoPen)
    p.drawEllipse(QPointF(x, y), rx, ry)


def _pivot(p, x, y, angle):
    p.translate(x, y)
    p.rotate(angle)
    p.translate(-x, -y)


def _mirror(p, right):
    if right:
        p.translate(556, 0)
        p.scale(-1, 1)


def _star(p, x, y, size, color='#fffef4'):
    p.save()
    p.translate(x, y)
    p.scale(size, size)
    _shape(p, 'M 0 -1 Q .1 -.12 .8 0 Q .1 .12 0 1 Q -.1 .12 -.8 0 Q -.1 -.12 0 -1', color)
    p.restore()


def _crest(p, x, y, scale, angle):
    """Four inlaid lozenges with a little cutout at the heart of each."""
    p.save()
    p.translate(x, y)
    p.rotate(angle)
    p.scale(scale, scale)
    for dx, dy in ((0, -23), (0, 23), (-18, 0), (18, 0)):
        p.save()
        p.translate(dx, dy)
        _shape(p, 'M 0 -20 L 15 0 L 0 20 L -15 0 Z M 0 -4 L -3 0 L 0 4 L 3 0 Z',
               (-13, -14, 14, 18, '#60f6ed', '#0ec5c6', '#077e9d'))
        _shape(p, 'M -14 0 L 0 -19 L 11 -5 L 0 -15 Z', '#b1fff5')
        p.restore()
    p.restore()


def _train(p, pose):
    # A long, pleated lining moves more than the shorter brocade above it.
    p.save()
    _pivot(p, 278, 690, -3.4 * pose.sway)
    _shape(p, 'M 107 777 Q 55 890 13 956 Q 28 1006 86 1023 L 78 1043 Q 92 1059 107 1054 '
           'C 116 1094 187 1090 195 1087 Q 210 1112 278 1092 Q 345 1112 359 1087 '
           'C 369 1090 441 1094 449 1054 Q 465 1059 478 1043 L 470 1023 Q 524 1005 543 956 '
           'Q 495 889 449 777 Z', (275, 885, 271, 1098, '#123553', '#066880', '#00b4b2'), _SEA, 4.5)
    for right in (False, True):
        p.save()
        _mirror(p, right)
        _shape(p, 'M 129 881 Q 84 1005 79 1041 L 87 1021 Q 34 1005 16 956 L 55 911 Z',
               (45, 985, 109, 1013, '#05bfc0', '#087688', '#103557'))
        _shape(p, 'M 130 944 L 107 1054 Q 124 1077 153 1080 L 172 969 Z',
               (111, 1010, 170, 1018, '#00c6c4', '#02989f', '#046180'))
        _shape(p, 'M 197 979 L 195 1087 Q 215 1098 239 1095 L 246 953 Z', '#087e90')
        _shape(p, 'M 86 1023 L 118 940 M 107 1054 L 119 998 M 195 1087 L 202 972', None, _SEA, 2.8)
        _shape(p, 'M 114 1055 L 126 1008 L 119 1058 Q 132 1074 166 1081 Q 138 1079 114 1055 '
               'M 91 1042 L 101 1004 L 95 1045 Z', '#46e3d5')
        p.restore()
    p.restore()


def _leg(p, pose):
    _shape(p, 'M 220 1102 C 212 1120 199 1149 210 1174 C 220 1196 263 1193 272 1171 '
           'Q 279 1155 267 1109 Z', (245, 1130, 235, 1186, '#322a51', '#17172e'), _INK, 4)
    _shape(p, 'M 220 1098 Q 196 1157 215 1170 C 228 1184 264 1179 272 1163 '
           'Q 275 1140 264 1088 Z', (206, 1139, 269, 1155, '#494464', '#323353', '#232443'), _INK, 3)
    _shape(p, 'M 209 1153 Q 212 1167 228 1169 L 241 1168 Q 218 1167 218 1155 Z', '#777598')
    _shape(p, 'M 217 811 C 207 865 228 904 221 951 C 215 996 231 1064 223 1105 '
           'Q 231 1141 262 1122 Q 271 1111 267 1094 C 263 1035 284 991 274 954 '
           'C 268 930 285 856 271 802 Z', (233, 819, 241, 1118, '#d597a8', '#fff0eb',
                                         '#ffe9e7', '#60dedf', '#00b1cf'), _SKIN, 3.3)
    _shape(p, 'M 220 830 L 251 834 Q 237 871 234 932 Q 227 959 238 997 '
           'Q 246 1065 234 1116 L 225 1105 Q 229 1063 222 995 Q 217 970 223 937 Z', '#37ae86ac')
    _shape(p, 'M 228 948 Q 242 932 259 948 Q 244 942 237 954 Z', '#fff9ed')
    _shape(p, 'M 227 975 Q 243 1010 236 1061 Q 236 1023 227 1001 Z', '#89f6faff')
    for i, (x, y, radius) in enumerate(((241, 1016, 4), (265, 1033, 3.5), (230, 1067, 3.5),
                                        (250, 1076, 6), (242, 1102, 3.5), (261, 1090, 2.5))):
        _star(p, x, y, radius * (1 + .34 * sin(pose.time * 3 + i * 2)))
    for x, y in ((236, 1044), (252, 1048), (234, 1089), (255, 1060), (260, 1014), (244, 1030)):
        _oval(p, x, y, 1.7, 1.7, '#ffffff')
    _shape(p, 'M 221 1093 Q 230 1112 242 1110 L 246 1106 L 251 1111 Q 261 1112 268 1099 '
           'Q 281 1132 246 1146 Q 228 1144 215 1125 Z',
           (216, 1117, 270, 1127, '#bb7c46', '#fff3af', '#ba8440'), '#593943', 3)
    _shape(p, 'M 217 1124 Q 227 1134 235 1130 L 246 1144 Q 227 1140 217 1124 '
           'M 252 1138 L 264 1110 L 268 1118 Z', '#bf874c')
    _shape(p, 'M 246 1105 L 255 1121 L 246 1136 L 237 1121 Z', '#ffe495', '#935746', 1.9)
    _star(p, 245, 1118, 10)


def _pendant(p, pose):
    """Gilded ornament on the long right hem."""
    p.save()
    _pivot(p, 431, 928, -4.8 * pose.sway + 2. * sin(pose.time * 2.5))
    _shape(p, 'M 426 913 Q 442 933 441 952 Q 451 965 449 982 Q 448 990 440 987 '
           'L 435 970 Q 430 1015 408 1016 Q 397 1014 402 1005 Q 424 996 417 959 '
           'L 414 935 Z', (409, 964, 444, 974, '#d59650', '#ffe8a7', '#ac713b'), _INK, 3)
    _shape(p, 'M 418 956 L 426 969 L 436 956 Q 439 985 426 997 L 429 983 L 426 986 '
           'L 433 962 L 425 976 Z M 434 944 L 448 981 L 435 966 Z', '#ae693a')
    _shape(p, 'M 410 1007 Q 426 988 423 978 Q 429 989 410 1007', '#fff9d4')
    _shape(p, 'M 416 946 L 426 931 L 440 945 L 428 959 Z', '#ffda76', '#714342', 2.7)
    _star(p, 427, 944, 8)
    p.restore()


def _overskirt(p, pose):
    _shape(p, 'M 178 673 L 370 672 Q 404 753 374 815 Q 345 846 321 843 '
           'Q 277 865 244 857 L 236 849 L 184 827 Z', '#fff7ef', _INK)
    _shape(p, 'M 182 709 L 367 713 Q 396 779 366 800 L 331 797 Q 288 835 232 832 '
           'L 201 820 Z', (226, 781, 351, 828, '#463359', '#8864a6', '#443463'), _INK)
    _shape(p, 'M 279 737 L 293 798 L 306 802 L 298 811 L 309 840 L 314 804 L 311 760 '
           'L 328 798 L 334 839 L 343 801 L 361 721 Z M 245 832 L 248 738 L 265 773 L 258 830 Z',
           '#532f516c')
    _shape(p, 'M 262 817 L 265 776 L 274 803 L 284 815 Z M 313 766 L 318 778 L 316 800 Z', '#bf94cf')
    _shape(p, 'M 297 817 L 300 849 M 331 798 L 333 839 M 259 832 L 258 856', None, '#7e6689', 2)

    # The side panels roll back on themselves to expose their sea-green reverse.
    for right in (False, True):
        p.save()
        _mirror(p, right)
        side = -1 if right else 1
        _pivot(p, 253, 676, -1.7 * side * pose.sway)
        _shape(p, 'M 114 736 Q 73 824 3 891 Q 12 914 30 926 L 17 949 Q 37 971 78 971 '
               'L 96 965 Q 114 1011 161 1012 L 183 1010 Q 178 993 199 967 L 237 707 Z',
               (36, 915, 189, 985, '#48446c', '#222044', '#181835'), _INK, 4)
        _shape(p, 'M 30 926 L 45 896 L 61 885 Z M 78 970 L 89 906 L 118 929 L 95 965 Z '
               'M 58 961 L 76 925 L 66 965 Z', '#211e40')
        _shape(p, 'M 249 695 Q 229 740 263 772 Q 225 805 246 847 Q 201 875 217 925 '
               'Q 158 948 211 985 Q 163 981 171 1018 C 129 1010 119 970 124 946 L 101 807 Z',
               (144, 852, 223, 889, '#05607b', '#01c9ba', '#40f6d7'), _SEA, 4)
        _shape(p, 'M 170 1015 L 179 957 Q 190 975 210 984 Q 165 981 170 1015 '
               'M 182 885 Q 191 913 216 924 Q 197 928 177 948 Z M 208 794 Q 225 838 245 846 '
               'Q 205 856 197 879 Z M 262 771 Q 234 783 216 805 L 216 764 Z', '#09677c', _SEA, 2)
        _shape(p, 'M 171 956 Q 174 934 191 934 L 178 940 Z M 191 900 Q 214 896 236 853 '
               'L 203 890 Z M 211 799 Q 227 810 238 793 L 220 800 Z', '#88fff1')
        if right:
            p.save()
            _mirror(p, right)
            _pendant(p, pose)
            p.restore()
        _shape(p, 'M 137 632 Q 75 730 1 814 Q 12 837 25 846 L 15 858 '
               'Q 62 927 134 939 C 149 952 165 946 173 942 C 177 916 153 917 187 900 '
               'Q 214 886 209 873 C 164 832 247 832 250 810 C 244 795 194 771 237 765 '
               'Q 275 762 278 688 L 267 638 Z', (49, 758, 224, 892, '#595887', '#353761', '#232244'), _INK, 4.5)
        _shape(p, 'M 28 844 Q 66 797 79 758 L 47 832 L 65 815 Q 45 864 73 905 '
               'Q 56 895 43 880 L 52 846 Z M 92 917 Q 125 876 139 802 Q 131 901 112 928 Z '
               'M 135 937 Q 178 875 166 807 L 201 837 Q 179 844 208 874 L 179 864 L 189 878 '
               'Q 172 913 153 913 L 158 927 L 151 923 L 146 944 Z M 96 690 L 178 780 '
               'Q 197 777 268 705 L 245 757 L 219 769 Q 203 773 246 808 Q 154 834 96 690', '#1e1c40')
        _shape(p, 'M 22 858 Q 56 904 111 924 L 120 919 Q 62 895 22 858 '
               'M 80 889 Q 96 863 113 800 L 99 867 Z M 4 814 L 67 736 L 39 781 Z', '#5c5c8e')
        _shape(p, 'M 134 939 Q 138 913 150 889 M 25 846 Q 61 807 72 778', None, _INK, 2.6)
        _crest(p, 60, 828, .82, 11)
        _shape(p, 'M 8 812 L 28 787 L 23 803 L 28 808 L 14 826 Z', '#10bfbc')
        p.restore()


def _companion(p, pose):
    # Tiny white shoulder companion, tucked behind a long strand of hair.
    p.save()
    _pivot(p, 187, 398, 2.7 * sin(pose.time * 2.6) + 4 * pose.gaze_x)
    _shape(p, 'M 150 352 Q 126 320 144 321 Q 153 319 163 341 Z '
           'M 198 353 Q 203 316 216 329 L 212 353 Z', '#392e47', _INK)
    _shape(p, 'M 144 341 Q 139 331 143 325 L 151 335 Z', '#81647f')
    _shape(p, 'M 154 392 Q 148 409 160 409 Q 171 408 174 398 M 206 390 Q 207 408 218 405 '
           'Q 224 403 221 391', '#fffcfe', _INK, 3)
    _shape(p, 'M 141 379 C 146 350 168 328 190 334 C 221 338 229 365 230 385 '
           'Q 238 395 218 396 Q 191 406 160 400 Q 136 396 141 379 Z',
           (154, 342, 184, 403, '#ffffff', '#fffdf7', '#cbd3ed'), _INK, 3.4)
    _shape(p, 'M 153 392 Q 180 403 201 388 Q 224 379 216 355 Q 227 369 228 390 '
           'Q 202 406 153 392', '#c8c6e5')
    _shape(p, 'M 147 373 Q 153 348 171 343 L 181 342 Q 158 352 147 373', '#fff')
    _oval(p, 155, 386, 6, 3, '#ffcad3')
    if (pose.time + .6) % 4.3 < .16:
        _shape(p, 'M 150 377 L 158 375', None, _INK, 3.3)
    else:
        _oval(p, 154, 376, 4.2, 4.8, '#262337')
        _oval(p, 153, 374, 1.5, 1.5, 'white')
    _shape(p, 'M 163 388 Q 178 384 191 386', None, '#37314b', 2.9)
    _oval(p, 212, 385, 1.6, 1.6, '#77647d')
    p.restore()


def torso_frame(turn):
    """Project the shoulders and neck together about the waist."""
    frame = QTransform()
    frame.translate(278, 702)
    frame.scale(1 - .16*turn, 1)
    frame.shear(-.06*turn, -.13*turn)
    frame.translate(-278, -702)
    return frame


def head_frame(pose):
    """Anchor the skull to the projected neck without shearing the face."""
    pivot_y = 389. - 37. * pose.turn
    neck = torso_frame(pose.turn).map(QPointF(278., pivot_y))
    frame = QTransform()
    frame.translate(neck.x() + 6 * pose.gaze_x, neck.y() + pose.nod - 3 * pose.breath)
    frame.rotate(pose.tilt)
    frame.translate(-278, -pivot_y)
    return frame


def _torso(p, pose):
    skin = _path('M 239 347 L 239 384 Q 234 395 188 392 C 147 390 130 405 111 451 '
                 'L 184 567 L 384 554 L 429 465 Q 417 415 372 409 L 327 399 Q 312 395 316 368 L 316 347 Z')
    p.fillPath(skin, _brush((238, 390, 228, 529, '#ffe4df', '#fff4ed', '#ffe1db')))
    # Project the same jaw contour onto the neck, before drawing the collar.
    # Undo the torso's breathing offset here because the head has its own nod.
    frame = head_frame(pose)
    offset = QPointF(0, 3.8 * pose.breath + 2 * pose.joy)
    jaw = frame.map(face_outline(pose.turn)).translated(offset)
    local = torso_frame(pose.turn).inverted()[0]
    p.save()
    p.setClipPath(skin, Qt.IntersectClip)
    # One crisp contact shadow, fading into the collarbone below it.
    chin = local.map(frame.map(QPointF(277. - 16 * pose.turn, 401.)) + offset)
    shade = QLinearGradient(0, chin.y() - 12, 0, chin.y() + 22)
    shade.setColorAt(0, QColor('#e89b9f'))
    shade.setColorAt(1, QColor('#00f1aba2'))
    p.fillPath(local.map(jaw.translated(3, 24)), QBrush(shade))
    p.fillPath(local.map(jaw.translated(2, 8)), _brush('#df9ea3'))
    p.restore()
    p.strokePath(skin, _pen(_SKIN, 3.8))
    _shape(p, 'M 123 439 Q 135 403 160 400 Q 161 428 207 429 Q 185 415 192 399 '
           'Q 166 411 184 399 Q 157 383 134 413 Z M 358 408 Q 405 415 417 445 '
           'Q 405 430 393 431 Z', '#f6c2c1')
    _shape(p, 'M 201 406 Q 222 418 239 430 Q 219 414 208 420 Z '
           'M 313 437 Q 331 429 370 420 L 348 431 Z', '#eeaba8')
    _shape(p, 'M 201 407 L 238 431 M 320 436 L 362 423', None, '#986075', 2.4)
    _oval(p, 148, 423, 8, 4, '#fffdf6')
    _oval(p, 394, 433, 7, 3, '#fffdf6')
    _shape(p, 'M 238 389 Q 257 455 319 517 L 303 522 Q 242 458 237 402 Z',
           '#333255', _INK, 3)
    _shape(p, 'M 315 390 Q 309 437 215 511 L 227 519 Q 317 443 322 398 Z',
           '#34375e', _INK, 3)
    _shape(p, 'M 310 421 Q 304 443 250 492 L 297 442 Z M 245 415 L 271 463 L 259 448 Z',
           '#676b9a')
    _shape(p, 'M 116 439 Q 155 479 218 501 L 211 481 L 268 521 L 335 495 L 347 512 '
           'Q 403 484 430 461 Q 482 512 480 598 L 416 720 L 132 714 Q 105 633 64 563 '
           'Q 62 509 116 439 Z', (182, 457, 302, 605, '#424575', '#242449', '#171935'), _INK, 4)
    _shape(p, 'M 116 435 Q 162 480 223 500 L 213 520 Q 155 500 104 450 Z '
           'M 342 516 Q 391 496 430 459 L 441 476 Q 403 511 344 537 Z',
           (149, 467, 398, 513, '#eb5262', '#9d1c40', '#ed5363'), '#411f3c', 3.7)
    _shape(p, 'M 112 446 Q 146 483 185 497 L 151 480 Z M 364 511 Q 406 491 428 464 '
           'L 424 475 Z', '#ffb685')
    _shape(p, 'M 224 476 L 216 482 L 250 518 L 278 524 Z M 337 494 L 354 514 L 303 539 '
           'L 284 525 Z', '#424577', _INK)
    _shape(p, 'M 222 482 L 252 510 L 240 504 Z M 326 505 L 302 522 L 335 503 Z', '#7574a2')
    _shape(p, 'M 79 522 Q 88 537 142 574 L 68 549 Z M 466 525 L 411 578 L 473 551 Z',
           '#1a1938')
    # The crossed collar and obi are visible when the arms move away.
    _shape(p, 'M 351 515 Q 271 576 179 637 L 202 652 Q 309 576 351 515 Z '
           'M 167 526 Q 228 578 291 593 L 258 605 Z', '#161938')
    _shape(p, 'M 332 528 L 290 565 L 241 594 L 298 551 Z M 188 622 L 163 574 '
           'Q 225 627 253 628 Z M 375 570 Q 355 620 310 639 L 361 622 Z', '#393962')
    _shape(p, 'M 140 651 Q 278 666 417 651 L 425 725 Q 284 749 133 724 Z',
           (277, 657, 277, 732, '#40325c', '#735880', '#322442'), _INK, 3.5)
    _shape(p, 'M 143 662 Q 278 676 417 662 M 140 712 Q 279 731 420 713',
           None, '#ad7896', 3)
    _shape(p, 'M 140 682 Q 285 704 419 682 M 140 687 Q 285 709 419 687',
           None, '#ddac80', 2.4)
    _companion(p, pose)


def _octopus(p, pose):
    p.save()
    p.translate(0, -15 * pose.hug - 4 * pose.joy)
    _pivot(p, 278, 592, 1.5 * pose.sway + 1.5 * pose.joy)
    p.translate(278, 605)
    p.scale(1 - .065 * pose.hug, 1 + .033 * pose.hug)
    p.translate(-278, -605)
    # The two plush horns meet the outer seam of the head.
    _shape(p, 'M 191 529 Q 174 501 195 484 Q 202 480 218 519 C 243 507 282 507 317 528 '
           'Q 352 493 359 512 Q 367 529 342 550 C 369 576 363 615 342 634 '
           'Q 359 674 328 672 Q 325 690 300 672 C 290 703 255 692 254 670 '
           'Q 229 686 224 667 C 207 679 187 660 200 637 Q 139 620 148 579 Q 154 550 191 529 Z',
           (211, 514, 260, 684, '#ff94a6', '#f47593', '#cc4970'), _ROSE, 4)
    _shape(p, 'M 307 537 Q 352 510 352 508 Q 341 501 332 511 Z '
           'M 194 485 Q 198 498 217 519 L 228 515 Q 205 482 194 485 Z', '#483055', _ROSE, 3)
    _shape(p, 'M 195 492 Q 194 517 208 527 L 204 514 Z M 353 514 Q 348 529 331 537 '
           'Q 350 535 353 514', '#cc5375')
    _shape(p, 'M 148 585 Q 158 617 198 621 Q 228 647 262 645 C 343 656 350 601 346 559 '
           'Q 378 593 339 634 Q 348 663 329 670 L 317 659 Q 319 676 296 662 '
           'Q 286 685 265 678 L 253 662 Q 242 677 226 663 L 225 653 Q 198 674 200 640 '
           'L 211 625 Q 172 644 148 585 Z', '#ca4b70')
    _shape(p, 'M 191 529 Q 163 545 153 573 Q 168 549 194 534 Q 185 511 193 494 '
           'Q 180 504 191 529 Z M 228 518 Q 260 508 291 521 L 258 517 Z', '#ffc5c0')
    _oval(p, 252, 535, 10, 7, '#ffbbbf')
    _oval(p, 235, 539, 4, 3, '#ffccd2')
    _oval(p, 204, 578, 11, 6, '#eb5778')
    _oval(p, 324, 581, 13, 6, '#eb5778')
    _oval(p, 201, 560, 9, 11, '#391e40')
    _oval(p, 198, 556, 3.6, 3.4, '#fff5f7')
    _oval(p, 203, 565, 3.2, 2.1, '#994976')
    _shape(p, 'M 310 565 Q 318 552 325 565 M 317 560 L 317 555', None, '#50213f', 4)
    _shape(p, 'M 256 582 Q 263 589 270 582 M 275 584 L 281 584 M 224 667 L 228 657 '
           'M 254 670 L 252 661 M 300 672 L 302 663 M 328 672 L 324 659', None, _ROSE, 2.8)
    _shape(p, 'M 253 650 Q 276 662 296 649 Q 273 668 253 650 M 269 629 Q 273 634 278 629 '
           'Q 274 639 269 629', '#a03457')
    _shape(p, 'M 237 665 Q 242 670 245 664 M 269 679 Q 274 683 280 680 M 310 668 L 315 669',
           None, '#ff9fae', 3)
    p.restore()


def _tie(p, pose, right):
    # Folded paper trim and a silk bow suspended from each cuff.
    _shape(p, 'M 161 769 L 195 778 L 200 758 L 223 751 L 226 731 L 248 722 L 248 708 '
           'L 275 686 L 278 702 L 264 716 L 265 734 L 245 744 L 244 766 L 219 774 '
           'L 215 789 L 193 795 L 192 804 L 155 798 Z',
           (168, 748, 211, 799, '#c1afbf', '#fff6dd', '#fffcf8'), _INK, 3)
    _shape(p, 'M 192 781 L 216 785 L 219 774 L 199 759 Z M 224 751 L 244 766 L 245 744 '
           'L 226 731 Z M 248 722 L 265 734 L 264 716 L 248 708 Z', '#c6b8c9')
    p.save()
    _pivot(p, 157, 768, (1 if right else -1) * (5 * pose.sway + 2.4 * sin(pose.time * 2.2)))
    _shape(p, 'M 150 772 C 133 787 105 809 96 832 L 114 848 L 142 799 L 114 874 '
           'L 134 881 L 153 802 L 149 891 L 171 886 L 160 801 Q 169 858 191 843 '
           'Q 178 800 161 770 Z', (111, 792, 171, 882, '#653e76', '#9668aa', '#543c72'), _INK, 3.7)
    _shape(p, 'M 151 774 L 114 843 L 150 789 L 135 835 L 156 785 L 159 850 L 161 802 '
           'L 178 839 L 165 780 Z', '#412d5c')
    _shape(p, 'M 103 831 Q 118 801 144 787 L 115 818 Z M 156 878 L 156 849 L 162 879 Z '
           'M 124 869 L 131 847 L 128 871 Z', '#c393ce')
    _oval(p, 155, 778, 9.4, 11, '#805a97', _INK, 3.2)
    _oval(p, 152, 775, 4, 4, '#cf9bc3')
    p.restore()


# Hand drawings share a wrist at (0, 0), about 26 units across. The cuff
# covers the end of each wrist. Keep finger joints thinner than the silhouette.
_HAND_EDGE = '#704855'
_CREASE = '#b57676'


def _grip(p, curl=0.):
    """Curl the last three fingers as the index knuckle approaches the eyelid."""
    if curl:
        _wiping_hand(p, curl)
        return
    _shape(p, 'M -16 -14 Q 1 -13 9 -18 Q 18 -24 27 -24 L 38 -23 '
           'C 46 -22 46 -15 40 -14 L 34 -13 Q 40 -13 45 -10 '
           'C 52 -8 51 -1 46 1 Q 49 8 42 11 Q 43 17 36 19 '
           'Q 34 25 23 23 Q 18 23 9 20 Q 0 15 -16 15 Z',
           (-5, -5, 40, 1, '#eeaca9', '#fff1e8', '#fff5ee'), _HAND_EDGE, 2.9)
    _shape(p, 'M -8 4 Q 11 19 29 18 L 36 19 Q 32 26 12 20 L -8 15 Z '
           'M 14 -14 Q 29 -18 39 -13 Q 20 -12 14 -9 Z', '#f2bdb7')
    _shape(p, 'M 15 -11 Q 24 -15 35 -13 M 46 1 Q 38 -2 30 -2 '
           'M 42 11 Q 37 8 28 8 M 36 19 Q 32 16 25 16',
           None, _CREASE, 1.85)
    _oval(p, 37, -7, 4, 2.1, '#fffdfa')


def _wiping_hand(p, curl):
    # Keep the wrist contour anchored in the sleeve throughout the turn.
    # Finger pads move in towards the palm, with a little give at contact.
    hand = QPainterPath(QPointF(-16, -14))
    hand.quadTo(1, -13, 9, -18)
    hand.quadTo(18, -24, 27 + 5*curl, -24)
    hand.lineTo(38 + 6*curl, -23 - 3*curl)
    hand.cubicTo(46 + 8*curl, -22 - 4*curl, 46 + 8*curl, -15 + 3*curl,
                 40 + 3*curl, -14 + 3*curl)
    hand.lineTo(34 - 5*curl, -13 + 5*curl)
    hand.quadTo(40 - 4*curl, -13 + 6*curl, 45 - 7*curl, -10 + 6*curl)
    hand.cubicTo(52 - 10*curl, -8 + 8*curl, 51 - 11*curl, -1 + 5*curl,
                 46 - 11*curl, 1 + 4*curl)
    hand.quadTo(49 - 11*curl, 8 + 4*curl, 42 - 12*curl, 11 + 3*curl)
    hand.quadTo(43 - 12*curl, 17 + 3*curl, 36 - 12*curl, 19 + 2*curl)
    hand.quadTo(34 - 11*curl, 25, 23 - 6*curl, 23)
    hand.quadTo(18 - 6*curl, 23, 9, 20)
    hand.quadTo(0, 15, -16, 15)
    hand.closeSubpath()
    p.fillPath(hand, _brush((-5, -5, 40, 1, '#eeaca9', '#fff1e8', '#fff5ee')))
    p.save()
    p.setClipPath(hand, Qt.IntersectClip)
    _shape(p, 'M -9 6 Q 13 21 33 16 L 42 29 L -10 25 Z', '#f3b7b4')
    creases = QPainterPath()
    creases.moveTo(15, -11 + 6*curl)
    creases.quadTo(24, -15 + 7*curl, 34 - 5*curl, -13 + 5*curl)
    for x, y, shift in ((46, 1, 4), (42, 11, 3), (36, 19, 2)):
        u, v = x - 12*curl, y + shift*curl
        creases.moveTo(u, v)
        creases.quadTo(u-6, v-3, u-13, v-3-2*curl)
    p.strokePath(creases, _pen(_CREASE, 1.85))
    _oval(p, 37 + 5*curl, -7 - 13*curl, 3.4, 1.8, '#fffdfa')
    p.restore()
    p.strokePath(hand, _pen(_HAND_EDGE, 2.9))


def _thinking_hand(p, extension):
    """Back of her left hand. The index rests against the chin, thumb behind."""
    # The fold of the thumb just shows beyond the far edge of the index.
    _shape(p, 'M 11 -38 Q 24 -40 24 -32 Q 25 -23 16 -13 Z',
           '#ebaaa6', _HAND_EDGE, 2.5)
    # The index straightens only near the face, after the wrist has turned.
    tip = -49 - 21 * extension
    hand = QPainterPath(QPointF(-13, 17))
    hand.quadTo(-11, 0, -17, -12)
    hand.lineTo(-23, -27)
    hand.quadTo(-25, -34, -19, -35)
    hand.quadTo(-20, -43, -11, -42)
    hand.quadTo(-9, -50, 2, -45)
    hand.lineTo(6, -44)
    hand.cubicTo(6, -46, 3, tip, 10, tip)
    hand.cubicTo(16, tip-1, 17, tip+5, 18, tip+12)
    hand.lineTo(19, -36)
    hand.quadTo(21, -24, 16, -12)
    hand.quadTo(12, -5, 14, 17)
    hand.closeSubpath()
    p.fillPath(hand, _brush((-19, -1, 18, -43, '#efaba7', '#ffe5dc', '#fff4ed')))
    p.strokePath(hand, _pen(_HAND_EDGE, 2.9))
    _shape(p, 'M -20 -29 Q -13 -12 4 -9 L -6 -8 L 0 -4 L -10 -2 Z '
           'M 7 -45 L 11 -39 L 6 -42 Z', '#f4c6bd')
    _shape(p, 'M -19 -35 Q -16 -34 -14 -30 M -11 -42 Q -7 -40 -5 -36 '
           'M 6 -44 Q 8 -40 8 -36', None, _CREASE, 1.8)
    p.save()
    p.translate(0, tip + 70)
    p.setOpacity(p.opacity() * extension)
    _shape(p, 'M 8 -60 Q 7 -68 11 -67 Q 15 -66 15 -60 Q 13 -58 8 -60 Z',
           '#ffd8d2', '#d79e98', 1.)
    p.restore()
    _oval(p, 1, -40, 3.4, 1.8, '#fffdfa')


def _open_hand(p, spread):
    """Palm out. The fingertips follow a curved fan centred on the middle finger."""
    # Bring the fingers closer together for a stretch than for a wave.
    fan = 7 * spread
    palm = QPainterPath(QPointF(-13, 17))
    palm.cubicTo(-11, -2, -19, -6, -19, -27)
    palm.quadTo(-20 - fan, -36, -21 - fan, -45)
    palm.cubicTo(-22 - fan, -51, -16 - fan, -53, -14 - fan, -47)
    palm.quadTo(-12 - fan, -41, -11, -33)
    palm.lineTo(-13 - .54 * fan, -58)
    palm.cubicTo(-14 - .54 * fan, -66, -7 - .54 * fan, -67, -5 - .54 * fan, -59)
    palm.lineTo(-2, -36)
    palm.quadTo(-2, -52, -1, -65)
    palm.cubicTo(0, -72, 7, -72, 7.5, -65)
    palm.lineTo(8, -36)
    palm.lineTo(11 + fan, -58)
    palm.cubicTo(13 + fan, -65, 20 + fan, -64, 19 + fan, -56)
    palm.lineTo(18, -34)
    palm.quadTo(17, -27, 19, -22)
    palm.cubicTo(24, -31, 30, -35, 34, -32)
    palm.cubicTo(38, -29, 30, -24, 27, -15)
    palm.cubicTo(22, -4, 11, -6, 13, 17)
    palm.closeSubpath()
    p.fillPath(palm, _brush((-9, 7, 4, -36, '#eaa09f', '#ffe4db', '#fff5ec')))
    p.strokePath(palm, _pen(_HAND_EDGE, 2.8))
    _shape(p, 'M 20 -23 Q 9 -20 10 -10 M -10 -25 Q -4 -25 2 -28',
           None, '#dc9690', 1.75)
    _shape(p, 'M -11 -33 L -7 -28 L -12 -30 Z M -2 -36 L 2 -31 L -3 -33 Z '
           'M 8 -36 L 11 -32 L 6 -32 Z', '#efbcb3')


def _offering_hand(p, extension):
    """A palm-up, three-quarter view with the fingers overlapping in depth."""
    p.scale(.74 + .26 * extension, 1.)
    _shape(p, 'M -16 13 L -15 -13 Q -15 -19 -9 -24 L 8 -34 '
           'Q 17 -38 17 -32 Q 18 -29 8 -22 Q 28 -21 41 -33 '
           'Q 48 -39 51 -34 Q 57 -36 58 -31 Q 66 -30 61 -24 '
           'L 49 -13 Q 41 -6 32 -5 L 18 -3 Q 12 -1 10 13 Z',
           (0, 3, 4, -33, '#eca3a2', '#ffe3d7', '#fff6ec'), _HAND_EDGE, 2.9)
    _shape(p, 'M -11 -19 Q 4 -15 12 -8 Q 3 -22 -11 -19 Z '
           'M 10 -21 Q 18 -17 30 -21 Q 18 -22 10 -21', '#eda7a5')
    _shape(p, 'M 51 -34 Q 45 -26 33 -22 M 58 -31 Q 46 -20 36 -18 '
           'M 8 -22 Q 5 -20 2 -20', None, _CREASE, 1.7)
    _oval(p, 19, -15, 5, 2, '#fffdf5')


def _cradle(pose):
    # Keep the supporting hand and toy together whenever the other arm is busy.
    return pose.chin + pose.offer + pose.wave + pose.wipe


def _arm(p, pose, right):
    # Work in the left sleeve's coordinates. Mirror the joints, not the whole avatar.
    p.save()
    _mirror(p, right)
    wave = pose.wave if right else 0.
    flutter = pose.flutter if right else 0.
    stretch = pose.stretch
    chin = pose.chin if right else 0.
    offer = pose.offer if right else 0.
    wipe = pose.wipe if right else 0.
    dab = pose.dab if right else 0.
    lift = wave + chin + offer + stretch + wipe
    cradle = 0. if right else _cradle(pose)
    # Wrist follows an arc away from the toy. The fabric hangs below the elbow.
    x = (201 + (60 - 201) * wave + 27 * chin - 116 * offer - 158 * stretch
         + 9 * flutter - 24 * cradle + 8 * pose.hug)
    y = (612 + (423 - 612) * wave - 164 * chin - 84 * offer + 13 * cradle
         - (292 if right else 278) * stretch
         - 14 * pose.hug - 4 * pose.joy - 30 * lift * (1 - lift)
         + 6 * offer * sin(5 * pose.time))
    # Turn the wrist inside the sleeve as the broad lining approaches the cheek.
    x += -36 * wipe - 191 * wipe * (1 - lift) + 23 * dab
    y -= 248 * wipe + 14 * dab
    hem_x = 153 - 52 * wave - 31 * offer + 6 * chin - 11 * cradle + 8 * pose.hug
    hem_y = 775 - 97 * wave - 81 * chin - 37 * offer - 11 * pose.hug
    hem_x -= 54 * stretch + 51 * wipe
    hem_y -= 184 * stretch + 119 * wipe + 4 * dab
    outer = 41 - 36 * wave - 22 * offer - 38 * stretch - 32 * wipe
    inner = x + 4 + 45 * lift - 14 * wipe
    top = y - 29 + 39 * lift + 4 * wipe
    edge = x - 58 + 7 * lift

    # The upper sleeve joins the shoulder and stays behind the lifted forearm.
    _shape(p, 'M 86 515 Q 27 542 49 624 Q 63 655 124 664 L 181 594 '
           'Q 114 541 86 515 Z', (60, 532, 132, 603, '#545780', '#27294e'), _INK, 4)
    _shape(p, 'M 51 573 Q 54 544 82 521 L 65 551 Z M 68 550 L 128 587 '
           'L 91 551 L 105 568 Z', '#7476a1')

    def panel(color, start, *segments, edge_color=None, width=3.5):
        path = QPainterPath(QPointF(*start))
        for segment in segments:
            if len(segment) == 2:
                path.lineTo(*segment)
            elif len(segment) == 4:
                path.quadTo(*segment)
            else:
                path.cubicTo(*segment)
        path.closeSubpath()
        p.fillPath(path, QBrush(QColor(color)) if isinstance(color, str) else color)
        if edge_color:
            p.strokePath(path, _pen(edge_color, width))
        return path

    # A dark lining behind the hand leaves the red cuff in front of the wrist.
    panel('#781e3e', (edge, top+6), (x, top-22, inner+15-30*wipe, top+8+5*wipe),
          (inner+30-27*wipe, top+65, hem_x+51, hem_y-13, hem_x+13, hem_y+3),
          (hem_x-18, hem_y+7), edge_color=_INK)
    p.save()
    p.translate(x, y)
    wave_angle = -12 + 23 * flutter
    if chin >= .34 and chin >= max(offer, wave + stretch):
        p.scale(-1, 1)
        p.rotate(-26 - 43 * (1 - chin) + 32 * offer)
        _thinking_hand(p, smooth((chin - .42) / .45))
    elif offer >= .34 and offer >= wave + stretch:
        turn = smooth((offer - .4) / .55)
        p.scale(-1, 1)
        p.rotate(-99 + (94 + 5 * sin(5 * pose.time)) * turn)
        _offering_hand(p, turn)
    elif wave + stretch > .45:
        p.rotate(90 + wave * (wave_angle - 90) - 102 * stretch)
        opening = smooth((wave + stretch - .45) / .46)
        p.scale(1., .77 + .23 * opening)
        _open_hand(p, opening * (1. - .63 * stretch))
    else:
        p.rotate(wave * (wave_angle - 90) - 74 * offer - 69 * chin - 102 * stretch)
        if wipe:
            tuck = smooth((wipe - .48) / .45)
            p.translate(-8*wipe - 16*tuck, 41*tuck)
            p.rotate(-39 * wipe + 9 * dab + 17*tuck)
            p.scale(1 - .1 * wipe, 1 - .08 * wipe)
        _grip(p, smooth((wipe - .23) / .54) * (1. - .1 * dab))
    p.restore()

    cloth = QLinearGradient(outer, top, hem_x, hem_y)
    cloth.setColorAt(0, QColor('#484b7b'))
    cloth.setColorAt(.62, QColor('#30335d'))
    cloth.setColorAt(1, QColor('#212143'))
    fabric = panel(QBrush(cloth), (edge, top), (x-22, top-12, inner-14*wipe, top+2+24*wipe),
          (inner-12, top+98, hem_x+49, hem_y-56, hem_x, hem_y),
          (hem_x-26, hem_y+12, hem_x-47, hem_y-4),
          (outer+9, hem_y-68, outer-6, 608-157*stretch-103*wipe, outer, 593-48*wave-157*stretch-115*wipe),
          (outer-2, top+47, edge-32, top+16, edge, top), edge_color=_INK, width=4.1)
    p.save()
    p.setClipPath(fabric, Qt.IntersectClip)
    panel('#202143', (outer+3, top+71), (outer+6, top+18, edge, top+1),
          (edge-28, top+17, outer+29, top+46), (outer+51, top+37),
          (outer+14, top+68))
    panel('#676b98', (edge-11, top+19), (edge+10, top+4, x-9, top+9),
          (x-35, top+8, edge-11, top+19))
    panel('#1e1e3e', (hem_x-79, hem_y-81), (hem_x-36, hem_y-29, hem_x+9, hem_y-64),
          (hem_x-28, hem_y-7), (hem_x-43, hem_y-9))
    panel('#666895', (hem_x-61, hem_y-46), (hem_x-29, hem_y-21),
          (hem_x-37, hem_y-14))
    panel('#666895', (outer+11, top+53), (outer+34, top+17, x-12, top+11),
          (outer+53, top+22, outer+11, top+53))
    _crest(p, (outer + hem_x) / 2 + 9, (top+hem_y)/2 - 9, 1., 4 - 11*wave + 18*wipe)
    p.restore()
    cuff = inner - 32 - 64 * wipe
    lining = panel('#cb4056', (cuff, top), (inner-18-13*wipe, top-6-43*wipe, inner+5, top+1+12*wipe),
          (inner-16+50*wipe, top+72, hem_x+60+85*wipe, hem_y-55, hem_x+5, hem_y+1),
          (hem_x-9, hem_y+6, hem_x-30, hem_y-3),
          (hem_x+2-45*wipe, hem_y-58, cuff-20-14*wipe, top+47, cuff, top), edge_color='#501e3b')
    panel('#ff9481', (cuff+2, top+4), (inner-11-16*wipe, top-3-38*wipe, inner, top+4+10*wipe),
          (cuff+2, top+5, cuff-6, top+46))
    panel('#98223f', (hem_x-9, hem_y-3), (hem_x+15, hem_y-34, inner-6, top+63),
          (hem_x+33, hem_y-18, hem_x+3, hem_y-2))
    if wipe:
        # As the elbow bends, the deep red underside turns towards the viewer.
        p.save()
        p.setClipPath(lining, Qt.IntersectClip)
        p.setOpacity(p.opacity() * wipe)
        p.fillPath(lining, _brush((cuff, top, hem_x, hem_y, '#a63b53', '#812944', '#581c39')))
        panel('#732039', (cuff+17, top-9), (cuff+1, top+31, cuff-15, top+123),
              (cuff-13, top+64, cuff+17, top-9))
        panel('#5d1e39', (cuff-14, top+115),
              (cuff+33, top+127, inner+34, top+177, inner+85, top+237),
              (inner+21, hem_y+15), (hem_x-51, hem_y+15))
        panel('#8c3048', (cuff-14, top+117), (cuff+32, top+163, hem_x+56, hem_y-11),
              (cuff-28, top+179, cuff-14, top+117))
        panel('#471935', (cuff-12, top+114), (cuff+16, top+120, inner+30, top+164),
              (cuff+15, top+124, cuff-12, top+118), (cuff+10, top+153))
        panel('#b95068', (inner+11, top+28), (inner+46, top+110, inner+47, top+127),
              (inner+28, top+61, inner+11, top+28))
        panel('#cc6270', (cuff+3, top+2), (cuff+28, top-24, inner-15, top-11),
              (cuff+29, top-17, cuff+3, top+2))
        p.restore()
    p.restore()


def _plush(p, pose):
    # Only the two-handed stretch needs the sash to hold the toy.
    tuck = min(1., pose.stretch * 1.65)
    cradle = _cradle(pose)
    p.save()
    p.translate(-32 * cradle + 16 * tuck, 11 * cradle + 96 * tuck)
    _pivot(p, 266, 602, -11 * cradle)
    p.translate(266, 602)
    p.scale(1 - .18*tuck, 1 - .18*tuck)
    p.translate(-266, -602)
    _octopus(p, pose)
    p.restore()
    if tuck:
        p.save()
        p.setOpacity(tuck)
        _shape(p, 'M 193 702 Q 283 725 369 705 L 365 739 Q 284 755 192 735 Z',
               (191, 698, 360, 736, '#302553', '#866293', '#382b5c'), _INK, 3)
        _shape(p, 'M 194 713 Q 278 735 368 716', None, '#ffd48c', 4)
        _oval(p, 280, 725, 13, 12, '#efad62', _INK, 2.5)
        _star(p, 280, 725, 11)
        p.restore()


def draw_body(p, pose, *, foreground=False):
    """Paint behind the head or finish the arms and toy in front."""
    p.save()
    try:
        if not foreground:
            _train(p, pose)
            for right in (False, True):
                p.save()
                _mirror(p, right)
                _leg(p, pose)
                p.restore()
            _overskirt(p, pose)
        _pivot(p, 278, 702, pose.lean)
        p.translate(0, -3.8 * pose.breath - 2 * pose.joy)
        if foreground:
            for right in (False, True):
                p.save()
                _mirror(p, right)
                p.translate(8 * pose.hug, -14 * pose.hug - 4 * pose.joy)
                _tie(p, pose, right)
                p.restore()
            # The far forearm and toy recede together. The raised sleeve is closest.
            p.save()
            p.translate(18*pose.turn, 12*pose.turn)
            p.scale(1 - .12*pose.turn, 1)
            _plush(p, pose)
            _arm(p, pose, False)
            p.restore()
            _arm(p, pose, True)
        else:
            p.setWorldTransform(torso_frame(pose.turn), True)
            _torso(p, pose)
    finally:
        p.restore()
