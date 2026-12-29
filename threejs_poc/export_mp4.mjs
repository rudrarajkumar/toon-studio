#!/usr/bin/env node
/**
 * PowerPod NVIDIA GPU Three.js benchmark & MP4 exporter:
 * 1. Probes up to 4 Chromium WebGL backends (Vulkan + EGL, headless_shell + full chromium)
 * 2. Strict GPU guard: verifies NVIDIA hardware renderer; aborts early with ICD diagnostics on SwiftShader fallback
 * 3. Captures all 6 1280x720 look-dev panels + 3x2 contact_sheet_grid.png
 * 4. Streams 120 raw RGBA frames via gl.readPixels -> binary POST /frame -> FFmpeg stdin (vflip + libx264 MP4)
 */
import { execSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..');

const FRAME_W = 1280;
const FRAME_H = 720;
const EXPECTED_FRAME_BYTES = FRAME_W * FRAME_H * 4;

function parseArgs(argv) {
  const args = {
    assetsDir: '',
    outDir: '/tmp/threejs_gpu_out',
    frames: 120,
    allowSoftware: false,
  };
  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--assets-dir' && argv[i + 1] !== undefined) args.assetsDir = argv[++i];
    else if (k === '--out' && argv[i + 1] !== undefined) args.outDir = argv[++i];
    else if (k === '--frames' && argv[i + 1] !== undefined) {
      const n = Number(argv[++i]);
      args.frames = Number.isFinite(n) && n > 0 ? Math.floor(n) : 120;
    } else if (k === '--allow-software') {
      args.allowSoftware = true;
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
  const buckets = { apartments: [], skyscrapers: [], industrial: [], suburban: [], cars: [] };
  if (!assetsDir || !fs.existsSync(assetsDir)) return buckets;

  const walk = (dir) => {
    for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
      const fp = path.join(dir, ent.name);
      if (ent.isDirectory()) walk(fp);
      else if (ent.isFile() && ent.name.toLowerCase().endsWith('.glb')) {
        const rel = path.relative(assetsDir, fp).split(path.sep).join('/');
        const url = `/kenney/${rel.split('/').map(encodeURIComponent).join('/')}`;
        for (const cat of classifyGlb(fp)) {
          if (buckets[cat]) buckets[cat].push(url);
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
  '.glb': 'model/gltf-binary',
  '.gltf': 'model/gltf+json',
};

function isHardwareNvidiaRenderer(rendererStr) {
  const s = String(rendererStr || '');
  if (/swiftshader|llvmpipe|softpipe|swrast|subzero|software/i.test(s)) return false;
  return /nvidia|geforce|rtx|gtx|tesla|quadro|l4|t4|a100|h100/i.test(s);
}

function safeCmd(cmd) {
  try {
    return execSync(cmd, { encoding: 'utf-8', timeout: 8000, stdio: ['ignore', 'pipe', 'pipe'] }).trim();
  } catch (err) {
    return `unavailable (${err.message.split('\n')[0]})`;
  }
}

function collectSystemDiagnostics() {
  return {
    nvidiaSmi: safeCmd('nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader'),
    nvidiaDriverCapabilities: process.env.NVIDIA_DRIVER_CAPABILITIES || 'unset',
    vulkanIcdFiles: safeCmd('ls -la /usr/share/vulkan/icd.d /etc/vulkan/icd.d 2>/dev/null || true'),
    eglVendorFiles: safeCmd('ls -la /usr/share/glvnd/egl_vendor.d /etc/glvnd/egl_vendor.d 2>/dev/null || true'),
    nvidiaLibs: safeCmd('ldconfig -p | grep -Ei "libGLX_nvidia|libEGL_nvidia|libnvidia-glcore|libvulkan" | head -n 20 || true'),
    vulkanInfoSummary: safeCmd('vulkaninfo --summary 2>&1 | head -n 35 || true'),
  };
}

async function writeFrameToFfmpeg(proc, buf) {
  if (!proc || proc.killed || !proc.stdin || proc.stdin.destroyed) {
    throw new Error('FFmpeg stdin is not writable');
  }
  if (!proc.stdin.write(buf)) {
    await Promise.race([
      once(proc.stdin, 'drain'),
      once(proc, 'close').then(() => {
        throw new Error('FFmpeg closed unexpectedly while draining stdin');
      }),
    ]);
  }
}

function startStaticAndPipeServer(assetsDir, manifest, getActiveFfmpeg) {
  const manifestJson = JSON.stringify(manifest);
  const logoCandidates = [
    path.join(REPO_ROOT, 'trailer30', 'assets', 'kei_logo.png'),
    path.join(REPO_ROOT, 'kei_logo.png'),
  ];
  const logoFile = logoCandidates.find((p) => fs.existsSync(p)) || '';
  const capFile = path.join(REPO_ROOT, 'baseball_cap.glb');

  return new Promise((resolve) => {
    const server = http.createServer(async (req, res) => {
      try {
        const reqUrl = new URL(req.url || '/', 'http://127.0.0.1');
        const pathname = decodeURIComponent(reqUrl.pathname);

        if (req.method === 'POST' && pathname === '/frame') {
          const proc = getActiveFfmpeg();
          if (!proc) {
            res.writeHead(503);
            res.end('FFmpeg pipe not active');
            return;
          }
          const chunks = [];
          for await (const chunk of req) chunks.push(chunk);
          const body = Buffer.concat(chunks);
          if (body.length !== EXPECTED_FRAME_BYTES) {
            res.writeHead(400);
            res.end(`Expected ${EXPECTED_FRAME_BYTES} RGBA bytes, got ${body.length}`);
            return;
          }
          await writeFrameToFfmpeg(proc, body);
          res.writeHead(200, { 'Content-Type': 'text/plain' });
          res.end('ok');
          return;
        }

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
      } catch (err) {
        console.error('[SERVER ERROR]', err.message);
        if (!res.headersSent) res.writeHead(500);
        res.end(err.message);
      }
    });

    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      resolve({ server, baseUrl: `http://127.0.0.1:${port}` });
    });
  });
}

const GPU_BACKENDS = [
  {
    name: 'angle_vulkan_full_chromium',
    channel: 'chromium',
    args: [
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--ignore-gpu-blocklist',
      '--enable-webgl',
      '--use-gl=angle',
      '--use-angle=vulkan',
      '--enable-features=Vulkan',
      '--disable-vulkan-surface',
      '--disable-gpu-vsync',
      '--disable-frame-rate-limit',
    ],
  },
  {
    name: 'angle_vulkan_shell',
    channel: undefined,
    args: [
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--ignore-gpu-blocklist',
      '--enable-webgl',
      '--use-gl=angle',
      '--use-angle=vulkan',
      '--enable-features=Vulkan',
      '--disable-vulkan-surface',
      '--disable-gpu-vsync',
      '--disable-frame-rate-limit',
    ],
  },
  {
    name: 'angle_egl_full_chromium',
    channel: 'chromium',
    args: [
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--ignore-gpu-blocklist',
      '--enable-webgl',
      '--use-gl=angle',
      '--use-angle=gl-egl',
      '--disable-gpu-vsync',
      '--disable-frame-rate-limit',
    ],
  },
  {
    name: 'egl_direct_shell',
    channel: undefined,
    args: [
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--ignore-gpu-blocklist',
      '--enable-webgl',
      '--use-gl=egl',
      '--disable-gpu-vsync',
      '--disable-frame-rate-limit',
    ],
  },
];

async function probeAndLaunchGpuBrowser(baseUrl) {
  const probeResults = [];

  for (const backend of GPU_BACKENDS) {
    let browser = null;
    try {
      const launchOpts = { headless: true, args: backend.args };
      if (backend.channel) launchOpts.channel = backend.channel;
      browser = await chromium.launch(launchOpts);
      const page = await browser.newPage({ viewport: { width: FRAME_W, height: FRAME_H } });
      await page.goto(`${baseUrl}/index.html`, { waitUntil: 'networkidle', timeout: 20000 });
      const gpuInfo = await page.evaluate(() => window.__APP__.getGpuInfo());
      const hwOk = isHardwareNvidiaRenderer(gpuInfo.webglRenderer);
      probeResults.push({
        backend: backend.name,
        status: hwOk ? 'NVIDIA_HARDWARE' : 'SOFTWARE_OR_NON_NVIDIA',
        webglVendor: gpuInfo.webglVendor,
        webglRenderer: gpuInfo.webglRenderer,
      });
      console.log(`[GPU PROBE] ${backend.name} -> ${hwOk ? 'NVIDIA_HARDWARE' : 'NON_NVIDIA'} | ${gpuInfo.webglRenderer}`);
      if (hwOk) {
        return { browser, page, selectedBackend: backend.name, gpuInfo, gpuVerified: true, probeResults };
      }
      await browser.close();
      browser = null;
    } catch (err) {
      probeResults.push({
        backend: backend.name,
        status: 'LAUNCH_ERROR',
        error: err.message.split('\n')[0],
      });
      console.log(`[GPU PROBE] ${backend.name} -> ERROR: ${err.message.split('\n')[0]}`);
      if (browser) {
        try { await browser.close(); } catch {}
      }
    }
  }

  return { browser: null, page: null, selectedBackend: null, gpuInfo: null, gpuVerified: false, probeResults };
}

async function main() {
  const tAll0 = performance.now();
  const args = parseArgs(process.argv);
  fs.mkdirSync(args.outDir, { recursive: true });

  const manifest = scanAssets(args.assetsDir);
  console.log('[ASSETS] Discovered GLB counts:', Object.fromEntries(Object.entries(manifest).map(([k, v]) => [k, v.length])));

  let activeFfmpeg = null;
  const { server, baseUrl } = await startStaticAndPipeServer(args.assetsDir, manifest, () => activeFfmpeg);

  let browser = null;
  try {
    const probe = await probeAndLaunchGpuBrowser(baseUrl);
    browser = probe.browser;
    const page = probe.page;

    if (!probe.gpuVerified && !args.allowSoftware) {
      const diagnostics = collectSystemDiagnostics();
      const totalSec = Number(((performance.now() - tAll0) / 1000).toFixed(3));
      const abortMetrics = {
        mode: 'powerpod_gpu_benchmark',
        gpuVerified: false,
        abortedEarly: true,
        reason: 'No Chromium backend resolved an NVIDIA hardware WebGL renderer; aborted before 120-frame loop to prevent wasting paid GPU time.',
        probeResults: probe.probeResults,
        systemDiagnostics: diagnostics,
        totalSeconds: totalSec,
        outputFiles: [],
      };
      const metricsPath = path.join(args.outDir, 'threejs_gpu_metrics.json');
      fs.writeFileSync(metricsPath, JSON.stringify(abortMetrics, null, 2));
      console.error('[GPU GUARD] ABORTED EARLY: No NVIDIA hardware WebGL renderer available. Diagnostics saved to threejs_gpu_metrics.json');
      return;
    }

    page.on('console', (msg) => console.log(`[BROWSER ${msg.type()}]`, msg.text()));
    page.on('pageerror', (err) => console.error('[BROWSER ERROR]', err.message));

    const initInfo = await page.evaluate(() => window.__APP__.initAll());
    console.log('[THREE GPU] Init complete:', JSON.stringify(initInfo));

    // 1. Capture all 6 look-dev panels + 3x2 contact sheet grid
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
    fs.writeFileSync(path.join(args.outDir, 'contact_sheet_grid.png'), gridBuf);
    outputFiles.push('contact_sheet_grid.png');
    console.log(`[GRID] contact_sheet_grid.png (${grid.width}x${grid.height}, ${gridBuf.length} B, meanRGB=${JSON.stringify(grid.meanRgb)}, magentaPx=${grid.magentaPx})`);

    // 2. Stream N raw RGBA frames via gl.readPixels -> binary POST /frame -> FFmpeg libx264 MP4
    const mp4Name = `shot_05_alley_${args.frames}f.mp4`;
    const mp4Path = path.join(args.outDir, mp4Name);
    const ffmpegStderr = [];

    const ff = spawn(
      'ffmpeg',
      [
        '-y',
        '-f', 'rawvideo',
        '-pixel_format', 'rgba',
        '-video_size', `${FRAME_W}x${FRAME_H}`,
        '-framerate', '24',
        '-i', 'pipe:0',
        '-vf', 'vflip',
        '-c:v', 'libx264',
        '-preset', 'veryfast',
        '-crf', '18',
        '-pix_fmt', 'yuv420p',
        '-movflags', '+faststart',
        mp4Path,
      ],
      { stdio: ['pipe', 'ignore', 'pipe'] },
    );
    ff.stderr.on('data', (d) => ffmpegStderr.push(d.toString()));
    activeFfmpeg = ff;

    const tExpStart = performance.now();
    const streamStats = await page.evaluate(
      ({ viewId, count }) => window.__APP__.exportRawFrames(viewId, count),
      { viewId: 'shot_05_alley_hero', count: args.frames },
    );
    const tFinStart = performance.now();
    ff.stdin.end();
    const [ffCode] = await once(ff, 'close');
    activeFfmpeg = null;
    const ffmpegFinalizeMs = performance.now() - tFinStart;
    const totalExportSec = (performance.now() - tExpStart) / 1000;

    if (ffCode !== 0) {
      throw new Error(`FFmpeg exited with code ${ffCode}: ${ffmpegStderr.join('').slice(-600)}`);
    }

    const mp4Bytes = fs.existsSync(mp4Path) ? fs.statSync(mp4Path).size : 0;
    outputFiles.push(mp4Name);
    const ffprobeOut = safeCmd(
      `ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height,nb_frames,r_frame_rate,duration -of json "${mp4Path}"`,
    );
    let ffprobeInfo = ffprobeOut;
    try { ffprobeInfo = JSON.parse(ffprobeOut); } catch {}

    const endToEndMsPerFrame = (totalExportSec * 1000) / args.frames;
    const projected1MinEndToEndSec = (endToEndMsPerFrame * 1440) / 1000;
    const totalSec = Number(((performance.now() - tAll0) / 1000).toFixed(3));

    const metrics = {
      engine: `three.js r${initInfo.threeRevision}`,
      mode: 'powerpod_gpu_benchmark',
      gpuVerified: probe.gpuVerified,
      selectedBackend: probe.selectedBackend,
      webglVendor: initInfo.webglVendor,
      webglRenderer: initInfo.webglRenderer,
      nvidiaSmi: safeCmd('nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader'),
      probeResults: probe.probeResults,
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
      mp4Export: {
        ...streamStats,
        ffmpegFinalizeMs: Number(ffmpegFinalizeMs.toFixed(2)),
        totalExportSec: Number(totalExportSec.toFixed(3)),
        endToEndMsPerFrame: Number(endToEndMsPerFrame.toFixed(2)),
        endToEndFps: Number((args.frames / Math.max(0.001, totalExportSec)).toFixed(2)),
        projected1MinEndToEndSec: Number(projected1MinEndToEndSec.toFixed(2)),
        mp4File: mp4Name,
        mp4Bytes,
        ffprobe: ffprobeInfo,
      },
      totalSeconds: totalSec,
      outputFiles,
    };

    const metricsPath = path.join(args.outDir, 'threejs_gpu_metrics.json');
    fs.writeFileSync(metricsPath, JSON.stringify(metrics, null, 2));
    console.log(`[MP4 EXPORT] ${mp4Name} (${mp4Bytes} B) | ${metrics.mp4Export.endToEndMsPerFrame} ms/f (${metrics.mp4Export.endToEndFps} FPS) | projected 1-min MP4 = ${metrics.mp4Export.projected1MinEndToEndSec}s`);
  } finally {
    if (activeFfmpeg && !activeFfmpeg.killed) {
      try { activeFfmpeg.kill('SIGKILL'); } catch {}
    }
    if (browser) {
      try { await browser.close(); } catch {}
    }
    server.close();
  }
}

main().catch((err) => {
  console.error('[FATAL]', err);
  process.exit(1);
});
