"""Build the diagram gallery, the standalone SVG exports and inline snippets.

    cd prototypes/figures/diagrams/src
    python3 build.py            # gallery + exports + inline snippets
    python3 pes.py              # (re)render the 3D potential energy surface rasters
    node shoot.js               # screenshots of the gallery (server must be running)

Requires Python 3.10+, fonttools, brotli, uharfbuzz (text-to-path for exports).
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from styles import STYLES, VARS, var_block, StyleA, StyleB, StyleC   # noqa: E402
from diagrams import DIAGRAMS, WIDE, NARROW                             # noqa: E402
import pes_svg                                                          # noqa: E402

GALLERY_DIR = os.path.normpath(os.path.join(HERE, ".."))
PROTO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
EXPORT_DIR = os.path.join(PROTO, "assets", "diagrams")
INLINE_DIR = os.path.join(EXPORT_DIR, "inline")

# The family exported to assets/diagrams/
RECOMMENDED = StyleA

STYLE_NOTES = {
    "a": ("Soft tinted fills instead of outlines, rounded caps and joins, Instrument Sans labels. "
          "Blue marks the resting state / TDI / route; orange is kept for the one hot cue "
          "(turnover-limiting step, TDTS, MECP, the activated radical).",
          "Reads instantly at card size, quiet on both grounds, closest to a Nature Reviews figure.",
          "The most conventional of the three; depends on good spacing rather than character."),
    "b": ("Near-monochrome ink with one accent, confident strokes, hatching for regions, "
          "Newsreader serif labels with italic symbols and small sans for secondary notes.",
          "Most distinctive and typographic; pairs naturally with a serif-led page design.",
          "Serif labels need a little more size on phones; hatching is busier on dark grounds."),
    "c": ("Same layout with depth: gradient fills under curves, sphere-shaded nodes, a soft shadow under "
          "cards and curves, Archivo labels.",
          "Most 'finished' at a glance and the most graphical-abstract-like.",
          "Shading costs clarity at small sizes and looks heavier on dark; harder to keep consistent "
          "with flat UI elements around it."),
}

FONT_FACE_CSS = """
@font-face{font-family:'Diagram Symbols Sans';font-style:normal;font-weight:300 800;font-display:swap;
  src:url('{p}diagram-symbols-sans.woff2') format('woff2');unicode-range:U+0370-03FF,U+2020-2021,U+2190-21FF,U+00B1,U+2248,U+2260,U+00B7,U+00B0,U+2032-2033,U+221E}
@font-face{font-family:'Diagram Symbols Sans';font-style:italic;font-weight:300 800;font-display:swap;
  src:url('{p}diagram-symbols-sans-italic.woff2') format('woff2');unicode-range:U+0370-03FF,U+2020-2021,U+2190-21FF,U+00B1,U+2248,U+2260,U+00B7,U+00B0,U+2032-2033,U+221E}
@font-face{font-family:'Diagram Symbols Serif';font-style:normal;font-weight:300 800;font-display:swap;
  src:url('{p}diagram-symbols-serif.woff2') format('woff2');unicode-range:U+0370-03FF,U+2020-2021,U+2190-21FF,U+00B1,U+2248,U+2260,U+00B7,U+00B0,U+2032-2033,U+221E}
@font-face{font-family:'Diagram Symbols Serif';font-style:italic;font-weight:300 800;font-display:swap;
  src:url('{p}diagram-symbols-serif-italic.woff2') format('woff2');unicode-range:U+0370-03FF,U+2020-2021,U+2190-21FF,U+00B1,U+2248,U+2260,U+00B7,U+00B0,U+2032-2033,U+221E}
