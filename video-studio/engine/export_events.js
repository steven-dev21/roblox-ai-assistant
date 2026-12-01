// Dump a scene's timeline (hits, eliminations, camera cuts) for the audio mixer.
// usage: node engine/export_events.js <scene.html> <events.json>
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
(async () => {
  const [scene, out] = process.argv.slice(2);
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('file://' + path.resolve(scene));
  fs.writeFileSync(out, JSON.stringify(await p.evaluate(() => window.EXPORT())));
  await b.close();
})();
