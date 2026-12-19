#!/usr/bin/env python3
"""Build ../index.html (the style-study gallery) from ../out/manifest.json.

    python3 make_gallery.py

Rasters are shown as <img>; SVG styles are inlined twice (light and dark
ground) with prefixed ids so each copy picks up its ground's CSS variables.
"""

import gzip
import io
import json
import os
import re
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from molrender import STYLES  # noqa: E402
from molecules import MOLECULES  # noqa: E402

ROOT = os.path.normpath(os.path.join(HERE, ".."))
OUT = os.path.join(ROOT, "out")
SMALL_W = 245     # CSS px for the molecule inside one ground tile (half-width card)
LARGE_W = 535     # ... inside a full-width card
WIDE = ("re-bpy", "quinoxaline", "fe-porphine")
SHORT = {"glossy": "Glossy", "matte": "Matte", "licorice": "Licorice", "vdw": "Space-filling",
         "svg": "Vector", "illustrative": "Illustrative"}
VERDICT = {"glossy": "Runner-up; best for one hero", "matte": "Recommended default",
           "licorice": "Dense structures only", "vdw": "When shape is the point",
           "svg": "Vector fallback, inline schemes", "illustrative": "Thumbnails only"}
RECOMMENDED = "matte"

NOTES = {
    "glossy": dict(
        look="The classic computational-chemistry figure (CYLview / journal cover): "
             "lacquered spheres, a crisp hot-spot and a faint softbox sheen. Reads as "
             "&lsquo;serious chemistry&rsquo; instantly.",
        dark="Good. A cool rim light and Fresnel sheen keep carbon readable on #0e1014; "
             "hydrogen stays grey-shaded on white.",
        weight="Heaviest of the ball-and-stick rasters (sharp highlights compress less). "
               "WebP roughly halves it.",
        edit="Re-render only (seconds to a minute per molecule). Colours, radii and "
             "lighting are presets in <code>molrender.py</code>.",
        verdict="Strong runner-up. Slightly busier than S2 when many molecules share a page; "
                "the best choice for a single hero image."),
    "matte": dict(
        look="Satin / clay finish under a large soft key, fill and rim light, with "
             "radiosity ambient occlusion. Calm, modern, editorial; the geometry does the "
             "talking rather than the highlights.",
        dark="Very good. The rim light outlines every atom, and the lifted carbon "
             "(#4B515B) separates from the dark ground without looking grey on white.",
        weight="Lightest of the shaded rasters: smooth tonal ramps compress well. "
               "Small molecules are 20&ndash;50 kB as PNG, less as WebP.",
        edit="Re-render only. Same rig, same scale for every molecule, so new species "
             "drop into a scheme next to old ones.",
        verdict="Recommended for the site: polished without shouting, consistent across "
                "pages, works on both themes."),
    "licorice": dict(
        look="Thin sticks with half-bond colours and rounded joints. Bond topology first; "
             "the metal gets a slightly larger joint so it still anchors the eye.",
        dark="Good; the satin highlight runs along each stick. H tips are small on dark.",
        weight="Lightest raster overall (few large shaded areas).",
        edit="Re-render only.",
        verdict="Good for dense structures and conformers; too sparse as the main look "
                "for small molecules."),
    "vdw": dict(
        look="Space-filling van der Waals spheres with soft occlusion in the crevices. "
             "Shows size and shape (the fluorine sheath of CF<sub>3</sub> groups, "
             "the buried metal), not bonding.",
        dark="Good: large shaded areas read on either ground.",
        weight="Largest images (vdW radii make every molecule bigger at the same scale).",
        edit="Re-render only.",
        verdict="Use alongside S2 where shape or crowding is the point (adsorption, "
                "steric arguments); not as the default."),
    "svg": dict(
        look="Pure vector: depth-sorted spheres with radial gradients, specular dot, thin "
             "rim and a bounce-light edge; bonds are shaded cylinders that emerge from the "
             "spheres with elliptical caps and a contact shadow; light depth fog.",
        dark="Follows the page through CSS variables (<code>--mol-fog</code>, "
             "<code>--mol-c-*</code> lift carbon on dark).",
        weight="Small: 5&ndash;30 kB raw, a few kB gzipped. Inline, so no extra request.",
        edit="Fully editable text: recolour or relabel by hand, or regenerate in "
             "milliseconds. Labels and arrows can live in the same SVG.",
        verdict="Best vector fallback and a good fit for small inline schemes; cannot match "
                "the soft shadows and occlusion of the rasters."),
    "illustrative": dict(
        look="Goodsell-like: flat pastel CPK fills, a bold outer silhouette, and interior "
             "lines only where an atom steps forward in depth.",
        dark="Works; the silhouette disappears on dark but the flat fills carry the shape.",
        weight="Tiny (1&ndash;8 kB).",
        edit="Fully editable.",
        verdict="Charming at protein scale, but small molecules read as stacked discs. "
                "Keep for schematic thumbnails only."),
}


