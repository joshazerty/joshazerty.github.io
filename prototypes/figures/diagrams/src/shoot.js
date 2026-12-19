// Screenshots of the gallery.  Usage:
//   node shoot.js [baseUrl] [outDir]
// baseUrl defaults to http://localhost:8792/prototypes/figures/diagrams/
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const base = process.argv[2] || 'http://localhost:8792/prototypes/figures/diagrams/';
  const out = process.argv[3] || path.join(__dirname, '..', 'screens');
  const b = await chromium.launch();
  for (const [name, w, opts] of [['gallery-1360.png', 1360, {}], ['gallery-390.png', 390, { isMobile: true }]]) {
    const p = await b.newPage({ viewport: { width: w, height: 900 }, deviceScaleFactor: 1, ...opts });
    await p.goto(base + 'index.html', { waitUntil: 'networkidle' });
    await p.evaluate(() => document.fonts.ready);
    await p.waitForTimeout(500);
    await p.screenshot({ path: path.join(out, name), fullPage: true });
    await p.close();
  }
  await b.close();
})();
