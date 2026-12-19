"""Text measuring and text-to-path conversion with the self-hosted fonts.

Shaping uses HarfBuzz (uharfbuzz) so kerning matches what the browser
does; outlines come from fontTools.  Glyphs missing from a face (Greek,
double dagger, arrows: the prototype subsets are latin only) fall back to
the small symbol fonts in prototypes/assets/diagrams/fonts/.

Requires: fonttools, brotli, uharfbuzz  (pip install fonttools brotli uharfbuzz)
"""
from __future__ import annotations

import io
import os
from functools import lru_cache

from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

try:
    import uharfbuzz as hb
except ImportError:  # measuring still works, without kerning
    hb = None

from core import parse_markup, f

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
FONTS = os.path.join(PROTO, "assets", "fonts")
SYMS = os.path.join(PROTO, "assets", "diagrams", "fonts")

# family -> {italic: file}
FILES = {
    "Instrument Sans": {False: "instrument-sans-normal-latin.woff2",
                        True: "instrument-sans-italic-latin.woff2"},
    "Archivo": {False: "archivo-latin.woff2"},
    "Newsreader": {False: "newsreader-normal-latin.woff2",
                   True: "newsreader-italic-latin.woff2"},
    "Source Serif 4": {False: "source-serif-normal-latin.woff2",
                       True: "source-serif-italic-latin.woff2"},
    "Geist": {False: "geist-normal-latin.woff2"},
}
SYMBOL_FILES = {
    ("sans", False): "diagram-symbols-sans.woff2",
    ("sans", True): "diagram-symbols-sans-italic.woff2",
    ("serif", False): "diagram-symbols-serif.woff2",
    ("serif", True): "diagram-symbols-serif-italic.woff2",
}
SERIF = {"Newsreader", "Source Serif 4"}

SUB_SCALE = 0.72
SUB_SHIFT = 0.24   # em of the parent size, downwards
SUP_SHIFT = -0.36


class Face:
    def __init__(self, path):
        self.path = path
        tt = TTFont(path)
        self.upem = tt["head"].unitsPerEm
        self.cmap = tt.getBestCmap()
        self.axes = {a.axisTag: (a.minValue, a.defaultValue, a.maxValue)
                     for a in tt["fvar"].axes} if "fvar" in tt else {}
        tt.flavor = None
        buf = io.BytesIO(); tt.save(buf)
        self.data = buf.getvalue()
        self.tt = TTFont(io.BytesIO(self.data))
        self._gs = {}
        self._hb = {}
        self.hmtx = self.tt["hmtx"]
        self.glyph_order = self.tt.getGlyphOrder()

    def loc(self, weight, size):
        loc = {}
        if "wght" in self.axes:
            lo, _, hi = self.axes["wght"]
            loc["wght"] = max(lo, min(hi, weight))
        if "opsz" in self.axes:
            lo, _, hi = self.axes["opsz"]
            loc["opsz"] = max(lo, min(hi, size))
        return loc

    def glyphset(self, loc):
        key = tuple(sorted(loc.items()))
        if key not in self._gs:
            self._gs[key] = self.tt.getGlyphSet(location=loc) if loc else self.tt.getGlyphSet()
        return self._gs[key]

    def hbfont(self, loc):
        key = tuple(sorted(loc.items()))
        if key not in self._hb:
            font = hb.Font(hb.Face(hb.Blob(self.data)))
            if loc:
                font.set_variations(loc)
            self._hb[key] = font
        return self._hb[key]


@lru_cache(maxsize=None)
def face(path) -> Face:
    return Face(path)


def face_for(family, italic):
    files = FILES[family]
    fn = files.get(italic) or files[False]
    return face(os.path.join(FONTS, fn))


def symbol_face(family, italic):
    kind = "serif" if family in SERIF else "sans"
    return face(os.path.join(SYMS, SYMBOL_FILES[(kind, italic)]))


def _segments(text, family, italic):
    """Split text into (face, substring) by glyph coverage."""
    prim = face_for(family, italic)
    sym = symbol_face(family, italic)
    segs = []
    for ch in text:
        fc = prim if ord(ch) in prim.cmap or ch == " " else sym
        if segs and segs[-1][0] is fc:
            segs[-1][1] += ch
        else:
            segs.append([fc, ch])
    return segs


def _shape(fc: Face, text, loc, size, tracking):
    """Return [(glyph_name, x_offset_px, y_offset_px, advance_px)]."""
    s = size / fc.upem
    out = []
    if hb is not None:
        buf = hb.Buffer(); buf.add_str(text); buf.guess_segment_properties()
        hb.shape(fc.hbfont(loc), buf, {"kern": True, "liga": True})
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            name = fc.glyph_order[info.codepoint]
            out.append((name, pos.x_offset * s, -pos.y_offset * s, pos.x_advance * s + tracking))
    else:
        for ch in text:
            name = fc.cmap.get(ord(ch), ".notdef")
            out.append((name, 0, 0, fc.hmtx[name][0] * s + tracking))
    return out


def layout(markup, font):
    """Lay out a markup string with a font spec.

    font = dict(family=, italic_family=, weight=, size=, tracking=, upper=)
    Returns (glyph_runs, width) where glyph_runs are
    (face, loc, size, [(name, x, y)]) in a coordinate frame whose origin is
    the start of the baseline.
    """
    size = font["size"]
    x = 0.0
    runs_out = []
    for run in parse_markup(markup):
        text = run.text.upper() if font.get("upper") else run.text
        it = run.italic or font.get("italic", False)
        fam = font.get("italic_family", font["family"]) if run.italic else font["family"]
        sz = size * (SUB_SCALE if run.shift else 1.0)
        dy = {"": 0.0, "sub": SUB_SHIFT * size, "sup": SUP_SHIFT * size}[run.shift]
        tracking = font.get("tracking", 0.0) * sz
        for fc, seg in _segments(text, fam, it):
            loc = fc.loc(font.get("weight", 400), sz)
            glyphs = []
            for name, xo, yo, adv in _shape(fc, seg, loc, sz, tracking):
                glyphs.append((name, x + xo, dy + yo))
                x += adv
            runs_out.append((fc, loc, sz, glyphs))
    if font.get("tracking"):
        x -= font["tracking"] * size  # no trailing tracking
    return runs_out, x


def measure(markup, font):
    return layout(markup, font)[1]


def to_path_d(markup, font, x, y, anchor="middle"):
    runs, width = layout(markup, font)
    ox = x - {"start": 0.0, "middle": width / 2, "end": width}[anchor]
    parts = []
    for fc, loc, sz, glyphs in runs:
        gs = fc.glyphset(loc)
        s = sz / fc.upem
        for name, gx, gy in glyphs:
            pen = SVGPathPen(gs, ntos=lambda v: (f"{v:.1f}".rstrip("0").rstrip(".") or "0"))
            tp = TransformPen(pen, (s, 0, 0, -s, ox + gx, y + gy))
            gs[name].draw(tp)
            d = pen.getCommands()
            if d:
                parts.append(d)
    return "".join(parts), width
