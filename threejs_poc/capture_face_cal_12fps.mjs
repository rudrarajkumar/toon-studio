#!/usr/bin/env node
/**
 * Free GitHub Actions 12-panel Face Calibration QA capture for face_engine_12fps.js.
 * Loads index.html?mode=facecal12, captures 12 close-up panels (720x405 each)
 * stitched into a 2880x1215 4x3 grid at outDir/qa_face_calibration_12fps.png.
 */
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const FACE_CAL_PANELS = [
  // Row 1
  { preset: 'neutral', overrides: {}, label: 'neutral' },
  { preset: 'smug', overrides: {}, label: 'smug' },
  { preset: 'wide_panic', overrides: {}, label: 'wide_panic' },
  { preset: 'shock', overrides: {}, label: 'shock' },
  // Row 2
  { preset: 'cringe', overrides: {}, label: 'cringe' },
  { preset: 'sparkle_joy', overrides: {}, label: 'sparkle_joy' },
  { preset: 'laugh', overrides: {}, label: 'laugh' },
  { preset: 'skeptical', overrides: {}, label: 'skeptical' },
  // Row 3
  { preset: 'sad_quiet', overrides: {}, label: 'sad_quiet' },
  { preset: 'relieved', overrides: {}, label: 'relieved' },
  { preset: 'wide_panic', overrides: { eyes: 'big_glossy', viseme: 'vis_A', blush: true, sweat: true }, label: 'vis_A (on wide_panic)' },
  { preset: 'shock', overrides: { viseme: 'vis_O' }, label: 'vis_O (on shock)' },
];

