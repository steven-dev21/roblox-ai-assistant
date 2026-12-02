// High-quality render: 1440x2560, rendered at 120 fps and blended to 60 fps (motion blur),
// with hit-stop on heavy close-up hits. Frames are piped straight into ffmpeg.
// usage: node engine/render_hq.js <scene.html> <out.mp4>
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const path = require('path');

const K = 4 / 3;            // 1080 -> 1440
const FPS = 120;            // internal render rate (blended down to 60)
const STOP = 0.055, CATCH = 0.11, STOP_GAP = 0.3;

(async () => {
  const [scene, out] = process.argv.slice(2);
  const browser = await chromium.launch();
  const mkPage = async () => {
    const p = await browser.newPage({ viewport: { width: 1440, height: 2560 } });
    p.on('pageerror', e => { console.error('scene error:', e.message); process.exit(1); });
    await p.goto('file://' + path.resolve(scene));
    await p.evaluate(() => window.ready);
    await p.evaluate(({ K, STOP, CATCH, STOP_GAP }) => {
      const cv = document.getElementById('c'), ctx = cv.getContext('2d');
      cv.width = Math.round(1080 * K); cv.height = Math.round(1920 * K);
      // scale every transform and blur radius so the scene keeps its 1080x1920 coordinates
      const st = CanvasRenderingContext2D.prototype.setTransform;
      ctx.setTransform = function (a, b, c, d, e, f) { return st.call(this, a * K, b * K, c * K, d * K, e * K, f * K); };
      const sb = Object.getOwnPropertyDescriptor(CanvasRenderingContext2D.prototype, 'shadowBlur');
      Object.defineProperty(ctx, 'shadowBlur', { get() { return sb.get.call(this) / K; }, set(v) { sb.set.call(this, v * K); } });
      ctx.imageSmoothingQuality = 'high';
      // hit-stop: freeze briefly on heavy hits that are in close-up, then catch up (keeps audio sync)
      let stops = [];
      try {
        const ev = window.EXPORT();
        const focusAt = t => { let k = 'g'; for (const [ct, kk] of ev.cams || []) if (ct <= t) k = kk; return k; };
        const cand = (ev.acts || []).filter(a => (a.big || a.king || (a.kind === 'punch' || a.kind === 'kick' || a.kind === 'blast') && a.s >= 1.0) && focusAt(a.t) === a.cell).map(a => a.t).sort((x, y) => x - y);
        for (const t of cand) if (!stops.length || t - stops[stops.length - 1] >= STOP_GAP) stops.push(t);
      } catch (e) { stops = []; }
      window.__stops = stops;
      window.__warp = T => {
        let off = 0;
        for (const s of stops) { const d = T - s; if (d <= 0) break; if (d < STOP) off = Math.max(off, d); else if (d < STOP + CATCH) off = Math.max(off, STOP * (1 - (d - STOP) / CATCH)); }
        return T - off;
      };
      window.frameHQ = (T, q) => { render(window.__warp(T)); return cv.toDataURL('image/jpeg', q); };
    }, { K, STOP, CATCH, STOP_GAP });
    return p;
  };
  const pages = [];
  for (let i = 0; i < 4; i++) pages.push(await mkPage());
  const dur = await pages[0].evaluate(() => window.DURATION);
  const stops = await pages[0].evaluate(() => window.__stops.length);
  const n = Math.round(dur * FPS);
  const ff = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', String(FPS), '-i', '-',
    '-vf', (process.env.POSTFX ? process.env.POSTFX + ',' : '') + 'tmix=frames=2:weights=1 1,fps=60', '-c:v', 'libx264', '-preset', process.env.POSTFX ? 'medium' : 'slow', '-crf', process.env.POSTFX ? '17' : '14', '-pix_fmt', 'yuv420p',
    '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', out], { stdio: ['pipe', 'inherit', 'inherit'] });
  const done = new Promise(r => ff.on('close', r));
  // render in parallel, write in order
  const ready = new Map(); let next = 0, write = 0;
  const flush = async () => {
    while (ready.has(write)) {
      const buf = ready.get(write); ready.delete(write); write++;
      if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    }
  };
  let flushing = Promise.resolve();
  await Promise.all(pages.map(async p => {
    for (let i = next++; i < n; i = next++) {
      while (i - write > 48) await new Promise(r => setTimeout(r, 5));
      const d = await p.evaluate(t => window.frameHQ(t, 0.97), i / FPS);
      ready.set(i, Buffer.from(d.split(',')[1], 'base64'));
      flushing = flushing.then(flush);
    }
  }));
  await flushing; await flush();
  ff.stdin.end(); await done;
  console.log(`frames ${n} @${FPS} -> 60fps, ${stops} hit-stops`);
  await browser.close();
})();
