#!/usr/bin/env node
/**
 * Unified 12 FPS Super-Batch Runner:
 *  --mode qa           : Smart 24-frame (6x4) QA contact sheet across ANY multi-batch Act in ~45s (₹0.00)
 *  --mode render_chunk : Renders EVERY literal 12 FPS frame [start..end] and encodes chunk_XX.mp4 via FFmpeg
 *  --mode export_cues  : Exports VO_CUES & SFX_CUES JSON directly from timeline_master.js for Kokoro-82M
 */
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import {
  FPS,
  TOTAL_FRAMES,
  VO_CUES,
  SFX_CUES,
} from './lie60/timeline_master.js';

const WHITE_1X1_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=',
  'base64'
);

function parseArgs(argv) {
  const args = {
    mode: 'qa',
    assetsDir: '/tmp/kenney_assets',
    outDir: '/tmp/lie60_superbatch_out',
    start: 0,
    end: 47,
    name: 'superbatch_test_f0001_f0048',
    maxPanels: 24,
  };
  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--mode' && argv[i + 1] !== undefined) args.mode = argv[++i];
    else if (k === '--assets-dir' && argv[i + 1] !== undefined) args.assetsDir = argv[++i];
    else if (k === '--out' && argv[i + 1] !== undefined) args.outDir = argv[++i];
    else if (k === '--start' && argv[i + 1] !== undefined) args.start = Number(argv[++i]);
    else if (k === '--end' && argv[i + 1] !== undefined) args.end = Number(argv[++i]);
    else if (k === '--name' && argv[i + 1] !== undefined) args.name = argv[++i];
    else if (k === '--max-panels' && argv[i + 1] !== undefined) args.maxPanels = Number(argv[++i]);
  }
  return args;
}

