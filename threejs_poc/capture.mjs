#!/usr/bin/env node
/**
 * Deterministic Three.js 6-panel contact sheet + optional animation speed benchmark runner.
 * Supports --frames 0 for ultra-fast free GitHub Actions visual look-dev (~45s).
 */
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..');

function parseArgs(argv) {
  const args = {
    assetsDir: '',
    outDir: '/tmp/threejs_out',
    useGpu: false,
    frames: 0,
  };
  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--assets-dir' && argv[i + 1] !== undefined) args.assetsDir = argv[++i];
    else if (k === '--out' && argv[i + 1] !== undefined) args.outDir = argv[++i];
    else if (k === '--gpu') args.useGpu = true;
    else if (k === '--frames' && argv[i + 1] !== undefined) {
      const n = Number(argv[++i]);
      args.frames = Number.isFinite(n) && n >= 0 ? n : 0;
    }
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
  if (stem.includes('skyscraper') || stem.includes('highrise')) {
    cats.push('skyscrapers');
  } else if (full.includes('suburban') && (stem.includes('building') || stem.includes('house'))) {
    cats.push('suburban');
  } else if (full.includes('industrial') && stem.includes('building')) {
    cats.push('industrial');
  } else if (stem.includes('building') || stem.includes('apartment')) {
    cats.push('apartments');
  }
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
        if (isFurniturePack) {
          buckets.furniture.push(url);
        } else if (isGlb) {
          for (const cat of classifyGlb(fp)) {
            if (buckets[cat]) buckets[cat].push(url);
          }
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

function startStaticServer(assetsDir, manifest) {
  const manifestJson = JSON.stringify(manifest);
  const logoCandidates = [
    path.join(REPO_ROOT, 'trailer30', 'assets', 'kei_logo.png'),
    path.join(REPO_ROOT, 'kei_logo.png'),
  ];
  const logoFile = logoCandidates.find((p) => fs.existsSync(p)) || '';
  const capFile = path.join(REPO_ROOT, 'baseball_cap.glb');

  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      const reqUrl = new URL(req.url || '/', 'http://127.0.0.1');
      const pathname = decodeURIComponent(reqUrl.pathname);

      if (pathname === '/assets_manifest.json') {
        res.writeHead(200, { 'Content-Type': MIME['.json'] });
        res.end(manifestJson);
        return;
      }

      let filePath = '';
      if (pathname === '/assets/kei_logo.png' && logoFile) {
        filePath = logoFile;
      } else if (pathname === '/assets/baseball_cap.glb' && fs.existsSync(capFile)) {
        filePath = capFile;
      } else if (pathname.startsWith('/node_modules/')) {
        filePath = path.join(__dirname, pathname.slice(1));
      } else if (pathname.startsWith('/kenney/') && assetsDir) {
        filePath = path.join(assetsDir, pathname.slice('/kenney/'.length));
      } else {
        const clean = pathname === '/' ? 'index.html' : pathname.slice(1);
        filePath = path.join(__dirname, clean);
      }

      if (!filePath || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
        res.writeHead(404);
        res.end(`Not found: ${pathname}`);
        return;
      }
      const ext = path.extname(filePath).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      fs.createReadStream(filePath).pipe(res);
    });

    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      resolve({ server, baseUrl: `http://127.0.0.1:${port}` });
    });
  });
}

