"""Shared helpers: locked style, ticks, SVG escaping, zero-dependency PNG rasterizer.

The rasterizer is the fallback when matplotlib is unavailable: it renders the
same primitives (axes, grid, lines, bars, markers, ASCII text) so a PNG is
always produced. Non-ASCII text in fallback PNGs is drawn as boxes and flagged
in the render report; the SVG always carries exact text.
"""
import json, math, os, struct, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
STYLE_PATH = os.path.join(HERE, "..", "assets", "style.json")

def load_style(path=None):
    with open(path or STYLE_PATH, encoding="utf-8") as f:
        return json.load(f)

def palette_color(style, i):
    pal = style["palette"]["categorical"]
    return pal[i % len(pal)]

def marker(style, i):
    m = style["markers"]
    return m[i % len(m)]

def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))

def fmt_num(v):
    if v is None: return ""
    if isinstance(v, str): return v
    if float(v) == int(v) and abs(v) < 1e7: return str(int(v))
    return ("%.4g" % v)

def nice_ticks(lo, hi, n=5):
    if lo == hi: lo, hi = lo - 1, hi + 1
    span = hi - lo
    step0 = span / max(n - 1, 1)
    mag = 10 ** math.floor(math.log10(step0))
    step = min([1, 2, 2.5, 5, 10], key=lambda m: abs(m * mag - step0)) * mag
    start = math.floor(lo / step) * step
    ticks, t = [], start
    while t <= hi + step * 0.5 and len(ticks) < 12:
        ticks.append(round(t, 10)); t += step
    return ticks

def panel_label(n):
    """0->(a) ... 25->(z), 26->(aa), 27->(ab): sequential panel labels
    that stay readable past 26 panels (chr() would yield {( | } ~)."""
    s, n = "", n + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(ord("a") + r) + s
    return f"({s})"

def slugify(s, fallback="figure"):
    out = "".join(c if c.isalnum() else "_" for c in str(s).strip().lower())
    out = "_".join(p for p in out.split("_") if p)
    return out[:48] or fallback

# ---------- zero-dependency PNG ----------
def write_png(path, width, height, rgb_rows):
    raw = b"".join(b"\x00" + row for row in rgb_rows)
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f: f.write(png)
    return len(png)

def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

# 5x7 bitmap font (ASCII printable subset), rows as bit strings
_FONT = {
" ": ["00000"]*7, "!": ["00100","00100","00100","00100","00100","00000","00100"],
"(": ["00010","00100","01000","01000","01000","00100","00010"],
")": ["01000","00100","00010","00010","00010","00100","01000"],
"+": ["00000","00100","00100","01110","00100","00100","00000"],
",": ["00000","00000","00000","00000","00100","00100","01000"],
"-": ["00000","00000","00000","01110","00000","00000","00000"],
".": ["00000","00000","00000","00000","00000","00000","00100"],
"/": ["00001","00010","00010","00100","01000","01000","10000"],
"0": ["01110","10001","10011","10101","11001","10001","01110"],
"1": ["00100","01100","00100","00100","00100","00100","01110"],
"2": ["01110","10001","00001","00110","01000","10000","11111"],
"3": ["01110","10001","00001","00110","00001","10001","01110"],
"4": ["00010","00110","01010","10010","11111","00010","00010"],
"5": ["11111","10000","11110","00001","00001","10001","01110"],
"6": ["00110","01000","10000","11110","10001","10001","01110"],
"7": ["11111","00001","00010","00100","01000","01000","01000"],
"8": ["01110","10001","10001","01110","10001","10001","01110"],
"9": ["01110","10001","10001","01111","00001","00010","01100"],
":": ["00000","00100","00000","00000","00000","00100","00000"],
"=": ["00000","00000","11111","00000","11111","00000","00000"],
"%": ["11001","11010","00010","00100","01000","01011","10011"],
"A": ["01110","10001","10001","11111","10001","10001","10001"],
"B": ["11110","10001","10001","11110","10001","10001","11110"],
"C": ["01110","10001","10000","10000","10000","10001","01110"],
"D": ["11100","10010","10001","10001","10001","10010","11100"],
"E": ["11111","10000","10000","11110","10000","10000","11111"],
"F": ["11111","10000","10000","11110","10000","10000","10000"],
"G": ["01110","10001","10000","10111","10001","10001","01111"],
"H": ["10001","10001","10001","11111","10001","10001","10001"],
"I": ["01110","00100","00100","00100","00100","00100","01110"],
"J": ["00111","00010","00010","00010","00010","10010","01100"],
"K": ["10001","10010","10100","11000","10100","10010","10001"],
"L": ["10000","10000","10000","10000","10000","10000","11111"],
"M": ["10001","11011","10101","10101","10001","10001","10001"],
"N": ["10001","11001","10101","10011","10001","10001","10001"],
"O": ["01110","10001","10001","10001","10001","10001","01110"],
"P": ["11110","10001","10001","11110","10000","10000","10000"],
"Q": ["01110","10001","10001","10001","10101","10010","01101"],
"R": ["11110","10001","10001","11110","10100","10010","10001"],
"S": ["01111","10000","10000","01110","00001","00001","11110"],
"T": ["11111","00100","00100","00100","00100","00100","00100"],
"U": ["10001","10001","10001","10001","10001","10001","01110"],
"V": ["10001","10001","10001","10001","10001","01010","00100"],
"W": ["10001","10001","10001","10101","10101","11011","10001"],
"X": ["10001","01010","00100","00100","00100","01010","10001"],
"Y": ["10001","01010","00100","00100","00100","00100","00100"],
"Z": ["11111","00001","00010","00100","01000","10000","11111"],
"[": ["00110","00100","00100","00100","00100","00100","00110"],
"]": ["01100","00100","00100","00100","00100","00100","01100"],
"_": ["00000","00000","00000","00000","00000","00000","11111"],
"a": ["00000","00000","01110","00001","01111","10001","01111"],
"b": ["10000","10000","11110","10001","10001","10001","11110"],
"c": ["00000","00000","01110","10001","10000","10001","01110"],
"d": ["00001","00001","01111","10001","10001","10001","01111"],
"e": ["00000","00000","01110","10001","11111","10000","01110"],
"f": ["00110","01001","01000","11110","01000","01000","01000"],
"g": ["00000","01111","10001","10001","01111","00001","01110"],
"h": ["10000","10000","11110","10001","10001","10001","10001"],
"i": ["00100","00000","01100","00100","00100","00100","01110"],
"j": ["00010","00000","00110","00010","00010","10010","01100"],
"k": ["10000","10000","10010","10100","11000","10100","10010"],
"l": ["01100","00100","00100","00100","00100","00100","01110"],
"m": ["00000","00000","11010","10101","10101","10101","10101"],
"n": ["00000","00000","11110","10001","10001","10001","10001"],
"o": ["00000","00000","01110","10001","10001","10001","01110"],
"p": ["00000","00000","11110","10001","11110","10000","10000"],
"q": ["00000","00000","01111","10001","01111","00001","00001"],
"r": ["00000","00000","10110","11001","10000","10000","10000"],
"s": ["00000","00000","01111","10000","01110","00001","11110"],
"t": ["01000","01000","11100","01000","01000","01001","00110"],
"u": ["00000","00000","10001","10001","10001","10011","01101"],
"v": ["00000","00000","10001","10001","10001","01010","00100"],
"w": ["00000","00000","10001","10101","10101","10101","01010"],
"x": ["00000","00000","10001","01010","00100","01010","10001"],
"y": ["00000","00000","10001","10001","01111","00001","01110"],
"z": ["00000","00000","11111","00010","00100","01000","11111"],
}
_BOX = ["11111","10001","10001","10001","10001","10001","11111"]

