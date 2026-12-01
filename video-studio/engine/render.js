// Render a scene to JPEG frames with headless Chromium.
// usage: node engine/render.js <scene.html> <outDir> [fps]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

(async () => {
  const [scene, out, fpsArg] = process.argv.slice(2);
  const fps = Number(fpsArg || 30);
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const mkPage = async () => {
    const p = await browser.newPage({ viewport: { width: 1080, height: 1920 } });
    p.on('pageerror', e => { console.error('scene error:', e.message); process.exit(1); });
    await p.goto('file://' + path.resolve(scene));
    await p.evaluate(() => window.ready);
    return p;
  };
  const pages = [];
  for (let i = 0; i < 4; i++) pages.push(await mkPage());
  const n = Math.round((await pages[0].evaluate(() => window.DURATION)) * fps);
  let next = 0;
  await Promise.all(pages.map(async p => {
    for (let i = next++; i < n; i = next++) {
      const d = await p.evaluate(t => window.frame(t, 0.95), i / fps);
      fs.writeFileSync(path.join(out, `f_${String(i).padStart(4, '0')}.jpg`), Buffer.from(d.split(',')[1], 'base64'));
    }
  }));
  console.log('frames', n);
  await browser.close();
})();