def human(n):
    return f"{n/1024:.0f} kB" if n >= 10240 else f"{n/1024:.1f} kB"


def webp_size(path):
    im = Image.open(path)
    b = io.BytesIO()
    im.save(b, "WEBP", quality=90, method=6)
    return len(b.getvalue())


def svg_variant(svg, tag):
    s = re.sub(r'id="([^"]+)"', lambda m: f'id="{tag}{m.group(1)}"', svg)
    s = re.sub(r"url\(#", f"url(#{tag}", s)
    return s


def main():
    manifest = json.load(open(os.path.join(OUT, "manifest.json")))
    order = [k for k in MOLECULES if k not in WIDE] + [k for k in WIDE if k in MOLECULES]
    sections = []
    summary_rows = []
    for st, sdef in STYLES.items():
        if st not in manifest:
            continue
        recs = manifest[st]
        is_svg = sdef["kind"] != "pov"
        # one display scale per style that fits both card sizes
        def natural_w(k):
            if is_svg:
                svg = open(os.path.join(OUT, recs[k]["file"])).read()
                return 2 * float(re.search(r'width="([\d.]+)"', svg).group(1))
            return recs[k]["px"][0]
        small = max(natural_w(k) for k in order if k in recs and k not in WIDE)
        large = max(natural_w(k) for k in order if k in recs and k in WIDE)
        scale = min(0.5, SMALL_W / small, LARGE_W / large)
        cards = []
        total = total_alt = 0
        for k in order:
            if k not in recs:
                continue
            r = recs[k]
            path = os.path.join(OUT, r["file"])
            _, label, formula, _ = MOLECULES[k]
            if is_svg:
                svg = open(path).read()
                svg = re.sub(r"^<svg ", "<svg ", svg.strip())
                w = float(re.search(r'width="([\d.]+)"', svg).group(1))
                h = float(re.search(r'height="([\d.]+)"', svg).group(1))
                style_attr = f'style="width:{2*w*scale:.1f}px;height:{2*h*scale:.1f}px"'
                a = svg_variant(svg, "L").replace("<svg ", f"<svg {style_attr} ", 1)
                b = svg_variant(svg, "D").replace("<svg ", f"<svg {style_attr} ", 1)
                raw = os.path.getsize(path)
                gz = len(gzip.compress(open(path, "rb").read(), 9))
                total += raw; total_alt += gz
                size_txt = f"SVG {human(raw)} &middot; {human(gz)} gzip"
                light, dark = a, b
            else:
                w, h = r["px"]
                src = os.path.relpath(path, ROOT)
                img = (f'<img src="{src}" width="{w*scale:.0f}" height="{h*scale:.0f}" '
                       f'alt="{re.sub("<[^>]+>", "", label)}, {sdef["label"]}" loading="lazy">')
                wp = webp_size(path)
                total += r["bytes"]; total_alt += wp
                size_txt = f"PNG {human(r['bytes'])} &middot; WebP {human(wp)} &middot; {w}&times;{h}"
                light = dark = img
            cards.append(f'''
      <figure class="card{' wide' if k in WIDE else ''}">
        <div class="pair">
          <div class="ground light">{light}</div>
          <div class="ground dark">{dark}</div>
        </div>
        <figcaption><span class="name">{label}</span><span class="formula">{formula}</span>
          <span class="size">{size_txt}</span></figcaption>
      </figure>''')
        n = NOTES[st]
        num, name = sdef["label"].split(" ", 1)
        rec = st == RECOMMENDED
        alt_name = "gzip" if is_svg else "WebP"
        sections.append(f'''
  <section class="style{' is-rec' if rec else ''}" id="{st}">
    <header class="style-head">
      <p class="eyebrow">{num}{' &middot; <span class="rec">Recommended</span>' if rec else ''}</p>
      <h2>{name}</h2>
      <p class="verdict">{n["verdict"]}</p>
    </header>
    <dl class="notes">
      <div><dt>Look</dt><dd>{n["look"]}</dd></div>
      <div><dt>Dark mode</dt><dd>{n["dark"]}</dd></div>
      <div><dt>File weight</dt><dd>{n["weight"]} <span class="tot">All seven: {human(total)}
        ({human(total_alt)} {alt_name}).</span></dd></div>
      <div><dt>Editability</dt><dd>{n["edit"]}</dd></div>
    </dl>
    <div class="grid">{"".join(cards)}
    </div>
  </section>''')
        summary_rows.append(
            f'<tr{" class=is-rec" if rec else ""}><th><a href="#{st}">{num}</a></th><td>{name}</td>'
            f'<td>{"Vector" if is_svg else "Raster (POV-Ray)"}</td><td>{human(total)}</td>'
            f'<td>{human(total_alt)} {alt_name}</td><td>{VERDICT[st]}</td></tr>')

    nav = "".join(f'<a href="#{st}">{STYLES[st]["label"].split(" ", 1)[0]} {SHORT[st]}</a>'
                  for st in STYLES if st in manifest)
    html = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Molecule rendering, style study</title>