async function main() {
  const tAll0 = performance.now();
  const args = parseArgs(process.argv);
  fs.mkdirSync(args.outDir, { recursive: true });

  const manifest = scanAssets(args.assetsDir);
  console.log('[ASSETS] Discovered GLB counts:', Object.fromEntries(Object.entries(manifest).map(([k, v]) => [k, v.length])));

  const { server, baseUrl } = await startStaticServer(args.assetsDir, manifest);

  const launchArgs = args.useGpu
    ? [
        '--no-sandbox',
        '--disable-setuid-sandbox',
        '--ignore-gpu-blocklist',
        '--use-gl=angle',
        '--use-angle=vulkan',
        '--enable-features=Vulkan',
        '--disable-vulkan-surface',
        '--disable-gpu-vsync',
        '--disable-frame-rate-limit',
      ]
    : [
        '--no-sandbox',
        '--disable-setuid-sandbox',
        '--use-gl=angle',
        '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader',
        '--ignore-gpu-blocklist',
      ];

  const browser = await chromium.launch({
    headless: true,
    args: launchArgs,
  });

  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
    page.on('console', (msg) => console.log(`[BROWSER ${msg.type()}]`, msg.text()));
    page.on('pageerror', (err) => console.error('[BROWSER ERROR]', err.message));

    await page.goto(`${baseUrl}/index.html`, { waitUntil: 'networkidle' });
    const initInfo = await page.evaluate(() => window.__APP__.initAll());
    console.log('[THREE] Init complete:', JSON.stringify(initInfo));

    if (args.useGpu && /swiftshader|llvmpipe|software/i.test(initInfo.webglRenderer || '')) {
      console.error(`[GPU GUARD] Expected NVIDIA GPU but got software renderer: ${initInfo.webglRenderer}`);
    }

    const panelMetrics = {};
    const panelBase64 = [];
    const outputFiles = [];

    for (const viewId of initInfo.viewIds) {
      const cap = await page.evaluate((id) => window.__APP__.captureViewPngBase64(id, 0), viewId);
      const outPath = path.join(args.outDir, `${viewId}.png`);
      const buf = Buffer.from(cap.base64, 'base64');
      fs.writeFileSync(outPath, buf);
      panelBase64.push(cap.base64);
      outputFiles.push(`${viewId}.png`);
      panelMetrics[viewId] = {
        bytes: buf.length,
        renderMs: Number(cap.renderMs.toFixed(2)),
        totalMs: Number(cap.totalMs.toFixed(2)),
      };
      console.log(`[RENDER] ${viewId}.png (${buf.length} B) render=${cap.renderMs.toFixed(1)}ms total=${cap.totalMs.toFixed(1)}ms`);
    }

    const grid = await page.evaluate((list) => window.__APP__.stitchContactSheet(list), panelBase64);
    const gridBuf = Buffer.from(grid.base64, 'base64');
    const gridPath = path.join(args.outDir, 'contact_sheet_grid.png');
    fs.writeFileSync(gridPath, gridBuf);
    outputFiles.push('contact_sheet_grid.png');
    console.log(`[GRID] Wrote contact_sheet_grid.png (${grid.width}x${grid.height}, ${gridBuf.length} B, meanRGB=${JSON.stringify(grid.meanRgb)}, magentaPx=${grid.magentaPx})`);

    let animBench = null;
    if (args.frames > 0) {
      animBench = await page.evaluate(
        ({ count }) => window.__APP__.benchmarkAnimation('shot_05_alley_hero', count),
        { count: args.frames },
      );
      console.log(`[BENCH ${args.frames}F]`, JSON.stringify(animBench));
    } else {
      console.log('[BENCH] Skipped (--frames 0)');
    }

    const totalSec = Number(((performance.now() - tAll0) / 1000).toFixed(3));
    const metrics = {
      engine: `three.js r${initInfo.threeRevision}`,
      mode: args.useGpu ? 'gpu_benchmark' : 'github_actions_swiftshader',
      webglVendor: initInfo.webglVendor,
      webglRenderer: initInfo.webglRenderer,
      sceneBuildMs: {
        shot_01_skyline: initInfo.skylineBuildMs,
        shot_05_alley_jump: initInfo.alleyBuildMs,
      },
      glbLoaded: {
        skyline: initInfo.skylineGlbLoaded,
        alley: initInfo.alleyGlbLoaded,
      },
      panels: panelMetrics,
      grid: {
        resolution: `${grid.width}x${grid.height}`,
        bytes: gridBuf.length,
        meanRgb: grid.meanRgb,
        magentaPx: grid.magentaPx,
      },
      animationBenchmark: animBench,
      totalSeconds: totalSec,
      outputFiles,
    };

    const metricsPath = path.join(args.outDir, 'threejs_metrics.json');
    fs.writeFileSync(metricsPath, JSON.stringify(metrics, null, 2));
    console.log(`[METRICS] Wrote ${metricsPath} (total=${totalSec}s)`);
  } finally {
    await browser.close();
    server.close();
  }
}

main().catch((err) => {
  console.error('[FATAL]', err);
  process.exit(1);
});