"""


def render(fn, Style, narrow=False, uid="d", text_mode="live"):
    W, H = NARROW if narrow else WIDE
    pen = Style(W, H, uid=uid, narrow=narrow, text_mode=text_mode)
    fn(pen)
    return pen


def gallery():
    css_styles = "\n".join(S(10, 10).css() for S in STYLES)
    sections = []
    counter = 0
    for idx, (key, title, fn, aria) in enumerate(DIAGRAMS + [pes_svg.ENTRY], start=1):
        cols = []
        for S in STYLES:
            tiles = []
            for ground in ("light", "dark"):
                svgs = []
                for narrow in (False, True):
                    counter += 1
                    uid = f"g{counter}"
                    if key == "pes":
                        svg = pes_svg.figure(S, narrow, uid, ground)
                    else:
                        svg = render(fn, S, narrow, uid).svg(aria, extra_class="v-narrow" if narrow else "v-wide")
                    svgs.append(svg)
                tiles.append(f'<div class="tile ground-{ground}"><span class="gl">{ground}</span>{"".join(svgs)}</div>')
            cols.append(f'<div class="col"><h3><b>{S.key.upper()}</b> {S.title[3:]}</h3>{"".join(tiles)}</div>')
        sections.append(
            f'<section class="dg-sec" id="{key}"><header><span class="num">{idx:02d}</span>'
            f'<h2>{title}</h2><p>{aria}</p></header><div class="row">{"".join(cols)}</div></section>')

    notes = []
    for S in STYLES:
        what, pro, con = STYLE_NOTES[S.key]
        notes.append(f'<div class="note"><h3><b>{S.key.upper()}</b> {S.title[3:]}</h3><p>{what}</p>'
                     f'<p><span class="pro">For</span> {pro}</p><p><span class="con">Against</span> {con}</p></div>')

    # phone strip: narrow variants of the recommended family
    phone = []
    for key, title, fn, aria in DIAGRAMS:
        for ground in ("light", "dark"):
            counter += 1
            svg = render(fn, RECOMMENDED, True, f"p{counter}").svg(aria)
            phone.append(f'<figure class="ph ground-{ground}">{svg}<figcaption>{title}</figcaption></figure>')

    html = PAGE.format(
        fontface=FONT_FACE_CSS.replace("{p}", "../../assets/diagrams/fonts/"),
        light=var_block("light", ".ground-light"),
        dark=var_block("dark", ".ground-dark"),
        styles=css_styles,
        notes="".join(notes),
        sections="".join(sections),
        phone="".join(phone),
        rec=RECOMMENDED.title[3:],
    )
    with open(os.path.join(GALLERY_DIR, "index.html"), "w") as fh:
        fh.write(html)
    print("gallery written", len(html) // 1024, "KB")


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Diagram prototypes</title>
<link rel="stylesheet" href="../../assets/fonts/fonts.css">
<style>
{fontface}
{light}
{dark}
.ground-light{{background:#fcfcfd;color:#16181d}}
.ground-dark{{background:#0e1014;color:#e9ebef}}
{styles}
*{{box-sizing:border-box}}
html{{-webkit-text-size-adjust:100%}}
body{{margin:0;background:#f3f4f6;color:#16181d;font:15px/1.55 'Instrument Sans',system-ui,sans-serif}}
.wrap{{max-width:1320px;margin:0 auto;padding:0 20px}}
.top{{padding:44px 0 26px}}
.top h1{{font:600 30px/1.15 'Instrument Sans',sans-serif;letter-spacing:-.02em;margin:0 0 10px}}
.top p{{max-width:72ch;color:#4b5260;margin:0 0 8px}}
.notes{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:22px 0 8px}}
.note{{background:#fff;border:1px solid #e3e6eb;border-radius:12px;padding:16px 18px}}
.note h3,.col h3{{font:600 14px/1.3 'Instrument Sans',sans-serif;margin:0 0 8px;letter-spacing:-.005em}}
.note h3 b,.col h3 b{{display:inline-grid;place-items:center;width:20px;height:20px;border-radius:6px;
  background:#004070;color:#fff;font-size:12px;margin-right:6px}}
.note p{{font-size:13.5px;color:#4b5260;margin:0 0 6px}}
.pro,.con{{font-weight:600;color:#16181d}}
.rec{{margin-top:10px;font-size:14px}}
.dg-sec{{margin:0 0 34px;padding-top:26px;border-top:1px solid #dfe2e7}}
.dg-sec header{{display:grid;grid-template-columns:44px 1fr;column-gap:8px;margin-bottom:14px}}
.dg-sec .num{{grid-row:span 2;font:500 13px/1.9 'Geist Mono',monospace;color:#8a909c}}
.dg-sec h2{{font:600 20px/1.3 'Instrument Sans',sans-serif;margin:0;letter-spacing:-.015em}}
.dg-sec header p{{margin:2px 0 0;color:#5b6270;font-size:13.5px;max-width:90ch}}
.row{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}}
.tile{{position:relative;border-radius:10px;padding:14px 12px 10px;margin-bottom:8px;border:1px solid #e3e6eb}}
.tile.ground-dark{{border-color:#1c2028}}
.tile svg,.ph svg{{display:block;width:100%;height:auto}}
.tile img{{display:block;width:100%;height:auto}}
.gl{{position:absolute;top:8px;right:10px;font:500 10px/1 'Geist Mono',monospace;opacity:.45;letter-spacing:.04em}}
.tile svg.v-narrow{{display:none}}
.phone{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:12px;margin-top:12px}}
.ph{{margin:0;border-radius:10px;padding:12px;border:1px solid #e3e6eb}}
.ph figcaption{{font:500 11px/1.3 'Geist Mono',monospace;opacity:.5;margin-top:6px}}
.ph.ground-dark{{border-color:#1c2028}}
@media (max-width:980px){{.notes{{grid-template-columns:1fr}} .row{{grid-template-columns:1fr}}}}
@media (max-width:560px){{
  .tile svg.v-wide{{display:none}} .tile svg.v-narrow{{display:block}}
  .dg-sec header{{grid-template-columns:1fr}} .dg-sec .num{{grid-row:auto}}
  .phone{{display:none}}
}}
</style>
</head>
<body>
<div class="wrap">
<div class="top">
<h1>Diagram prototypes</h1>
<p>Nine schematics and the potential energy surface from the research page, redrawn in three style
families. Same geometry in every column; only the renderer changes. Each drawing is one inline SVG coloured
through CSS custom properties, so the same markup is shown on the light ground (#fcfcfd) and the dark
ground (#0e1014). Below 560 px the narrow variants are used (360-unit-wide layouts with relatively larger
type).</p>
<p class="rec"><b>Recommended for the site: {rec}.</b> Standalone exports are in
<code>prototypes/assets/diagrams/</code> (text converted to outlines, light by default with a
<code>prefers-color-scheme: dark</code> override).</p>
<div class="notes">{notes}</div>
</div>
{sections}
<section class="dg-sec" id="phone"><header><span class="num">··</span><h2>Phone layouts</h2>
<p>Narrow variants of the recommended family as they appear below 560 px.</p></header>
<div class="phone">{phone}</div></section>
</div>
</body>
</html>
"""


