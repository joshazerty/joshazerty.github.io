#!/usr/bin/env python3
"""Generate index.html (the scene gallery) from out/sizes.json and raw/times.json."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sizes = json.load(open(os.path.join(HERE, "out", "sizes.json")))
times = json.load(open(os.path.join(HERE, "raw", "times.json")))

SCENES = [
    dict(id="ru10-tio2", title="Ru<sub>10</sub> on anatase TiO<sub>2</sub>(101), with water",
         blurb="A compact Ru<sub>10</sub> pyramid (6 + 3 + 1) on the stoichiometric (101) sawtooth surface; "
               "molecular water and Ti<sub>5c</sub>&ndash;OH / bridging OH pairs around the cluster edge, Ru&ndash;OH at two corners, two waters in the gas phase.",
         card=("Catalysis under operating conditions",
               "Supported clusters reshape with temperature, pressure and solvent; we follow the population, not one idealised model."),
         chips=["ab initio thermodynamics", "global optimisation", "metadynamics"]),
    dict(id="stm-au111", title="STM tip over an NHC monolayer on Au(111)",
         blurb="Upright 1,3-dimethylbenzimidazol-2-ylidene bound atop Au (Au&ndash;C 2.07 &Aring;) in a small ordered patch; "
               "a tungsten tip with a single-atom apex above one molecule, with a faint tunnelling cue in the site accent.",
         card=("Surface science",
               "Carbene monolayers on gold: binding, ordering and what the STM actually images."),
         chips=["STM modelling", "self-assembled monolayers", "NHC ligands"]),
    dict(id="re-graphene", title="fac-Re(bpy)(CO)<sub>3</sub>Cl on graphene",
         blurb="Octahedral complex built by hand (Re&ndash;N 2.17, Re&ndash;C 1.92, C&ndash;O 1.15, Re&ndash;Cl 2.48 &Aring;), "
               "resting on its N,N,Cl face: bpy tilted ~32&deg; and Cl at ~3.3 &Aring; above the sheet, the three CO pointing away.",
         card=("Adsorption free energies",
               "How strongly molecular catalysts physisorb on carbon supports, and how that free energy moves with coverage."),
         chips=["dispersion", "free-energy sampling", "heterogenised catalysts"]),
    dict(id="hfa-ice", title="Hexafluoroacetone on an ice I<sub>h</sub> surface",
         blurb="Basal ice I<sub>h</sub> slab with protons on an ice-rule network and dangling OH at the surface; the gem-diol "
               "(CF<sub>3</sub>)<sub>2</sub>C(OH)<sub>2</sub> hydrogen-bonded to the surface, the ketone arriving from the gas phase.",
         card=("Atmospheric and interstellar chemistry",
               "Hydration and uptake of fluorinated ketones on ice, from surface binding to degradation pathways."),
         chips=["ice surfaces", "chemical activation", "RRKM"]),
]

TREAT = {
    "T1": ("Glossy studio",
           "Space-filling surface, ball-and-stick adsorbates, crisp specular highlights, metallic reflection on Au/Ru/W, soft area-light shadows and radiosity AO.",
           "Pros: richest, most &lsquo;3D&rsquo;, gold and the W tip read as metal. Cons: full-saturation surface competes with the adsorbate; hard rectangle in a card; heaviest files."),
    "T2": ("Matte editorial",
           "Satin/clay finish, very large key light, strong but gentle AO; surface atoms desaturated and lifted towards pastel so the adsorbate reads first.",
           "Pros: calm, print-like, the subject clearly leads. Cons: still a full-bleed rectangle; gold loses some sparkle."),
    "T3": ("Fade-out slab",
           "T2 render plus a flat mask pass: only the substrate is faded to transparent with an elliptical vignette; adsorbates, cluster and tip stay opaque.",
           "Pros: no slab edge, sits on any card or ground, works in light and dark. Cons: on the dark ground the light substrate reads as a pale halo; needs a little more room around the subject."),
}


def kb(n):
    return f"{n / 1000:.0f}&nbsp;kB"


def tile(scene, t):
    sz = sizes[f"{scene}-{t}"]
    tm = times.get(f"{scene}-{'T2' if t == 'T3' else t}")
    tm_s = f"{tm:.0f}&nbsp;s render" if tm else ""
    if t == "T3":
        tm_s += f" + {times.get(scene + '-mask', 0):.0f}&nbsp;s mask"
    name, how, verdict = TREAT[t]
    src = f"out/{scene}-{t}-800.webp"
    return f"""
      <figure class="treat">
        <div class="pair">
          <div class="ground light"><img src="{src}" alt="{scene} {name}, light ground" loading="lazy" width="800" height="500"></div>
          <div class="ground dark"><img src="{src}" alt="{scene} {name}, dark ground" loading="lazy" width="800" height="500"></div>
        </div>
        <figcaption>
          <p class="tname"><span>{t}</span> {name}</p>
          <p class="how">{how}</p>
          <p class="verdict">{verdict}</p>
          <p class="meta">1600&times;1000: PNG-8 {kb(sz['png'])} &middot; WebP {kb(sz['webp'])} &middot; lossless PNG {kb(sz['png_lossless'])}<br>{tm_s}
          &middot; <a href="out/{scene}-{t}.png">PNG</a> <a href="out/{scene}-{t}.webp">WebP</a></p>
        </figcaption>
      </figure>"""


def card(sc, mode):
    title, text = sc["card"]
    chips = "".join(f"<li>{c}</li>" for c in sc["chips"])
    return f"""
        <article class="rcard {mode}">
          <div class="rcard-fig"><img src="../../assets/renders/scene-{sc['id']}.webp" alt="" loading="lazy" width="1600" height="1000"></div>
          <div class="rcard-body">
            <h3>{title}</h3>
            <p>{text}</p>
            <ul class="chips">{chips}</ul>
          </div>
        </article>"""


sections = []
for sc in SCENES:
    tiles = "".join(tile(sc["id"], t) for t in ("T1", "T2", "T3"))
    sections.append(f"""
  <section class="scene" id="{sc['id']}">
    <header class="scene-head">
      <h2>{sc['title']}</h2>
      <p>{sc['blurb']}</p>
    </header>
    <div class="treats">{tiles}
    </div>
    <div class="cards">
      <p class="label">In context: research card, final pick (T3), light and dark</p>
      <div class="card-pair">{card(sc, 'light')}{card(sc, 'dark')}
      </div>
    </div>
  </section>""")

swatches = [("H", "#F2F2F2"), ("C", "#3A3F47"), ("N", "#3466C9"), ("O", "#D8382E"), ("F", "#8BCB5E"),
            ("Cl", "#3FB34F"), ("Au", "#E2B23A"), ("Ru", "#2C8C88"), ("Re", "#4E7BA6"), ("Ti", "#A3A9B4"),
            ("W", "#8A93A3")]
sw = "".join(f'<li><i style="background:{c}"></i>{e}</li>' for e, c in swatches)

html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Scene renders &middot; prototypes</title>
<link rel="stylesheet" href="../../assets/fonts/fonts.css">
<style>
  :root {{
    --ink: #16181d; --muted: #666d7b; --hair: #e0e3e9; --bg: #fcfcfd; --dark: #0e1014;
    --accent: #004070; --tint: #d4e7f3;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--ink);
    font: 15px/1.55 'Archivo', 'Instrument Sans', system-ui, sans-serif; }}
  .wrap {{ max-width: 1280px; margin: 0 auto; padding: 0 32px; }}
  sub {{ line-height: 0; }}
  .top {{ padding: 56px 0 28px; border-bottom: 1px solid var(--hair); }}
  .eyebrow {{ font-size: 12.5px; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); margin: 0 0 10px; }}
  h1 {{ font-size: 34px; line-height: 1.15; font-weight: 600; letter-spacing: -.01em; margin: 0 0 14px; }}
  .lede {{ max-width: 760px; color: var(--muted); margin: 0 0 18px; }}
  .lede b {{ color: var(--ink); font-weight: 600; }}
  .swatches {{ list-style: none; display: flex; flex-wrap: wrap; gap: 6px 14px; padding: 0; margin: 0; font-size: 12.5px; color: var(--muted); }}
  .swatches i {{ display: inline-block; width: 11px; height: 11px; border-radius: 50%; margin-right: 5px;
    vertical-align: -1px; box-shadow: inset 0 0 0 1px rgba(0,0,0,.12); }}
  .scene {{ padding: 44px 0 52px; border-bottom: 1px solid var(--hair); }}
  .scene-head h2 {{ font-size: 22px; font-weight: 600; margin: 0 0 6px; letter-spacing: -.005em; }}
  .scene-head p {{ margin: 0 0 22px; color: var(--muted); max-width: 900px; font-size: 14px; }}
  .treats {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 22px; }}
  .treat {{ margin: 0; }}
  .pair {{ display: grid; grid-template-rows: auto auto; border-radius: 10px; overflow: hidden; border: 1px solid var(--hair); }}
  .ground {{ line-height: 0; }}
  .ground.light {{ background: var(--bg); }}
  .ground.dark {{ background: var(--dark); }}
  .ground img {{ width: 100%; height: auto; display: block; }}
  figcaption {{ padding: 12px 2px 0; font-size: 13px; }}
  figcaption p {{ margin: 0 0 6px; }}
  .tname {{ font-weight: 600; font-size: 14px; }}
  .tname span {{ display: inline-block; font-size: 11px; font-weight: 600; color: var(--accent); background: var(--tint);
    border-radius: 4px; padding: 1px 6px; margin-right: 4px; vertical-align: 1px; }}
  .how {{ color: var(--muted); }}
  .verdict {{ color: var(--ink); }}
  .meta {{ color: var(--muted); font-size: 12px; font-variant-numeric: tabular-nums; }}
  .meta a {{ color: var(--accent); margin-left: 4px; }}
  .cards {{ margin-top: 30px; }}
  .label {{ font-size: 12.5px; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); margin: 0 0 12px; }}
  .card-pair {{ display: grid; grid-template-columns: 1fr 1fr; gap: 0; border-radius: 12px; overflow: hidden; border: 1px solid var(--hair); }}
  .card-pair > .rcard.light {{ background: var(--bg); }}
  .card-pair > .rcard.dark {{ background: var(--dark); }}
  .rcard {{ padding: 28px; }}
  .rcard-fig {{ border-radius: 12px; overflow: hidden; line-height: 0; }}
  .rcard.light .rcard-fig {{ background: #ffffff; box-shadow: 0 0 0 1px var(--hair); }}
  .rcard.dark .rcard-fig {{ background: #16191f; box-shadow: 0 0 0 1px #262a33; }}
  .rcard-fig img {{ width: 100%; height: auto; display: block; }}
  .rcard-body {{ padding: 16px 2px 0; }}
  .rcard h3 {{ margin: 0 0 6px; font-size: 18px; font-weight: 600; letter-spacing: -.005em; }}
  .rcard p {{ margin: 0 0 12px; font-size: 14px; color: var(--muted); max-width: 52ch; }}
  .rcard.dark h3 {{ color: #eceef2; }}
  .rcard.dark p {{ color: #9aa1ad; }}
  .chips {{ list-style: none; display: flex; flex-wrap: wrap; gap: 6px; padding: 0; margin: 0; }}
  .chips li {{ font-size: 12px; padding: 3px 9px; border-radius: 999px; border: 1px solid var(--hair); color: var(--muted); }}
  .rcard.dark .chips li {{ border-color: #2a2f39; color: #9aa1ad; }}
  .foot {{ padding: 36px 0 60px; color: var(--muted); font-size: 13px; }}
  .foot code {{ font-size: 12.5px; }}
  @media (max-width: 900px) {{
    .wrap {{ padding: 0 18px; }}
    .treats {{ grid-template-columns: 1fr; }}
    .card-pair {{ grid-template-columns: 1fr; }}
    .rcard {{ padding: 18px; }}
    h1 {{ font-size: 27px; }}
  }}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <p class="eyebrow">Prototypes &middot; figures &middot; scenes</p>
    <h1>Atomistic scenes: surfaces, clusters, adsorbates</h1>
    <p class="lede">Four research scenes, each built as a real structure with ASE/RDKit and ray-traced in POV-Ray 3.7 with radiosity
      (ambient occlusion) and soft area lights. Three treatments per scene, every one shown on the light (<b>#fcfcfd</b>) and the dark
      (<b>#0e1014</b>) ground. Renders are transparent 1600&times;1000 PNG/WebP for an 800&times;500 slot; the tiles here are 800&nbsp;px WebP.
      Same camera for all: 30&deg; elevation, 19&deg; field of view. Render times are wall-clock on a shared 4-CPU container (2&ndash;4 threads per job).</p>
    <ul class="swatches">{sw}</ul>
  </header>
  {''.join(sections)}
  <footer class="foot">
    <p>Recommended: <b>T3 (fade-out slab)</b> for the research page; final picks in <code>prototypes/assets/renders/scene-*.png|webp</code>.
    Re-run: <code>python3 build.py &amp;&amp; python3 render.py -j 2 &amp;&amp; python3 post.py --picks &amp;&amp; python3 gallery.py</code>.</p>
  </footer>
</div>
</body>
</html>
"""
open(os.path.join(HERE, "index.html"), "w").write(html)
print("wrote index.html")
