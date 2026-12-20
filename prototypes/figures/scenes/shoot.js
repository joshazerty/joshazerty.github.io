// Screenshots of the scene gallery.
// Serve the repo root first:  (cd /home/user/joshazerty.github.io && python3 -m http.server 8791)
// then:  node shoot.js
const { chromium } = require('playwright');
const path = require('path');
const url = 'http://localhost:8791/prototypes/figures/scenes/index.html';
const out = path.join(__dirname, 'screens');

(async () => {
  const browser = await chromium.launch();
  for (const [name, width] of [['gallery-1360', 1360], ['gallery-390', 390]]) {
    const page = await browser.newPage({ viewport: { width, height: 900 }, deviceScaleFactor: 1 });
    await page.goto(url, { waitUntil: 'networkidle' });
    // force lazy images in
    await page.evaluate(async () => {
      document.querySelectorAll('img[loading="lazy"]').forEach(i => i.loading = 'eager');
      await Promise.all([...document.images].map(i => i.complete ? 0 : new Promise(r => { i.onload = i.onerror = r; })));
    });
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(out, `${name}.png`), fullPage: true });
    // first scene only, for a quick look
    await page.screenshot({ path: path.join(out, `${name}-top.png`), fullPage: false });
    await page.close();
  }
  await browser.close();
})();