class Canvas:
    def __init__(self, w, h, bg=(255, 255, 255)):
        self.w, self.h = w, h
        self.px = bytearray(bytes(bg) * (w * h))
        self.non_ascii = 0
    def set(self, x, y, rgb):
        x, y = int(round(x)), int(round(y))
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i+3] = bytes(rgb)
    def rect(self, x0, y0, x1, y1, rgb, fill=True, width=1):
        if fill:
            for y in range(int(min(y0, y1)), int(max(y0, y1)) + 1):
                for x in range(int(min(x0, x1)), int(max(x0, x1)) + 1):
                    self.set(x, y, rgb)
        else:
            for k in range(width):
                self.line(x0 + k, y0, x0 + k, y1, rgb); self.line(x1 - k, y0, x1 - k, y1, rgb)
                self.line(x0, y0 + k, x1, y0 + k, rgb); self.line(x0, y1 - k, x1, y1 - k, rgb)
    def line(self, x0, y0, x1, y1, rgb, width=1):
        steps = max(int(abs(x1 - x0)), int(abs(y1 - y0)), 1)
        r = max(width // 2, 0)
        for s in range(steps + 1):
            x = x0 + (x1 - x0) * s / steps; y = y0 + (y1 - y0) * s / steps
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    self.set(x + dx, y + dy, rgb)
    def circle(self, cx, cy, rad, rgb, fill=True):
        for y in range(int(cy - rad), int(cy + rad) + 1):
            for x in range(int(cx - rad), int(cx + rad) + 1):
                d = (x - cx) ** 2 + (y - cy) ** 2
                if (d <= rad * rad) if fill else (abs(d - rad * rad) <= rad):
                    self.set(x, y, rgb)
    def text(self, x, y, s, rgb, scale=2, anchor="start"):
        s = str(s)
        w = len(s) * 6 * scale - scale
        if anchor == "middle": x -= w / 2
        elif anchor == "end": x -= w
        for ci, ch in enumerate(s):
            glyph = _FONT.get(ch)
            if glyph is None:
                glyph = _BOX; self.non_ascii += 1
            for ry, row in enumerate(glyph):
                for rx, bit in enumerate(row):
                    if bit == "1":
                        for dy in range(scale):
                            for dx in range(scale):
                                self.set(x + ci * 6 * scale + rx * scale + dx,
                                         y + ry * scale + dy, rgb)
        return w
    def text_width(self, s, scale=2):
        return len(str(s)) * 6 * scale - scale
    def save(self, path):
        rows = [bytes(self.px[y * self.w * 3:(y + 1) * self.w * 3]) for y in range(self.h)]
        return write_png(path, self.w, self.h, rows)

def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])