<link rel="stylesheet" href="../../assets/fonts/fonts.css">
<style>
  :root {{
    --ink: #16181d; --muted: #666d7b; --hair: #e0e3e9; --accent: #004070; --tint: #d4e7f3;
    --page: #f3f4f6;
  }}
  * {{ box-sizing: border-box; }}
  html {{ background: var(--page); }}
  body {{ margin: 0; color: var(--ink); font: 15px/1.55 'Instrument Sans', system-ui, sans-serif;
         -webkit-font-smoothing: antialiased; }}
  .wrap {{ max-width: 1240px; margin: 0 auto; padding: 0 32px; }}
  header.top {{ padding-top: 64px; padding-bottom: 28px; }}
  .kicker, .eyebrow, dt, .nav a, th, .size {{ font-family: 'Archivo', system-ui, sans-serif; }}
  .kicker {{ margin: 0 0 14px; font-size: 12px; letter-spacing: .08em; text-transform: uppercase;
            color: var(--accent); font-weight: 600; }}
  h1 {{ font: 600 40px/1.1 'Archivo', system-ui, sans-serif; letter-spacing: -.02em; margin: 0 0 16px; }}
  .lede {{ max-width: 760px; color: #3d424c; font-size: 17px; margin: 0; }}
  .facts {{ display: flex; flex-wrap: wrap; gap: 8px 28px; margin: 22px 0 0; padding: 0; list-style: none;
           color: var(--muted); font-size: 13px; }}
  .facts b {{ color: var(--ink); font-weight: 600; }}
  .nav {{ position: sticky; top: 0; z-index: 5; background: color-mix(in srgb, var(--page) 88%, transparent);
         backdrop-filter: blur(8px); border-bottom: 1px solid var(--hair); }}
  .nav .wrap {{ display: flex; gap: 4px; padding-top: 10px; padding-bottom: 10px; overflow-x: auto; }}
  .nav a {{ font-size: 13px; font-weight: 600; color: var(--muted); text-decoration: none;
           padding: 5px 12px; border-radius: 999px; white-space: nowrap; }}
  .nav a:hover {{ color: var(--accent); background: var(--tint); }}
  .summary {{ margin: 36px 0 8px; border-collapse: collapse; width: 100%; font-size: 14px;
             background: #fff; border: 1px solid var(--hair); border-radius: 12px; overflow: hidden; }}
  .summary th, .summary td {{ text-align: left; padding: 10px 16px; border-top: 1px solid var(--hair); }}
  .summary thead th {{ border-top: 0; font-size: 12px; color: var(--muted); font-weight: 600;
                      letter-spacing: .04em; text-transform: uppercase; }}
  .summary a {{ color: var(--accent); text-decoration: none; font-weight: 600; }}
  .summary tr.is-rec td, .summary tr.is-rec th {{ background: #eef5fa; }}
  section.style {{ padding: 64px 0 8px; }}
  .style-head {{ display: grid; grid-template-columns: 1fr; gap: 6px; margin-bottom: 22px; }}
  .eyebrow {{ margin: 0; font-size: 12px; font-weight: 600; letter-spacing: .08em; color: var(--muted);
             text-transform: uppercase; }}
  .rec {{ color: var(--accent); }}
  h2 {{ font: 600 28px/1.15 'Archivo', system-ui, sans-serif; letter-spacing: -.015em; margin: 0; }}
  .verdict {{ margin: 4px 0 0; color: #3d424c; max-width: 820px; }}
  .notes {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 0; margin: 0 0 28px;
           border-top: 1px solid var(--hair); border-bottom: 1px solid var(--hair); }}
  .notes > div {{ padding: 14px 20px 16px 0; }}
  .notes > div + div {{ padding-left: 20px; border-left: 1px solid var(--hair); }}
  dt {{ font-size: 11px; font-weight: 600; letter-spacing: .07em; text-transform: uppercase;
       color: var(--muted); margin-bottom: 6px; }}
  dd {{ margin: 0; font-size: 13.5px; line-height: 1.5; color: #333842; }}
  .tot {{ display: block; margin-top: 6px; color: var(--muted); }}
  code {{ font-size: 12.5px; background: #e9ecf1; padding: 1px 4px; border-radius: 4px; }}
  .grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }}
  .card.wide {{ grid-column: 1 / -1; }}
  .card {{ margin: 0; background: #fff; border: 1px solid var(--hair); border-radius: 14px; overflow: hidden;
          display: flex; flex-direction: column; }}
  .pair {{ display: grid; grid-template-columns: 1fr 1fr; flex: 1; }}
  .ground {{ display: grid; place-items: center; padding: 30px 20px; }}
  .ground img, .ground svg {{ display: block; max-width: 100%; height: auto; }}
  .light {{ background: #fcfcfd; --mol-fog: #fcfcfd; }}
  .dark {{ background: #0e1014; --mol-fog: #0e1014; --mol-ink: #050608;
          --mol-c-hi: #8b929d; --mol-c-mid: #4a505a; --mol-c-lo: #1c1f25; }}
  figcaption {{ display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; padding: 12px 16px 14px;
               border-top: 1px solid var(--hair); font-size: 13.5px; }}
  .name {{ font-weight: 600; }}
  .formula {{ color: var(--muted); }}
  .size {{ margin-left: auto; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }}
  .is-rec .card {{ border-color: #b9d3e6; }}
  footer {{ padding: 56px 0 72px; color: var(--muted); font-size: 13px; }}
  footer code {{ background: #e9ecf1; }}
  @media (max-width: 1000px) {{
    .notes {{ grid-template-columns: 1fr 1fr; }}
    .notes > div:nth-child(3) {{ padding-left: 0; border-left: 0; }}
    .notes > div:nth-child(n+3) {{ border-top: 1px solid var(--hair); }}
  }}
  @media (max-width: 760px) {{
    .wrap {{ padding: 0 16px; }}
    header.top {{ padding-top: 36px; }}
    .summary {{ font-size: 13px; }}
    h1 {{ font-size: 30px; }}
    .lede {{ font-size: 15.5px; }}
    .grid {{ grid-template-columns: 1fr; gap: 14px; }}
    .notes {{ grid-template-columns: 1fr; }}
    .notes > div, .notes > div + div {{ padding: 12px 0; border-left: 0; }}
    .notes > div + div {{ border-top: 1px solid var(--hair); }}
    .ground {{ padding: 16px 8px; }}
    .summary th:nth-child(6), .summary td:nth-child(6) {{ display: none; }}
    .summary th:nth-child(3), .summary td:nth-child(3) {{ display: none; }}
    .summary th, .summary td {{ padding: 8px 10px; }}
    section.style {{ padding-top: 44px; }}
  }}
</style>
</head>
<body>
<header class="top wrap">
  <p class="kicker">Prototype &middot; figures / molecules</p>
  <h1>Molecule rendering, style study</h1>
  <p class="lede">Seven molecules from the site&rsquo;s research pages, each drawn in six candidate styles
  with one camera, one lighting rig and one length scale, so a figure made next year still sits
  next to one made today. Every render is shown on the light ground and on the dark ground.</p>
  <ul class="facts">
    <li><b>Scale</b> 100 px/&Aring; in rasters (2&times;), 50 CSS px/&Aring; in SVG</li>
    <li><b>Geometry</b> RDKit ETKDG + MMFF94; Re species built from crystal bond lengths</li>
    <li><b>Colours</b> shared refined CPK table</li>
    <li><b>Within a style</b> all molecules shown at one common scale</li>
  </ul>
  <table class="summary">
    <thead><tr><th>Style</th><th>Name</th><th>Kind</th><th>All seven</th><th>Compressed</th><th>Verdict</th></tr></thead>
    <tbody>{"".join(summary_rows)}</tbody>
  </table>
</header>
<nav class="nav"><div class="wrap">{nav}</div></nav>
<main class="wrap">{"".join(sections)}
</main>
<footer class="wrap">
  Rendered with <code>render/molrender.py</code> (POV-Ray 3.7 with radiosity for rasters, hand-written SVG
  for vectors). Re-run: <code>python3 render/render_all.py &amp;&amp; python3 render/make_gallery.py</code>.
</footer>
</body>
</html>
'''
    with open(os.path.join(ROOT, "index.html"), "w") as fh:
        fh.write(html)
    print("wrote", os.path.join(ROOT, "index.html"))


if __name__ == "__main__":
    main()
