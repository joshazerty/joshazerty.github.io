# joshazerty.github.io

Personal research site for Joshua M. Sims, served by GitHub Pages at
<https://joshazerty.github.io>.

Plain static HTML and CSS. No build step, no framework, no dependencies, no
tracking. Edit a file, commit, push, and the site updates.

## Layout

    index.html            Home: intro, then the latest six news items
    research.html         Research directions in full, with key papers and links
    news.html             Full news list, newest first
    publications.html     Full publication and conference list
    software.html         Public code
    teaching.html         Courses, supervision, outreach
    cv.html               Web CV
    assets/css/site.css   All styling, including design tokens at the top
    assets/fonts/         Self-hosted Archivo and JetBrains Mono (latin subsets)
    assets/img/           Portrait, favicon and the explainer images
    assets/img/renders/   Rendered 3D figures (.webp with a .png fallback)
    assets/img/diagrams/  Diagram SVGs, each with a -narrow version for phones
    assets/files/         CV PDF

## Editing

Colours, spacing and type scale live in the `:root` block at the top of
`assets/css/site.css`, with the dark-mode overrides directly below it. Change a
token there and it applies everywhere.

To add a publication, copy an `<article class="pub">` block in
`publications.html` and edit it.

To add a news item, copy a `<li class="row">` block at the top of the list in
`news.html`. Give it the exact date in both forms, for example
`<time datetime="2026-12-18">18 Dec 2026</time>`. The home page shows the
latest six as cards: copy an `<article class="news__item">` block in
`index.html` to the front of the `.news` grid, and remove the last one so
six remain.

Each research direction on `research.html` lists at most three key papers
(`<li>` items under `.refs`).

## Local preview

    python3 -m http.server 8000

Then open <http://localhost:8000>.

## Regenerating the CV PDF

The PDF at `assets/files/CV_Joshua_Sims.pdf` is rendered from
`build/cv-print.html`, so it stays consistent with `cv.html`. Edit the print
source, then:

    ./build/make-cv-pdf.sh

It drives headless Chrome and writes straight over the PDF in `assets/files`.
Update `cv.html` to match when you change one of them.

## Going live

GitHub Pages serves the `main` branch. Merge or push to `main` and the site
updates within a minute or two.

## The portrait

`assets/img/joshua-sims.jpg` is the home-page portrait. To replace it, drop a
new photo in at that exact path and filename. It is displayed at a 4:5 crop
anchored near the top of the frame, so a portrait around 1000 x 1250 or larger
works well.

## Illustrations

The research figures are image files, in two kinds:

- **Renders** (`assets/img/renders/`): ray-traced 3D scenes of real structures
  (the Ru10 cluster on titania, the STM junction on Au(111), and OH taking a
  hydrogen atom from HFC-134a in air). They are built by
  `prototypes/figures/scenes/build.py`, rendered with POV-Ray by `render.py`
  and finished by `post.py` in the same folder. Each ships as `.webp` with a
  `.png` fallback. The gas-phase scene has a separate `-dark` version, lit for
  a dark page, that `<picture>` swaps in for dark mode.
- **Diagrams** (`assets/img/diagrams/`): flat SVGs for the catalytic cycle,
  reaction network, agent loop, photochemistry, CISS and spin-crossing
  figures, and the chem-skills figure on `software.html`. Each carries its own dark-mode colours in an embedded
  `prefers-color-scheme` style block, so one file serves both themes. Each also
  has a `-narrow.svg` version that `<picture>` uses below 560px. They are
  generated from `prototypes/figures/diagrams/src/`.

The tonkit figure on `software.html` is still inline SVG and takes its colours
from the theme tokens.

The figures on the plain-language pages in `explained/` are drawn by
`build/explainer_figures.py`, which writes each SVG straight into its page
(keeping the figcaption) and is styled by the explainer-figure block at the end
of `site.css`, including the `--el-*` element colours. Each figure is written twice, a
wide drawing and a narrower, taller one that CSS shows on phones (below 560px). The site still needs no
build step; run the script only after changing a drawing:

    python3 build/explainer_figures.py

## A note on the stylesheet link

Pages link the CSS as `site.css?v=<number>`. That query string is only a
cache-buster: bump it after a visible CSS change if a browser stubbornly serves
the old file. Nothing depends on the value.

## KU Leuven house style

The palette follows KU Leuven's own web stylesheet: `#004070` as the primary
blue, set as `--accent` in `assets/css/site.css`, with a pale tint of it as
`--accent-soft`. The dark theme swaps in `#5ec3ef`, close to the lighter blue
of the Associatie KU Leuven house style, so contrast holds on a dark ground.

The slim dark-blue strip above the navigation mirrors the global header band on
KU Leuven's own sites. It carries the affiliation and links to the department
and the group.

**No KU Leuven logo ships with this site.** Logo use is governed by the
university's house-style rules and is normally reserved for official university
communications. If you are entitled to use it, download the official asset from
the KU Leuven brand portal, drop it in `assets/img/`, and it can go in the band.
Do not substitute a redrawn version.
