"""Asynchronous, visible-only poster reads and the library's painted cards."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import math
import random
import time

from PySide6.QtCore import (QBuffer, QIODevice, QObject, QPointF, QRectF, QSize, Qt,
                            QTimer, Signal)
from PySide6.QtGui import (QColor, QFont, QImage, QImageReader, QLinearGradient, QPainter,
                           QPainterPath, QPen, QRadialGradient)
from PySide6.QtWidgets import (QAbstractItemView, QListView, QListWidget, QListWidgetItem,
                               QStyle, QStyledItemDelegate)

from app.sources.transport import Cancellation
from app.timecode import format_timecode

MAX_ART_BYTES = 2 * 1024 * 1024
MAX_MEMORY = 40 * 1024 * 1024
BASE = QColor("#0b0e14")


def _decode(data, wide=False):
    if data.startswith(b"\xff\xd8\xff"):
        fmt = b"jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        fmt = b"png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        fmt = b"webp"
    else:
        return None
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer, fmt)
    reader.setAutoDetectImageFormat(False)
    size = reader.size()
    if (size.isEmpty() or max(size.width(), size.height()) > 8192
            or size.width() * size.height() > 14_000_000):
        return None
    bounds = QSize(1440, 810) if wide else QSize(384, 560)
    reader.setScaledSize(size.boundedTo(size.scaled(bounds, Qt.KeepAspectRatio)))
    image = reader.read()
    return None if image.isNull() else image


class Artwork(QObject):
    """No disk, credential or URL cache in user settings. Only QImages leave workers."""
    changed = Signal()
    ready = Signal(object, object, object)

    def __init__(self, parent, provider):
        super().__init__(parent)
        self.provider = provider
        self.images = OrderedDict()
        self.size = 0
        self.pool = ThreadPoolExecutor(2, thread_name_prefix="posters")
        self.requests = {}
        self.token = Cancellation()
        self.errors = OrderedDict()
        self.active = False
        self.ready.connect(self._loaded, Qt.QueuedConnection)
        self.redraw = QTimer(self, singleShot=True, interval=45)
        self.redraw.timeout.connect(self.changed)

    def suspend(self, clear=False):
        self.active = False
        self.token.cancel()
        self.token = Cancellation()
        for request in self.requests.values():
            request.cancel()
        self.requests.clear()
        self.redraw.stop()
        if clear:
            self.images.clear()
            self.size = 0
            self.errors.clear()

    def close(self):
        self.suspend(True)
        self.pool.shutdown(wait=False)

    def image(self, film, banner=False):
        if not film or not film.site.enabled:
            return None
        for url in ((film.backdrop, film.poster) if banner else (film.poster,)):
            if not url:
                continue
            key = film.site, url
            if key in self.images:
                self.images.move_to_end(key)
                return self.images[key]
            if self.errors.get(key, 0) > time.monotonic():
                continue
            if self.active and key not in self.requests and len(self.requests) < 16:
                self.errors.pop(key, None)
                self.requests[key] = self.pool.submit(self._fetch, self.token, key, url != film.poster)
            break
        return None

    def _fetch(self, token, key, wide):
        site, url = key
        try:
            data, _ = self.provider.for_site(site, "poster").get(url, min(8, site.timeout), token, MAX_ART_BYTES)
            token.check()
            result = _decode(data, wide)
        except Exception:
            result = None
        if not token.event.is_set():
            self.ready.emit(token, key, result)

    def _loaded(self, token, key, image):
        if token is not self.token:
            return
        self.requests.pop(key, None)
        if image is None:
            self.errors[key] = time.monotonic() + 90
            if len(self.errors) > 256:
                self.errors.popitem(last=False)
        else:
            self.images[key] = image
            self.size += image.sizeInBytes()
            while self.size > MAX_MEMORY or len(self.images) > 80:
                self.size -= self.images.popitem(last=False)[1].sizeInBytes()
        if not self.redraw.isActive():
            self.redraw.start()


# Hues for covers missing from a listing, matched to the dusk sky of the feature area.
SKIES = (("#172e51", "#5980a2", "#f9d3a2"), ("#2c2447", "#ac7682", "#ffd59f"),
         ("#092f43", "#428982", "#ffebb1"), ("#3b212a", "#c26e50", "#ffd295"),
         ("#142443", "#6674af", "#bfddfc"), ("#1a3545", "#63868e", "#ffe7bf"))


@lru_cache(maxsize=60)
def _landscape(title, wide):
    """A deterministic twilight landscape used only when a station has no artwork."""
    rng = random.Random(title)
    top, horizon, moon = rng.choice(SKIES)
    w, h = (1000, 320) if wide else (228, 315)
    image = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    sky = QLinearGradient(0, 0, 0, h)
    sky.setColorAt(0, QColor(top))
    sky.setColorAt(.6, QColor(horizon))
    sky.setColorAt(1, QColor(top))
    p.fillRect(image.rect(), sky)
    p.setPen(Qt.NoPen)
    for _ in range(90 if wide else 35):
        radius = rng.uniform(.35, 1.2)
        p.setBrush(QColor(240, 246, 255, rng.randint(60, 186)))
        p.drawEllipse(QPointF(rng.randrange(w), rng.randrange(int(h * .52))), radius, radius)
    center = QPointF(w * (.74 if wide else rng.uniform(.3, .67)), h * rng.uniform(.31, .46))
    radius = h * (rng.uniform(.14, .21) if wide else rng.uniform(.085, .17))
    halo = QRadialGradient(center, radius * 2.6)
    glow = QColor(moon)
    glow.setAlpha(137)
    halo.setColorAt(0, glow)
    glow.setAlpha(0)
    halo.setColorAt(1, glow)
    p.fillRect(image.rect(), halo)
    p.setBrush(QColor(moon))
    p.drawEllipse(center, radius, radius)
    for i in range(4):
        path = QPainterPath(QPointF(0, h))
        level = h * (.54 + i * .085)
        freq, phase = rng.uniform(32, 90), rng.uniform(0, 8)
        depth = rng.uniform(.06, .135) * h
        offset = 0
        for x in range(-4, w + 6, 4):
            offset = .85 * offset + rng.uniform(-2, 2)
            y = level + depth * math.sin(x / freq + phase) + 7 * math.cos(x / 21) + offset
            path.lineTo(x, y)
        path.lineTo(w, h)
        path.closeSubpath()
        shade = QColor(top).darker(120 + i * 32)
        shade.setAlpha(125 + i * 36)
        p.fillPath(path, shade)
    p.end()
    return image


def draw_cover(p, box, image, title, wide=False):
    if image is None:
        image = _landscape(title, wide)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    ratio = max(box.width() / image.width(), box.height() / image.height())
    w, h = box.width() / ratio, box.height() / ratio
    src = QRectF((image.width() - w) / 2, (image.height() - h) * .35, w, h)
    p.drawImage(box, image, src)


def typography(p, size, bold=False):
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(size)
    font.setBold(bold)
    p.setFont(font)


class PosterDelegate(QStyledItemDelegate):
    def __init__(self, view, art):
        super().__init__(view)
        self.view, self.art = view, art

    def sizeHint(self, option, index):
        return self.view.gridSize()

    def paint(self, p, opt, index):
        film = index.data(Qt.UserRole)
        if not film:
            return
        record = index.data(Qt.UserRole + 1)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(opt.rect).adjusted(2, 2, -12, -12)
        path = QPainterPath()
        path.addRoundedRect(box, 12, 12)
        p.setClipPath(path, Qt.IntersectClip)
        image = self.art.image(film)
        draw_cover(p, box, image, film.title)
        if not image and self.view.ranked:
            p.fillRect(box, QColor(6, 14, 27, 90))
            p.setPen(QColor(255, 255, 255, 96))
            typography(p, int(box.width() * .46), True)
            p.drawText(box.adjusted(0, 0, 0, -10), Qt.AlignCenter, "%02d" % (index.row() + 1))
        shadow = QLinearGradient(0, box.top(), 0, box.bottom())
        shadow.setColorAt(.34, QColor(4, 6, 12, 0))
        shadow.setColorAt(.76, QColor(4, 6, 12, 165))
        shadow.setColorAt(1, QColor(4, 6, 12, 248))
        p.fillRect(box, shadow)
        if film.rating:
            badge = QRectF(box.right() - 53, box.top() + 9, 44, 25)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(5, 8, 14, 216))
            p.drawRoundedRect(badge, 12, 12)
            typography(p, 15, True)
            p.setPen(QColor("#ffda8c"))
            p.drawText(badge, Qt.AlignCenter, "%.1f" % film.rating)
        progress = bool(record and record.episode and not record.completed)
        caption = index.data(Qt.UserRole + 2) or ""
        if progress:
            caption = record.episode + "  " + format_timecode(record.position)
        elif record and record.completed:
            caption = record.episode + "  已看完"
        pad = box.adjusted(11, 0, -11, 0)
        bottom = pad.bottom() - (19 if progress else 9)
        if caption:
            p.setPen(QColor("#c4ccda"))
            typography(p, 12)
            p.drawText(QRectF(pad.left(), bottom - 19, pad.width(), 19), Qt.AlignVCenter,
                       p.fontMetrics().elidedText(caption, Qt.ElideRight, int(pad.width())))
            bottom -= 21
        typography(p, 15, True)
        p.setPen(Qt.white)
        p.drawText(QRectF(pad.left(), bottom - 24, pad.width(), 24), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(film.title, Qt.ElideRight, int(pad.width())))
        if progress and record.duration > 0:
            bar = QRectF(pad.left(), pad.bottom() - 12, pad.width(), 3)
            p.fillRect(bar, QColor(255, 255, 255, 73))
            bar.setWidth(bar.width() * min(1, record.position / record.duration))
            p.fillRect(bar, Qt.white)
        if opt.state & (QStyle.State_MouseOver | QStyle.State_HasFocus | QStyle.State_Selected):
            p.setPen(QPen(QColor("#9dd6ff"), 3))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.restore()


class Posters(QListWidget):
    def __init__(self, art, grid=False):
        super().__init__()
        self.grid = grid
        self.ranked = False
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(grid)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setFrameShape(QListWidget.NoFrame)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if grid else Qt.ScrollBarAlwaysOff)
        self.setCursor(Qt.PointingHandCursor)
        self.setItemDelegate(PosterDelegate(self, art))
        self.setObjectName("posters")
        art.changed.connect(self.viewport().update)
        self._grid_size()

    def _grid_size(self):
        width = max(300, self.viewport().width() - 3)
        columns = max(2, round(width / 166))
        w = max(122, min(198, width // columns))
        h = int((w - 14) * 1.34) + 14
        if self.gridSize() != QSize(w, h):
            self.setGridSize(QSize(w, h))
        if not self.grid:
            self.setFixedHeight(h)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._grid_size()

    def wheelEvent(self, event):
        if not self.grid and event.angleDelta().y() and not event.modifiers() & Qt.ShiftModifier:
            event.ignore()
            return
        super().wheelEvent(event)

    def add(self, film, caption="", record=None):
        item = QListWidgetItem(film.title)
        item.setData(Qt.UserRole, film)
        item.setData(Qt.UserRole + 1, record)
        item.setData(Qt.UserRole + 2, caption)
        item.setToolTip(film.title + "\n" + film.description)
        self.addItem(item)
