// Renders each scene of a plan to an H.264 clip: headless Chromium seeks frame by frame, JPEG frames are piped to ffmpeg.
// usage: node frames.mjs <plan.json> [--still]   (--still: one PNG per scene at 60% of its duration, for review)
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

// require() also finds a globally installed Playwright (NODE_PATH), which a bare ESM import does not
const { chromium } = createRequire(import.meta.url)('playwright');
const plan = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const still = process.argv.includes('--still');
const root = plan.root, fps = plan.fps || 30;
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp', '.json': 'application/json' };

const server = http.createServer((req, res) => {
  const p = path.normalize(path.join(root, decodeURIComponent(req.url.split('?')[0])));
  if (!p.startsWith(root) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': MIME[path.extname(p).toLowerCase()] || 'application/octet-stream' });
  fs.createReadStream(p).pipe(res);
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch();

async function renderScene(sc) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  page.on('pageerror', (e) => { console.error(`[${sc.id}] page error: ${e.message}`); process.exitCode = 1; });
  await page.goto(`${base}/scenes/stage.html`);
  await page.evaluate(([spec, ctx]) => window.setScene(spec, ctx), [sc.spec, sc.ctx]);
  if (still) {
    await page.evaluate((t) => window.seek(t), sc.ctx.dur * 0.6);
    await page.screenshot({ path: sc.out.replace(/\.mp4$/, '.png') });
    return page.close();
  }
  const n = Math.round(sc.ctx.dur * fps);
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', String(fps), '-i', '-',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-g', String(fps * 2),
    '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-video_track_timescale', '15360', sc.out + '.part.mp4'],
    { stdio: ['pipe', 'inherit', 'inherit'] });
  const done = new Promise((res, rej) => ff.on('close', (c) => (c === 0 ? res() : rej(new Error(`ffmpeg exit ${c} on ${sc.id}`)))));
  for (let i = 0; i < n; i++) {
    await page.evaluate((t) => window.seek(t), i / fps);
    const buf = await page.screenshot({ type: 'jpeg', quality: 95 });
    if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
  }
  ff.stdin.end(); await done;
  fs.renameSync(sc.out + '.part.mp4', sc.out);
  await page.close();
  console.log(`rendered ${sc.id}  ${n} frames`);
}

const queue = plan.scenes.filter((s) => still || !fs.existsSync(s.out));
const workers = Array.from({ length: Math.min(plan.workers || 3, queue.length) }, async () => { while (queue.length) await renderScene(queue.shift()); });
try { await Promise.all(workers); } finally { await browser.close(); server.close(); }
