#!/usr/bin/env node
/**
 * Free GitHub Actions 4-character clone-and-tweak QA sheet for character_factory.js.
 * Loads index.html?mode=factoryqa, captures 4 panels (960x540 each)
 * stitched into a 1920x1080 2x2 grid at outDir/qa_character_factory_v1.png.
 */
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

function parseArgs(argv) {
  const args = {
    assetsDir: '/tmp/kenney_assets',
    outDir: '/tmp/factoryqa_out',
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
  const url = `http://127.0.0.1:${port}/index.html?mode=factoryqa`;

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

    console.log('[FACTORYQA] Opening', url);
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.waitForFunction(() => Boolean(window.__FACTORYQA_READY__ && window.renderFactoryPanel));

    const results = [];
    for (let i = 0; i < 5; i++) {
      const t0 = Date.now();
      const item = await page.evaluate(async (idx) => window.renderFactoryPanel(idx), i);
      const dt = Date.now() - t0;
      const outTile = path.join(args.outDir, `0${i + 1}_${item.id}.png`);
      fs.writeFileSync(outTile, Buffer.from(item.base64, 'base64'));
      console.log(`[FACTORYQA] #${i + 1} ${item.id} in ${dt}ms`);
      results.push({ index: i + 1, id: item.id, label: item.label, dtMs: dt, base64: item.base64 });
    }

    // Stitch 5x1 full-body strip (2500x640, each tile 500x640 with aspect-preserving center crop)
    const gridData = await page.evaluate(async (items) => {
      const TW = 500, TH = 640, COLS = 5;
      const c = document.createElement('canvas');
      c.width = TW * COLS;
      c.height = TH;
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
        const x = idx * TW;
        const cropW = Math.round(im.height * (TW / TH));
        const cropX = Math.round((im.width - cropW) * 0.5);
        ctx.drawImage(im, cropX, 0, cropW, im.height, x, 0, TW, TH);

        ctx.fillStyle = 'rgba(10, 12, 20, 0.84)';
        ctx.fillRect(x, 0, TW, 36);
        ctx.fillStyle = '#FFFFFF';
        ctx.font = 'bold 16px monospace';
        ctx.fillText(it.label, x + 10, 24);

        ctx.strokeStyle = 'rgba(255,255,255,0.28)';
        ctx.lineWidth = 2;
        ctx.strokeRect(x + 1, 1, TW - 2, TH - 2);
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
    }, results);

    const gridPath = path.join(args.outDir, 'qa_part2_outfits_v1.png');
    fs.writeFileSync(gridPath, Buffer.from(gridData.base64, 'base64'));
    const metrics = {
      panelCount: results.length,
      resolution: `${gridData.width}x${gridData.height}`,
      meanRgb: gridData.meanRgb,
      magentaPx: gridData.magentaPx,
      consoleErrors: errors,
      panels: results.map(({ base64, ...rest }) => rest),
    };
    fs.writeFileSync(path.join(args.outDir, 'factoryqa_metrics.json'), JSON.stringify(metrics, null, 2));
    console.log('[FACTORYQA] Saved', gridPath, JSON.stringify({ ...metrics, panels: undefined }, null, 2));

    if (errors.length > 0) {
      console.error('[FACTORYQA] Console errors:', errors);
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
