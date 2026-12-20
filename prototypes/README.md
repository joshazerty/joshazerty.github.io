# Redesign prototypes

Working prototypes for the graphical rework of the site. Nothing here is
linked from the live pages; open `prototypes/index.html` for the gallery.

    design/            Whole-page design directions (home page, research page)
    figures/molecules/ Molecule rendering style study
    figures/scenes/    Surfaces, clusters and composite research scenes
    figures/diagrams/  Schematics and data diagrams, restyled
    assets/            Shared fonts, portrait, final renders and diagrams

## Shared brief for figure work

The site belongs to a theoretical physical chemist (postdoc, KU Leuven,
Harvey group). It is plain static HTML/CSS, no build step, hosted on GitHub
Pages. The current figures are hand-written inline SVG made of outlines and
hairlines: they read as wireframes. The goal is figures that look highly
professional and polished, but not overloaded.

Rules that hold for every figure:

- **Molecules look like molecules.** Use recognisable element colours
  (refined CPK/Jmol: dark-grey C, white H, red O, blue N, green-yellow F,
  green Cl, gold Au, teal-ish Ru, blue-grey Re, etc.), real 3D geometry
  (RDKit / ASE), proper shading. Do not recolour atoms to fit the site
  palette.
- **Everything else follows the site.** Annotation, arrows, highlights and
  plot accents use the site palette: KU Leuven blue `#004070` (light mode),
  tint `#d4e7f3`, light blue `#52bdec` for dark mode, ink `#16181d`, muted
  `#666d7b`, hairline `#e0e3e9`. One accent, used sparingly. An orange
  `#d9711f` exists for a single "hot"/highlight cue where needed.
- **Light and dark.** The site follows `prefers-color-scheme`. Raster
  renders should be transparent PNG (or WebP) so they sit on either ground;
  check them on `#fcfcfd` and on `#0e1014`.
- **Typography in figures:** labels in a clean sans (the prototypes use
  Archivo, self-hosted in `assets/fonts/`), small, sentence case. Avoid
  monospace labels everywhere: they are part of what makes the current
  figures look like terminal output.
- **Retina:** render rasters at 2x the display size.
- **Restraint:** no gradients-for-the-sake-of-it, no glow soup, no clip-art.
  Think journal cover / high-end lab website, not stock illustration.

Tools installed in this container: `povray` (3.7), Python 3.13 with
`rdkit`, `ase`, `numpy`, `Pillow`; Node with Playwright and Chromium for
screenshots (`require('playwright')`, `chromium.launch()`).