function pickSmartQaFrames(start, end, maxPanels = 24) {
  const count = end - start + 1;
  if (count <= maxPanels) {
    return Array.from({ length: count }, (_, i) => start + i);
  }
  const picked = new Set([start, end]);

  // 1. Prioritize every SFX impact frame in range
  for (const s of SFX_CUES) {
    if (s.frame >= start && s.frame <= end) picked.add(s.frame);
  }

  // 2. Include the midpoint of every VO dialogue cue in range (prevents clustering on one line)
  for (const v of VO_CUES) {
    const mid = Math.round((v.startFrame + v.endFrame) * 0.5);
    if (mid >= start && mid <= end) picked.add(mid);
  }

  // 3. Fill remaining slots evenly across the entire Super-Batch
  for (let i = 0; i < maxPanels && picked.size < maxPanels; i++) {
    const idx = Math.round(start + (i / Math.max(1, maxPanels - 1)) * (end - start));
    picked.add(idx);
  }
  let cursor = start;
  while (picked.size < maxPanels && cursor <= end) {
    picked.add(cursor++);
  }
  return Array.from(picked).sort((a, b) => a - b).slice(0, maxPanels);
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
  const buckets = { apartments: [], skyscrapers: [], industrial: [], suburban: [], cars: [], furniture: [], food: [], nature: [] };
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
        if (rel.startsWith('kenney_food_kit/')) buckets.food.push(url);
        else if (rel.startsWith('kenney_nature_kit/')) buckets.nature.push(url);
        else if (rel.startsWith('kenney_furniture_kit/') || rel.startsWith('kaykit_furniture_bits/')) buckets.furniture.push(url);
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

// Build a case-insensitive texture index per pack to resolve relative GLB texture paths (e.g. Textures/colormap.png)
function buildPackTextureIndex(assetsDir) {
  const index = new Map();
  if (!assetsDir || !fs.existsSync(assetsDir)) return index;
  for (const packEnt of fs.readdirSync(assetsDir, { withFileTypes: true })) {
    if (!packEnt.isDirectory()) continue;
    const packDir = path.join(assetsDir, packEnt.name);
    const byName = new Map();
    let anyColormap = null;
    const walk = (d) => {
      for (const ent of fs.readdirSync(d, { withFileTypes: true })) {
        if (ent.name === '__MACOSX' || ent.name.startsWith('._')) continue;
        const fp = path.join(d, ent.name);
        if (ent.isDirectory()) walk(fp);
        else if (/\.(png|jpe?g|webp)$/i.test(ent.name)) {
          const low = ent.name.toLowerCase();
          if (!byName.has(low)) byName.set(low, fp);
          if (!anyColormap && low.includes('colormap')) anyColormap = fp;
        }
      }
    };
    walk(packDir);
    index.set(packEnt.name, { byName, anyColormap });
  }
  return index;
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.bin': 'application/octet-stream',
  '.glb': 'model/gltf-binary',
  '.gltf': 'model/gltf+json',
};

function startStaticServer(pocDir, repoRoot, assetsDir, manifest) {
  const manifestJson = JSON.stringify(manifest);
  const packTexIndex = buildPackTextureIndex(assetsDir);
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
      if (pathname === '/assets/kei_logo.png' && logoFile) filePath = logoFile;
      else if (pathname === '/assets/baseball_cap.glb' && fs.existsSync(capFile)) filePath = capFile;
      else if (pathname.startsWith('/kenney/')) filePath = path.join(assetsDir, pathname.slice('/kenney/'.length));
      else if (pathname.startsWith('/node_modules/')) filePath = path.join(pocDir, pathname);
      else filePath = path.join(pocDir, pathname === '/' ? 'index.html' : pathname);

      // Smart case-insensitive & sibling-folder texture resolver for Kenney GLBs
      if ((!filePath || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) &&
          pathname.startsWith('/kenney/') && /\.(png|jpe?g|webp)$/i.test(pathname)) {
        const rel = pathname.slice('/kenney/'.length);
        const packName = rel.split('/')[0];
        const baseLow = path.basename(rel).toLowerCase();
        const packRec = packTexIndex.get(packName);
        const resolved = packRec?.byName.get(baseLow) || (baseLow.includes('colormap') ? packRec?.anyColormap : null);
        if (resolved && fs.existsSync(resolved)) {
          console.log(`[ASSET-RESOLVE] ${pathname} -> ${path.relative(assetsDir, resolved)}`);
          const ext = path.extname(resolved).toLowerCase();
          res.writeHead(200, { 'Content-Type': MIME[ext] || 'image/png' });
          fs.createReadStream(resolved).pipe(res);
          return;
        }
        console.log(`[ASSET-RESOLVE] Clean 1x1 white PNG fallback for missing ${pathname}`);
        res.writeHead(200, { 'Content-Type': 'image/png' });
        res.end(WHITE_1X1_PNG);
        return;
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
  fs.mkdirSync(args.outDir, { recursive: true });

  if (args.mode === 'export_cues') {
    const cueOut = path.join(args.outDir, 'audio_cues.json');
    const payload = {
      fps: FPS,
      totalFrames: args.end > 0 ? args.end + 1 : TOTAL_FRAMES,
      voCues: VO_CUES,
      sfxCues: SFX_CUES,
    };
    fs.writeFileSync(cueOut, JSON.stringify(payload, null, 2));
    console.log('[SUPERBATCH] Exported audio cues:', cueOut, `(${VO_CUES.length} VO, ${SFX_CUES.length} SFX)`);
    return;
  }

  const pocDir = path.dirname(fileURLToPath(import.meta.url));
  const repoRoot = path.resolve(pocDir, '..');
  const manifest = scanAssets(args.assetsDir);
  const { server, port } = await startStaticServer(pocDir, repoRoot, args.assetsDir, manifest);
  const url = `http://127.0.0.1:${port}/index.html?mode=lie60`;

  const { chromium } = await import('playwright');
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

    console.log(`[SUPERBATCH:${args.mode}] Opening`, url);
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.waitForFunction(() => Boolean(window.__LIE60_READY__ && window.renderLie60Frame));

    if (args.mode === 'render_chunk') {
      const framesDir = path.join(args.outDir, 'frames');
      fs.mkdirSync(framesDir, { recursive: true });
      let seq = 1;
      for (let f = args.start; f <= args.end; f++) {
        const t0 = Date.now();
        const item = await page.evaluate(async (idx) => window.renderLie60Frame(idx), f);
        const dt = Date.now() - t0;
        const fp = path.join(framesDir, `frame_${String(seq).padStart(5, '0')}.png`);
        fs.writeFileSync(fp, Buffer.from(item.base64, 'base64'));
        if (seq === 1 || seq % 12 === 0 || f === args.end) {
          console.log(`[CHUNK] f${String(item.frame).padStart(4, '0')} (${seq}/${args.end - args.start + 1}) ${dt}ms`);
        }
        seq++;
      }
      const chunkMp4 = path.join(args.outDir, `${args.name}.mp4`);
      execFileSync('ffmpeg', [
        '-y',
        '-framerate', String(FPS),
        '-i', path.join(framesDir, 'frame_%05d.png'),
        '-c:v', 'libx264',
        '-pix_fmt', 'yuv420p',
        '-crf', '18',
        '-preset', 'veryfast',
        chunkMp4,
      ], { stdio: 'inherit' });
      fs.rmSync(framesDir, { recursive: true, force: true });
      console.log('[CHUNK] Encoded:', chunkMp4);
      if (errors.length > 0) {
        console.error('[CHUNK] Console errors:', errors);
        process.exitCode = 1;
      }
      return;
    }

    // Default: Smart 24-panel Super-Batch QA sheet
    const frameIndices = pickSmartQaFrames(args.start, args.end, args.maxPanels);
    const results = [];
    for (const f of frameIndices) {
      const t0 = Date.now();
      const item = await page.evaluate(async (idx) => window.renderLie60Frame(idx), f);
      const dt = Date.now() - t0;
      console.log(`[SUPERBATCH:QA] f${String(item.frame).padStart(4, '0')} (${item.time.toFixed(2)}s) ${item.beat} in ${dt}ms`);
      results.push({ ...item, dtMs: dt });
    }

    const gridData = await page.evaluate(async (items) => {
      const COLS = 6;
      const ROWS = Math.ceil(items.length / COLS);
      const TW = 480;
      const TH = 270;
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

        ctx.fillStyle = 'rgba(10, 12, 20, 0.84)';
        ctx.fillRect(x, y, TW, 24);
        ctx.fillStyle = '#FFFFFF';
        ctx.font = 'bold 13px monospace';
        const tag = `f${String(it.frame).padStart(4, '0')} | ${it.time.toFixed(2)}s | ${it.beat}`;
        ctx.fillText(tag, x + 8, y + 16);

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
    }, results);

    const outPng = path.join(args.outDir, `qa_lie60_${args.name}.png`);
    fs.writeFileSync(outPng, Buffer.from(gridData.base64, 'base64'));
    const metrics = {
      mode: 'superbatch_qa',
      batchName: args.name,
      rangeFrames: [args.start + 1, args.end + 1],
      sampledPanels: results.length,
      resolution: `${gridData.width}x${gridData.height}`,
      meanRgb: gridData.meanRgb,
      magentaPx: gridData.magentaPx,
      consoleErrors: errors,
      manifestCounts: Object.fromEntries(Object.entries(manifest).map(([k, v]) => [k, v.length])),
    };
    fs.writeFileSync(path.join(args.outDir, 'superbatch_metrics.json'), JSON.stringify(metrics, null, 2));
    console.log('[SUPERBATCH:QA] Saved', outPng, JSON.stringify(metrics, null, 2));

    if (errors.length > 0) {
      console.error('[SUPERBATCH:QA] Console errors:', errors);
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
