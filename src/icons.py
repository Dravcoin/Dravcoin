"""Значки DRAVCOIN CORE. Рисуются кодом, поэтому рядом не нужны файлы с картинками."""
import base64
import math
import os
import sys
import struct
import tkinter as tk
import zlib

GOLD, GOLD_DARK = "#e8a317", "#a86f00"
INK, GREEN, RED, BLUE, GREY = "#3d4a5c", "#2e8b57", "#c0392b", "#2f6fbf", "#b9bec6"


def _poly(points):
    def inside(x, y):
        hit, j = False, len(points) - 1
        for i, (xi, yi) in enumerate(points):
            xj, yj = points[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                hit = not hit
            j = i
        return hit
    return inside


def _disc(cx, cy, r, inner=0):
    return lambda x, y: inner * inner <= (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _rect(x1, y1, x2, y2):
    return lambda x, y: x1 <= x <= x2 and y1 <= y <= y2


def _line(x1, y1, x2, y2, width):
    dx, dy = x2 - x1, y2 - y1
    length = dx * dx + dy * dy or 1

    def inside(x, y):
        t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / length))
        return (x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2 <= (width / 2) ** 2
    return inside


def _arc(cx, cy, r, width, start, end):
    """Дуга от угла start до end в градусах, по часовой стрелке от направления вправо."""
    ring = _disc(cx, cy, r + width / 2, r - width / 2)

    def inside(x, y):
        angle = math.degrees(math.atan2(y - cy, x - cx)) % 360
        return ring(x, y) and (start <= angle <= end if start <= end else angle >= start or angle <= end)
    return inside


def _png(size, layers, samples=3):
    """layers — [(фигура на сетке 24x24, цвет)], верхние перекрывают нижние."""
    colours = [(shape, tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))) for shape, c in layers]
    step = 24 / size
    rows = bytearray()
    for py in range(size):
        rows.append(0)
        for px in range(size):
            total, count = [0, 0, 0], 0
            for sy in range(samples):
                for sx in range(samples):
                    x = (px + (sx + .5) / samples) * step
                    y = (py + (sy + .5) / samples) * step
                    for shape, rgb in reversed(colours):
                        if shape(x, y):
                            total = [a + b for a, b in zip(total, rgb)]
                            count += 1
                            break
            rows += bytes([v // count if count else 0 for v in total] + [255 * count // (samples * samples)])

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b"")


def _bars(count):
    return [(_rect(2 + i * 5.3, 17 - i * 4.6, 6 + i * 5.3, 21), GREEN if i < count else GREY) for i in range(4)]


SHAPES = {
    # временный значок монеты (буква D), пока рядом с программой нет своего logo.png
    "coin": [(_disc(12, 12, 11.5), GOLD_DARK), (_disc(12, 12, 9.8), GOLD),
             (_line(9, 7, 9, 17, 2.6), "#ffffff"), (_line(9, 7, 11, 7, 2.6), "#ffffff"),
             (_line(9, 17, 11, 17, 2.6), "#ffffff"), (_arc(11, 12, 5, 2.6, 270, 90), "#ffffff")],
    "overview": [(_poly([(12, 2), (23, 12), (1, 12)]), INK), (_rect(4.5, 11, 19.5, 22), INK),
                 (_rect(9.5, 15, 14.5, 22), GOLD)],
    "send": [(_line(5, 19, 17, 7, 3.4), RED), (_poly([(8, 3), (21, 3), (21, 16)]), RED)],
    "receive": [(_line(18, 4, 9, 13, 3.4), GREEN), (_poly([(5, 7), (5, 17), (15, 17)]), GREEN),
                (_line(3, 21.5, 21, 21.5, 2.4), GREEN)],
    "history": [(shape, INK) for y in (5, 12, 19) for shape in (_disc(3.5, y, 2), _line(8, y, 22, y, 2.6))],
    "mining": [(_line(5, 21, 16, 9, 3), "#8a5a2b"), (_arc(9, 16, 12, 3.2, 245, 355), INK)],
    "mined": [(_disc(12, 12, 10), GOLD_DARK), (_disc(12, 12, 7.5), GOLD), (_line(12, 8, 12, 16, 2), "#ffffff")],
    "pending": [(_disc(12, 12, 10, 8), GREY), (_line(12, 12, 12, 6.5, 2.2), INK), (_line(12, 12, 16, 14, 2.2), INK)],
    "immature": [(_disc(12, 12, 10, 8), GOLD), (_line(12, 12, 12, 6.5, 2.2), GOLD_DARK),
                 (_line(12, 12, 16, 14, 2.2), GOLD_DARK)],
    "synced": [(_disc(12, 12, 11), GREEN), (_line(6.5, 12.5, 10.5, 16.5, 3), "#ffffff"),
               (_line(10.5, 16.5, 17.5, 8, 3), "#ffffff")],
    "lock": [(_arc(12, 10, 5, 2.6, 180, 360), INK), (_rect(5, 10, 19, 21), GOLD_DARK)],
    "unlock": [(_arc(9, 9, 5, 2.6, 180, 360), GREY), (_rect(7, 11, 21, 21), GREY)],
    "merge": [(_line(4, 4, 12, 12, 3), BLUE), (_line(20, 4, 12, 12, 3), BLUE), (_line(12, 12, 12, 19, 3), BLUE),
              (_poly([(6, 15), (18, 15), (12, 23)]), BLUE)],
    "offline": [(_line(6, 6, 18, 18, 3.4), RED), (_line(18, 6, 6, 18, 3.4), RED)],
}
for _n in range(5):
    SHAPES[f"net{_n}"] = _bars(_n)
for _n in range(8):                     # крутящиеся стрелки синхронизации
    _turn = _n * 45
    _layers = []
    for _half in (0, 180):
        _a = (_turn + _half) % 360
        _end = (_a + 130) % 360
        _layers.append((_arc(12, 12, 8, 3, _a, _end), BLUE))
        _r = math.radians(_end)
        _ex, _ey = math.cos(_r), math.sin(_r)
        _layers.append((_poly([(12 + 4.5 * _ex, 12 + 4.5 * _ey), (12 + 11.5 * _ex, 12 + 11.5 * _ey),
                               (12 + 8 * _ex - 5 * _ey, 12 + 8 * _ey + 5 * _ex)]), BLUE))
    SHAPES[f"sync{_n}"] = _layers


def _logo_path():
    """logo.png рядом с программой; в собранном .exe можно положить свой рядом с ним, иначе берётся вшитый."""
    if getattr(sys, "frozen", False):
        outside = os.path.join(os.path.dirname(sys.executable), "logo.png")
        if os.path.exists(outside):
            return outside
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")


LOGO = _logo_path()


def _read_png(path):
    """(ширина, высота, строки RGBA) для обычного 8-битного PNG без чересстрочности."""
    with open(path, "rb") as fh:
        data = fh.read(20_000_000)
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("не PNG")
    pos, packed, palette, alpha = 8, b"", b"", b""
    while pos < len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        kind, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = body
        elif kind == b"tRNS":
            alpha = body
        elif kind == b"IDAT":
            packed += body
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colour]
    if depth != 8 or interlace or not (0 < width <= 2048 and 0 < height <= 2048):
        raise ValueError("нужен 8-битный PNG без чересстрочности, не больше 2048 пикселей")
    stride = width * channels
    raw = zlib.decompressobj().decompress(packed, (stride + 1) * height)
    previous, rows = bytearray(stride), []
    for y in range(height):
        kind = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):                     # снимаем фильтры PNG
            left = line[i - channels] if i >= channels else 0
            up = previous[i]
            corner = previous[i - channels] if i >= channels else 0
            if kind == 1:
                line[i] = (line[i] + left) & 255
            elif kind == 2:
                line[i] = (line[i] + up) & 255
            elif kind == 3:
                line[i] = (line[i] + (left + up) // 2) & 255
            elif kind == 4:
                guess = left + up - corner
                pa, pb, pc = abs(guess - left), abs(guess - up), abs(guess - corner)
                line[i] = (line[i] + (left if pa <= pb and pa <= pc else up if pb <= pc else corner)) & 255
        previous = line
        row = []
        for x in range(width):
            p = line[x * channels:(x + 1) * channels]
            if colour == 6:
                row.append(tuple(p))
            elif colour == 2:
                row.append((p[0], p[1], p[2], 255))
            elif colour == 3:
                i = p[0]
                row.append((*palette[i * 3:i * 3 + 3], alpha[i] if i < len(alpha) else 255))
            elif colour == 4:
                row.append((p[0], p[0], p[0], p[1]))
            else:
                row.append((p[0], p[0], p[0], 255))
        rows.append(row)
    return width, height, rows


def _resize(image, size):
    """Уменьшает картинку до size x size, усредняя точки с учётом прозрачности."""
    width, height, rows = image
    out = bytearray()
    for y in range(size):
        out.append(0)
        top, bottom = y * height // size, max(y * height // size + 1, (y + 1) * height // size)
        for x in range(size):
            left, right = x * width // size, max(x * width // size + 1, (x + 1) * width // size)
            red = green = blue = opaque = 0
            for row in rows[top:bottom]:
                for r, g, b, a in row[left:right]:
                    red, green, blue, opaque = red + r * a, green + g * a, blue + b * a, opaque + a
            count = (bottom - top) * (right - left)
            out += bytes((red // opaque, green // opaque, blue // opaque, opaque // count) if opaque else (0, 0, 0, 0))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    head = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(bytes(out))) + chunk(b"IEND", b"")


class Icons:
    """Значки нужного размера; каждый рисуется один раз."""
    def __init__(self, root):
        self.root, self.cache = root, {}
        try:
            self.logo = _read_png(LOGO) if os.path.exists(LOGO) else None
        except Exception:                 # негодный файл логотипа не должен мешать кошельку
            self.logo = None

    def __call__(self, name, size=16):
        if (name, size) not in self.cache:
            data = _resize(self.logo, size) if name == "coin" and self.logo else _png(size, SHAPES[name])
            self.cache[name, size] = tk.PhotoImage(master=self.root, data=base64.b64encode(data).decode("ascii"))
        return self.cache[name, size]