def _vars_css(selector):
    return (var_block("light", selector) +
            "@media (prefers-color-scheme: dark){" + var_block("dark", selector) + "}")


def _minify(css):
    css = re.sub(r"\s*\n\s*", "", css)
    return re.sub(r"\s*([{};:,])\s*", r"\1", css)


def export_family(Style, out_dir, inline_dir=None):
    """Standalone SVGs (text as outlines, own colours, light + dark)."""
    os.makedirs(out_dir, exist_ok=True)
    css = _minify(_vars_css("svg") + Style(10, 10).css())
    for key, title, fn, aria in DIAGRAMS:
        for narrow in (False, True):
            pen = render(fn, Style, narrow, uid="d", text_mode="path")
            svg = pen.svg(aria, style_block=css)
            W, H = (NARROW if narrow else WIDE)
            svg = svg.replace("<svg ", f'<svg width="{W}" height="{H}" ', 1)
            name = key + ("-narrow" if narrow else "") + ".svg"
            with open(os.path.join(out_dir, name), "w") as fh:
                fh.write(svg)
    # PES: raster embedded as a data URI (an SVG loaded via <img> cannot fetch files)
    svg = pes_svg.figure(Style, False, "pes", "light", embed=True, text_mode="path")
    i = svg.index(">") + 1
    svg = svg[:i] + f"<style>{css}</style>" + svg[i:]
    svg = svg.replace("<svg ", '<svg width="480" height="300" ', 1).replace(' v-wide"', '"', 1)
    with open(os.path.join(out_dir, "pes.svg"), "w") as fh:
        fh.write(svg)
    if inline_dir:
        os.makedirs(inline_dir, exist_ok=True)
        for key, title, fn, aria in DIAGRAMS:
            for narrow in (False, True):
                pen = render(fn, Style, narrow, uid=key + ("-n" if narrow else ""), text_mode="live")
                name = key + ("-narrow" if narrow else "") + ".svg"
                with open(os.path.join(inline_dir, name), "w") as fh:
                    fh.write(pen.svg(aria) + "\n")
        sheet = ("/* Diagram styles for inline SVG snippets (family " + Style.title[3:] + ").\n"
                 "   Load once per page, after the site fonts (Instrument Sans / Archivo / Newsreader).\n"
                 "   Colours follow prefers-color-scheme; override --dg-paper to match the card ground. */\n"
                 + FONT_FACE_CSS.replace("{p}", "../fonts/") + "\n"
                 + _vars_css(":root") + "\n" + Style(10, 10).css() + "\n"
                 + "svg.dg{display:block;width:100%;height:auto}\n")
        with open(os.path.join(inline_dir, "diagrams.css"), "w") as fh:
            fh.write(sheet)
    print("exported", Style.title, "->", out_dir)


if __name__ == "__main__":
    gallery()
    export_family(RECOMMENDED, EXPORT_DIR, INLINE_DIR)
    for S in STYLES:
        if S is not RECOMMENDED:
            export_family(S, os.path.join(GALLERY_DIR, "exports-alt", S.key))
