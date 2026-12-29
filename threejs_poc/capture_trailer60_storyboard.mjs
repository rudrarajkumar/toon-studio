#!/usr/bin/env node
/**
 * Free GitHub Actions 16-panel storyboard QA capture for trailer60.
 * Loads index.html?mode=trailer60, captures all 16 STORYBOARD_FRAMES at 720x405,
 * stamps each panel with shotId + f:<frame> + timestamp, and stitches a 2880x1620 4x4 grid.
 */
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { STORYBOARD_FRAMES, FPS } from './trailer60_timeline.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__dirname);
const REPO_ROOT = path.resolve(__dirname);

function parseArgs(argv) {
  const args = {
    assetsDir: '/tmp/kenney_assets',
    outDir: '/tmp/trailer60_storyboard_out',
  };
  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--assets-dir' && argv[i + 1] !== undefined) args.assetsDir = argv[++i];
    else if (k === '--out' && argv[i + 1] !== undefined) args.outDir = argv[++i];
  }
  return args;
}

function classifyGlb(fullPath) {
  const stem = path.basename(fullPath, path.extname(fullPath)).toLowerCase().replace(/[-\s]+/g, '_');
  const full = fullPath.toLowerCase().replace(/[-\s]+/g, '_');
  if (/(debris|cone|box|bollard|nut|bolt|plate|water_tower)/.test(stem)) return [];
  const cats = [];
  if (/(sedan|taxi|hatchback|suv|van|truck|police|ambulance|delivery|garbage|fire|race|tractor)/.test(stem)) {
    cats.push('cars');
  }
  if (stem.includes('skyscraper') || stem.includes('highrise')) cats.push('skyscrapers');
  else if (full.includes('suburban') && (stem.includes('building') || stem.includes('house'))) cats.push('suburban');
  else if (full.includes('industrial') && stem.includes('building')) cats.push('industrial');
  else if (stem.includes('building') || stem.includes('apartment')) cats.push('apartments');
  return cats;
}

function scanAssets(assetsDir) {
  const buckets = { apartments: [], skyscrapers: [], industrial: [], suburban: [], cars: [], furniture: [] };
  if (!assetsDir || !fs.existsSync(assetsDir)) return buckets;
  const walk = (dir) => {
    for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
      if (ent.name === '__MACOSX' || ent.name.startsWith('._')) continue;
      const fp = path.join(dir, ent.name);
      const lowFp = fp.toLowerCase();
      if (ent.isDirectory()) {
        if (lowFp.endsWith('/previews') || lowFp.endsWith('/preview')) continue;
        walk(fp);
      } else if (ent.isFile()) {
        const lowerName = ent.name.toLowerCase();
        const isGlb = lowerName.endsWith('.glb');
        const isGltf = lowerName.endsWith('.gltf');
        if (!isGlb && !isGltf) continue;
        const rel = path.relative(assetsDir, fp).split(path.sep).join('/');
        const url = `/kenney/${rel.split('/').map(encodeURIComponent).join('/')}`;
        const isFurniturePack = rel.startsWith('kenney_furniture_kit/') || rel.startsWith('kaykit_furniture_bits/');
        if (isFurniturePack) buckets.furniture.push(url);
        else if (isGlb) {
          for (const cat of classifyGlb(fp)) if (buckets[cat]) buckets[cat].push(url);
        }
      }
    }
  };
  walk(assetsDir);
  for (const k of Object.keys(buckets)) buckets[k].sort();
  return buckets;
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.bin': 'application/octet-stream',
  '.glb': 'model/gltf-binary',
  '.gltf': 'model/gltf+json',
};

function startStaticServer(pocDir, repoRoot, assetsDir, manifest) {
  const manifestJson = JSON.stringify(manifest);
  const logoFile = [
    path.join(repoRoot, 'trailer30', 'assets', 'kei_logo.png'),
    path.join(repoRoot, 'kei_logo.png'),
  ].find((p) => fs.existsSync(p)) || '';
  const capFile = path.join(repoRoot, 'baseball_cap.glb');

  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      const reqUrl = new URL(req.url || '/', 'http://127.0.0.1');
      const pathname = decodeURIComponent(reqUrl.pathname);

      if (pathname === '/assets_manifest.json') {
        res.writeHead(200, { 'Content-Type': MIME['.json'] });
        res.end(manifestJson);
        return;
      }
      if (pathname === '/favicon.ico') {
        res.writeHead(204);
        res.end();
        return;
      }

      let filePath = '';
      if (pathname === '/assets/kei_logo.png' && logoFile) {
        filePath = logoFile;
      } else if (pathname === '/assets/baseball_cap.glb' && fs.existsSync(capFile)) {
        filePath = capFile;
      } else if (pathname.startsWith('/kenney/')) {
        filePath = path.join(assetsDir, pathname.slice('/kenney/'.length));
      } else if (pathname.startsWith('/node_modules/')) {
        filePath = path.join(pocDir, pathname);
      } else {
        filePath = path.join(pocDir, pathname === '/' ? 'index.html' : pathname);
      }

      if (!filePath || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
        res.writeHead(404);
        res.end('not found');
        return;
      }
      const ext = path.extname(filePath).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      fs.createReadStream(filePath).pipe(res);
    });
    server.listen(0, '127.0.0.1', () => resolve({ server, port: server.address().port }));
  });
}