function parseArgs(argv) {
  const args = {
    assetsDir: '/tmp/kenney_assets',
    outDir: '/tmp/facecal12_out',
    gender: 'male',
  };
  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--assets-dir' && argv[i + 1] !== undefined) args.assetsDir = argv[++i];
    else if (k === '--out' && argv[i + 1] !== undefined) args.outDir = argv[++i];
    else if (k === '--gender' && argv[i + 1] !== undefined) args.gender = argv[++i];
    else if (k.startsWith('--gender=')) args.gender = k.slice('--gender='.length);
  }
  args.gender = args.gender === 'female' ? 'female' : 'male';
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
  const url = `http://127.0.0.1:${port}/index.html?mode=facecal12&gender=${args.gender}`;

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

    console.log('[FACECAL12] Opening', url);
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.waitForFunction(() => Boolean(window.__FACECAL12_READY__ && window.renderFaceCal12));

    const results = [];
    for (let i = 0; i < FACE_CAL_PANELS.length; i++) {
      const p = FACE_CAL_PANELS[i];
      const t0 = Date.now();
      const item = await page.evaluate(
        async ({ preset, overrides }) => window.renderFaceCal12(preset, overrides),
        { preset: p.preset, overrides: p.overrides }
      );
      const dt = Date.now() - t0;
      const slug = p.label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
      const outTile = path.join(args.outDir, `${String(i + 1).padStart(2, '0')}_${slug}.png`);
      fs.writeFileSync(outTile, Buffer.from(item.base64, 'base64'));
      console.log(`[FACECAL12] #${i + 1} ${p.label} in ${dt}ms`);
      results.push({ index: i + 1, label: p.label, preset: p.preset, overrides: p.overrides, dtMs: dt, base64: item.base64 });
    }

    // Stitch 4x3 grid (2880x1215, each tile 720x405) with crisp labels
    const gridData = await page.evaluate(async (items) => {
      const TW = 720, TH = 405, COLS = 4, ROWS = 3;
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

        ctx.fillStyle = 'rgba(10, 12, 20, 0.82)';
        ctx.fillRect(x, y, TW, 32);
        ctx.fillStyle = '#FFFFFF';
        ctx.font = 'bold 17px monospace';
        ctx.fillText(`${String(idx + 1).padStart(2, '0')} | ${it.label}`, x + 12, y + 22);

        ctx.strokeStyle = 'rgba(255,255,255,0.24)';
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
    }, results);

    const gridFilename = args.gender === 'female' ? 'qa_female_expressions_12fps_v1.png' : 'qa_face_calibration_12fps_v5.png';
    const gridPath = path.join(args.outDir, gridFilename);
    fs.writeFileSync(gridPath, Buffer.from(gridData.base64, 'base64'));

    // Capture 5-panel independent eye-gaze test strip (head, brows, and mouth locked in neutral)
    const EYE_GAZE_PANELS = [
      { lookX:  0, lookY:  0, label: 'look: center (0, 0)' },
      { lookX: -1, lookY:  0, label: 'look: left (-1, 0)' },
      { lookX:  1, lookY:  0, label: 'look: right (+1, 0)' },
      { lookX:  0, lookY: -1, label: 'look: up (0, -1)' },
      { lookX:  0, lookY:  1, label: 'look: down (0, +1)' },
    ];
    const gazeResults = [];
    for (let i = 0; i < EYE_GAZE_PANELS.length; i++) {
      const g = EYE_GAZE_PANELS[i];
      const t0 = Date.now();
      const item = await page.evaluate(
        async ({ lookX, lookY }) => window.renderFaceCal12('neutral', { lookX, lookY }),
        { lookX: g.lookX, lookY: g.lookY }
      );
      const dt = Date.now() - t0;
      console.log(`[EYE_GAZE] #${i + 1} ${g.label} in ${dt}ms`);
      gazeResults.push({ index: i + 1, label: g.label, lookX: g.lookX, lookY: g.lookY, dtMs: dt, base64: item.base64 });
    }

    const gazeGridData = await page.evaluate(async (items) => {
      const TW = 480, TH = 405, COLS = 5;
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
        // Aspect-preserving center crop from 1280x720 -> 480x405
        const cropW = Math.round(im.height * (TW / TH));
        const cropX = Math.round((im.width - cropW) * 0.5);
        ctx.drawImage(im, cropX, 0, cropW, im.height, x, 0, TW, TH);

        ctx.fillStyle = 'rgba(10, 12, 20, 0.82)';
        ctx.fillRect(x, 0, TW, 32);
        ctx.fillStyle = '#FFFFFF';
        ctx.font = 'bold 16px monospace';
        ctx.fillText(`${idx + 1} | ${it.label}`, x + 10, 22);

        ctx.strokeStyle = 'rgba(255,255,255,0.24)';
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
    }, gazeResults);

    const gazeFilename = args.gender === 'female' ? 'qa_female_eye_gaze_12fps_v1.png' : 'qa_eye_gaze_test_12fps_v2.png';
    const gazePath = path.join(args.outDir, gazeFilename);
    fs.writeFileSync(gazePath, Buffer.from(gazeGridData.base64, 'base64'));

    const metrics = {
      panelCount: results.length,
      resolution: `${gridData.width}x${gridData.height}`,
      meanRgb: gridData.meanRgb,
      magentaPx: gridData.magentaPx,
      eyeGaze: {
        panelCount: gazeResults.length,
        resolution: `${gazeGridData.width}x${gazeGridData.height}`,
        meanRgb: gazeGridData.meanRgb,
        magentaPx: gazeGridData.magentaPx,
        panels: gazeResults.map(({ base64, ...rest }) => rest),
      },
      consoleErrors: errors,
      panels: results.map(({ base64, ...rest }) => rest),
    };
    fs.writeFileSync(path.join(args.outDir, 'facecal12_metrics.json'), JSON.stringify(metrics, null, 2));
    console.log('[FACECAL12] Saved', gridPath, 'and', gazePath, JSON.stringify({ ...metrics, panels: undefined, eyeGaze: { ...metrics.eyeGaze, panels: undefined } }, null, 2));

    if (errors.length > 0) {
      console.error('[FACECAL12] Console errors:', errors);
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