async function main() {
  const args = parseArgs(process.argv);
  const pocDir = path.dirname(fileURLToPath(import.meta.url));
  const repoRoot = path.resolve(pocDir, '..');
  fs.mkdirSync(args.outDir, { recursive: true });

  const manifest = scanAssets(args.assetsDir);
  const { server, port } = await startStaticServer(pocDir, repoRoot, args.assetsDir, manifest);
  const url = `http://127.0.0.1:${port}/index.html?mode=trailer60`;

  const browser = await chromium.launch({
    headless: true,
    args: [
      '--use-gl=angle',
      '--use-angle=swiftshader',
      '--enable-unsafe-swiftshader',
      '--ignore-gpu-blocklist',
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--disable-dev-shm-usage',
    ],
  });

  const errors = [];
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    page.on('pageerror', (e) => errors.push(e.message));

    console.log('[STORYBOARD] Opening', url);
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.waitForFunction(() => Boolean(window.__TRAILER60_READY__ && window.renderTrailer60Frame));

    const results = [];
    for (const f of STORYBOARD_FRAMES) {
      const t0 = Date.now();
      const item = await page.evaluate(async (fr) => window.renderTrailer60Frame(fr), f);
      const dt = Date.now() - t0;
      const outTile = path.join(args.outDir, `f_${String(f).padStart(4, '0')}_${item.shotId}.png`);
      fs.writeFileSync(outTile, Buffer.from(item.base64, 'base64'));
      console.log(`[STORYBOARD] f:${f} (${item.shotId}, ${item.scene}) in ${dt}ms`);
      results.push({ ...item, dtMs: dt });
    }

    // Stitch 4x4 grid (2880x1620, each tile 720x405) with crisp bottom/top labels in browser canvas
    const gridData = await page.evaluate(async ({ items, fps }) => {
      const TW = 720, TH = 405, COLS = 4, ROWS = 4;
      const c = document.createElement('canvas');
      c.width = TW * COLS;
      c.height = TH * ROWS;
      const ctx = c.getContext('2d');
      ctx.fillStyle = '#0D0E14';
      ctx.fillRect(0, 0, c.width, c.height);

      const loadImg = (b64) => new Promise((res, rej) => {
        const im = new Image();
        im.onload = () => res(im);
        im.onerror = rej;
        im.src = `data:image/png;base64,${b64}`;
      });

      const imgs = await Promise.all(items.map((it) => loadImg(it.base64)));
      imgs.forEach((im, idx) => {
        const it = items[idx];
        const col = idx % COLS;
        const row = Math.floor(idx / COLS);
        const x = col * TW;
        const y = row * TH;
        ctx.drawImage(im, x, y, TW, TH);

        const sec = (it.frame / fps).toFixed(2);
        const label = `${it.shotId} | f:${it.frame} | ${sec}s`;
        ctx.fillStyle = 'rgba(10, 12, 20, 0.80)';
        ctx.fillRect(x, y, TW, 30);
        ctx.fillStyle = '#FFFFFF';
        ctx.font = 'bold 16px monospace';
        ctx.fillText(label, x + 10, y + 21);

        ctx.strokeStyle = 'rgba(255,255,255,0.22)';
        ctx.lineWidth = 2;
        ctx.strokeRect(x + 1, y + 1, TW - 2, TH - 2);
      });

      const px = ctx.getImageData(0, 0, c.width, c.height).data;
      let sumR = 0, sumG = 0, sumB = 0, magentaPx = 0;
      const total = c.width * c.height;
      for (let i = 0; i < px.length; i += 4) {
        const r = px[i], g = px[i + 1], b = px[i + 2];
        sumR += r; sumG += g; sumB += b;
        if (r > 210 && b > 210 && g < 40) magentaPx++;
      }
      return {
        width: c.width,
        height: c.height,
        meanRgb: [
          Number((sumR / total).toFixed(2)),
          Number((sumG / total).toFixed(2)),
          Number((sumB / total).toFixed(2)),
        ],
        magentaPx,
        base64: c.toDataURL('image/png').slice('data:image/png;base64,'.length),
      };
    }, { items: results, fps: FPS });

    const gridPath = path.join(args.outDir, 'trailer60_storyboard_v1.png');
    fs.writeFileSync(gridPath, Buffer.from(gridData.base64, 'base64'));
    const metrics = {
      frameCount: results.length,
      resolution: `${gridData.width}x${gridData.height}`,
      meanRgb: gridData.meanRgb,
      magentaPx: gridData.magentaPx,
      consoleErrors: errors,
      frames: results.map(({ base64, ...rest }) => rest),
    };
    fs.writeFileSync(path.join(args.outDir, 'storyboard_metrics.json'), JSON.stringify(metrics, null, 2));
    console.log('[STORYBOARD] Saved', gridPath, JSON.stringify({ ...metrics, frames: undefined }, null, 2));

    if (errors.length > 0) {
      console.error('[STORYBOARD] Console errors:', errors);
      process.exitCode = 1;
    }
  } finally {
    await browser.close();
    server.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
