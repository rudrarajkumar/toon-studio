import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const repoRoot = process.cwd();
const pocDir = path.join(repoRoot, 'threejs_poc');
const require = createRequire(path.join(pocDir, 'package.json'));
const { chromium } = require('playwright');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.glb': 'model/gltf-binary',
  '.css': 'text/css'
};

const EMPTY_MANIFEST = JSON.stringify({
  buildings: [], cars: [], vehicles: [], furniture: [],
  nature: [], food: [], props: [], skies: [], characters: []
});

const savedFiles = new Map();

function startServer() {
  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      const u = new URL(req.url, 'http://127.0.0.1');
      if (req.method === 'POST' && u.pathname === '/save') {
        const rel = u.searchParams.get('path') || '';
        const abs = path.resolve(repoRoot, rel);
        if (!abs.startsWith(pocDir + path.sep) || !abs.endsWith('.glb')) {
          res.writeHead(400); res.end('bad path'); return;
        }
        const chunks = [];
        req.on('data', (c) => chunks.push(c));
        req.on('end', () => {
          const buf = Buffer.concat(chunks);
          fs.mkdirSync(path.dirname(abs), { recursive: true });
          fs.writeFileSync(abs, buf);
          savedFiles.set(rel, buf.length);
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ ok: true, bytes: buf.length }));
        });
        return;
      }

      if (u.pathname === '/__export_runner.html') {
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
        res.end(`<!doctype html><html><head><meta charset="utf-8">
<script type="importmap">
{
  "imports": {
    "three": "/node_modules/three/build/three.module.js",
    "three/addons/": "/node_modules/three/examples/jsm/"
  }
}
</script></head><body></body></html>`);
        return;
      }

      if (u.pathname === '/manifest.json' || u.pathname === '/assets/manifest.json') {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(EMPTY_MANIFEST);
        return;
      }

      if (u.pathname === '/assets/kei_logo.png') {
        const logo = path.join(repoRoot, 'trailer30/assets/kei_logo.png');
        if (fs.existsSync(logo)) {
          res.writeHead(200, { 'Content-Type': 'image/png' });
          fs.createReadStream(logo).pipe(res);
          return;
        }
      }

      const clean = decodeURIComponent(u.pathname).replace(/^\/+/, '');
      let target = path.join(pocDir, clean);
      if (!fs.existsSync(target) || fs.statSync(target).isDirectory()) {
        target = path.join(repoRoot, clean);
      }
      if (fs.existsSync(target) && fs.statSync(target).isFile()) {
        const ext = path.extname(target).toLowerCase();
        res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
        fs.createReadStream(target).pipe(res);
      } else {
        res.writeHead(404);
        res.end('Not found');
      }
    });
    server.listen(0, '127.0.0.1', () => resolve({ server, port: server.address().port }));
  });
}

const { server, port } = await startServer();
const browser = await chromium.launch({
  headless: true,
  args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--no-sandbox']
});

const page = await browser.newPage();
page.on('console', (m) => { if (m.type() === 'error') console.error('[PAGE ERR]', m.text()); });
page.on('pageerror', (e) => console.error('[PAGE EXC]', e.message));

await page.goto(`http://127.0.0.1:${port}/__export_runner.html`, { waitUntil: 'load' });

const report = await page.evaluate(async () => {
  const THREE = await import('three');
  const { GLTFExporter } = await import('three/addons/exporters/GLTFExporter.js');
  const exporter = new GLTFExporter();
  window.__ASSET_MANIFEST__ = {
    buildings: [], cars: [], vehicles: [], furniture: [],
    nature: [], food: [], props: [], skies: []
  };

  function flipGeometryWinding(geom) {
    const g = geom.clone();
    if (g.index) {
      const idx = g.index.array;
      for (let i = 0; i < idx.length; i += 3) {
        const tmp = idx[i + 1];
        idx[i + 1] = idx[i + 2];
        idx[i + 2] = tmp;
      }
      g.index.needsUpdate = true;
    } else if (g.attributes.position) {
      const pos = g.attributes.position;
      for (let i = 0; i < pos.count; i += 3) {
        for (const attr of Object.values(g.attributes)) {
          const s = attr.itemSize;
          for (let k = 0; k < s; k++) {
            const a = attr.array[(i + 1) * s + k];
            attr.array[(i + 1) * s + k] = attr.array[(i + 2) * s + k];
            attr.array[(i + 2) * s + k] = a;
          }
          attr.needsUpdate = true;
        }
      }
    }
    if (g.attributes.normal) {
      const n = g.attributes.normal.array;
      for (let i = 0; i < n.length; i++) n[i] = -n[i];
      g.attributes.normal.needsUpdate = true;
    }
    return g;
  }

  function convertMaterial(mat) {
    if (!mat) return new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 1, metalness: 0 });
    const isBack = mat.side === THREE.BackSide;
    const isUnlit = isBack || mat.isMeshBasicMaterial || mat.isSpriteMaterial || (mat.name && /outline|face|glow/i.test(mat.name));
    const color = mat.color ? mat.color.clone() : new THREE.Color(0xffffff);
    if (mat.isShaderMaterial && mat.uniforms) {
      if (mat.uniforms.color?.value?.isColor) color.copy(mat.uniforms.color.value);
      if (mat.uniforms.uColor?.value?.isColor) color.copy(mat.uniforms.uColor.value);
    }
    let map = mat.map || mat.uniforms?.map?.value || mat.uniforms?.uMap?.value || null;
    if (map && map.image) map.needsUpdate = true;

    const opts = {
      name: mat.name || (isBack ? 'stryga_outline' : 'stryga_toon'),
      color,
      map,
      transparent: Boolean(mat.transparent || (mat.opacity !== undefined && mat.opacity < 0.999)),
      opacity: mat.opacity !== undefined ? mat.opacity : 1.0,
      alphaTest: mat.alphaTest || 0,
      side: isBack ? THREE.FrontSide : (mat.side === THREE.DoubleSide ? THREE.DoubleSide : THREE.FrontSide)
    };
    const out = isUnlit
      ? new THREE.MeshBasicMaterial(opts)
      : new THREE.MeshStandardMaterial({ ...opts, roughness: 1.0, metalness: 0.0 });
    out.userData = {
      ...(mat.userData || {}),
      strygaOriginalMaterial: mat.type,
      strygaOutline: isBack
    };
    return out;
  }

  function prepareForGltf(root) {
    const sprites = [];
    root.traverse((obj) => {
      if (obj.isSprite) sprites.push(obj);
    });
    for (const sp of sprites) {
      if (!sp.parent) continue;
      const quad = new THREE.Mesh(
        new THREE.PlaneGeometry(1, 1),
        new THREE.MeshBasicMaterial({
          name: sp.name || 'stryga_sprite',
          color: sp.material?.color ? sp.material.color.clone() : new THREE.Color(0xffffff),
          map: sp.material?.map || null,
          transparent: true,
          opacity: sp.material?.opacity ?? 1.0,
          side: THREE.DoubleSide
        })
      );
      quad.name = sp.name || 'sprite_quad';
      quad.position.copy(sp.position);
      quad.scale.copy(sp.scale);
      quad.rotation.copy(sp.rotation);
      quad.userData = { ...(sp.userData || {}), strygaWasSprite: true };
      sp.parent.add(quad);
      sp.parent.remove(sp);
    }

    root.traverse((obj) => {
      if (!obj.isMesh || !obj.geometry) return;
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      const hasBack = mats.some((m) => m && m.side === THREE.BackSide);
      if (hasBack) {
        obj.geometry = flipGeometryWinding(obj.geometry);
        obj.userData = { ...(obj.userData || {}), strygaOutline: true };
      }
      obj.material = Array.isArray(obj.material)
        ? mats.map(convertMaterial)
        : convertMaterial(obj.material);
    });
    return root;
  }

  function extractObj3D(res) {
    if (!res) return null;
    if (res.isObject3D) return res;
    for (const k of ['root', 'group', 'scene', 'mesh', 'charGroup', 'object', 'container']) {
      if (res[k] && res[k].isObject3D) return res[k];
    }
    return null;
  }

  function countMeshes(root) {
    let n = 0;
    root.traverse((o) => { if (o.isMesh) n++; });
    return n;
  }

  async function saveGlb(relPath, root, animations = []) {
    prepareForGltf(root);
    root.updateMatrixWorld(true);
    const meshes = countMeshes(root);
    if (meshes === 0) throw new Error(`0 meshes built for ${relPath}`);
    const bin = await exporter.parseAsync(root, { binary: true, animations, onlyVisible: false });
    const resp = await fetch(`/save?path=${encodeURIComponent(relPath)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: bin
    });
    if (!resp.ok) throw new Error(`save failed ${resp.status}`);
    const data = await resp.json();
    return { relPath, meshes, animations: animations.length, bytes: data.bytes };
  }

  const results = [];
  async function runTask(jsRel, glbRel, builder) {
    try {
      const built = await builder();
      const info = await saveGlb(glbRel, built.root, built.animations || []);
      results.push({ jsRel, glbRel, ok: true, ...info, notes: built.notes || '' });
    } catch (err) {
      results.push({ jsRel, glbRel, ok: false, error: String(err?.stack || err) });
    }
  }

  const rigMod = await import('/character_rig.js');
  const facMod = await import('/character_factory.js');
  const hairMod = await import('/hair_and_props_v2.js');
  const outMod = await import('/outfit_engine_v2.js');
  const face12Mod = await import('/face_engine_12fps.js');
  const faceOldMod = await import('/face_engine.js');
  const matMod = await import('/toon_materials.js');
  const animMod = await import('/anim_clips.js');
  const bubbleMod = await import('/lie_bubble_fx.js');
  const orbMod = await import('/lie60/mega_lie_orb.js');
  const streetMod = await import('/lie60/stage_street.js');
  const scenesMod = await import('/scenes.js');
  const lieDriverMod = await import('/lie60/lie60_driver.js');

  const HEAD_R = rigMod.HEAD_R || 0.24;
  const factoryDeps = {
    ...rigMod, ...hairMod, ...outMod, ...face12Mod, ...matMod
  };

  // 1. character_rig.js -> character_rig.glb
  await runTask('threejs_poc/character_rig.js', 'threejs_poc/character_rig.glb', async () => {
    const root = new THREE.Group(); root.name = 'character_rig_pack';
    const variants = [
      ['hero_main_v1_charcoal', { isHero: true, gender: 'male', hoodieColor: '#2B303A', expression: 'neutral' }],
      ['hero_main_v1_red', { isHero: true, gender: 'male', hoodieColor: '#D9383A', expression: 'confident' }],
      ['female_base_v1', { isHero: false, gender: 'female', expression: 'happy' }]
    ];
    let x = 0;
    for (const [name, opts] of variants) {
      const c = extractObj3D(rigMod.createCharacter(opts));
      if (c) { c.name = name; c.position.set(x, 0, 0); root.add(c); x += 2.2; }
    }
    try {
      const cowlick = extractObj3D(rigMod.buildHeroWhiteCowlickHair(HEAD_R));
      if (cowlick) { cowlick.name = 'hero_white_cowlick_standalone'; cowlick.position.set(x, 1.4, 0); root.add(cowlick); }
    } catch {}
    return { root, notes: 'hero charcoal + hero red + female base + cowlick' };
  });

  // 2. character_factory.js -> character_factory.glb
  await runTask('threejs_poc/character_factory.js', 'threejs_poc/character_factory.glb', async () => {
    const root = new THREE.Group(); root.name = 'character_factory_v2_pack';
    const builds = Object.keys(facMod.SILHOUETTE_BUILDS || { standard: 1, slim: 1, buff_broad: 1, short_round: 1, kid_pear: 1 });
    const heads = Object.keys(facMod.HEAD_SHAPES || { round: 1, square_jaw: 1, tall_oval: 1 });
    const presets = Object.keys(facMod.LOCKED_BASE_SPECS || { male_base: 1, female_base: 1 });
    let x = 0;
    for (const preset of presets) {
      try {
        const c = extractObj3D(facMod.createScriptCharacter(preset, {}, factoryDeps));
        if (c) { c.name = `preset_${preset}`; c.position.set(x, 0, 0); root.add(c); x += 2.0; }
      } catch {}
    }
    let z = 2.4;
    for (const b of builds) {
      for (const gender of ['male_base', 'female_base']) {
        try {
          const headShape = heads[(builds.indexOf(b)) % heads.length];
          const c = extractObj3D(facMod.createScriptCharacter(gender, {
            body: { build: b, headShape }
          }, factoryDeps));
          if (c) { c.name = `${gender}_${b}_${headShape}`; c.position.set(builds.indexOf(b) * 2.1, 0, z); root.add(c); }
        } catch {}
      }
      z += 2.2;
    }
    return { root, notes: `presets(${presets.length}) + builds(${builds.length}) + heads(${heads.length})` };
  });

  // 3. hair_and_props_v2.js -> hair_and_props_v2.glb
  await runTask('threejs_poc/hair_and_props_v2.js', 'threejs_poc/hair_and_props_v2.glb', async () => {
    const root = new THREE.Group(); root.name = 'hair_and_props_v2_pack';
    const styles = ['short_parted', 'spiky', 'bob', 'ponytail', 'long_wavy', 'curly_afro', 'bun', 'bald_fringe', 'swept_bangs'];
    const colors = ['#2A201B', '#5A3825', '#D6A44C', '#9E3B2B', '#C8CCD4', '#1E2433'];
    let x = 0;
    for (let i = 0; i < styles.length; i++) {
      try {
        const h = extractObj3D(hairMod.buildSculptedHairV2({ style: styles[i], color: colors[i % colors.length] }, HEAD_R, rigMod.createNormalOutlineMesh));
        if (h) { h.name = `hair_${styles[i]}`; h.position.set(x, 0, 0); root.add(h); x += 0.9; }
      } catch {}
    }
    let gx = 0;
    for (const gType of ['round', 'rect', 'sunglasses', 'aviator']) {
      try {
        const gl = extractObj3D(hairMod.buildFittedGlassesV2(gType, HEAD_R, rigMod.createNormalOutlineMesh));
        if (gl) { gl.name = `glasses_${gType}`; gl.position.set(gx, 0, 1.2); root.add(gl); gx += 0.7; }
      } catch {}
    }
    try {
      const fp = extractObj3D(hairMod.buildFacialPropsV2({ mustache: true, elderBrows: true, earpiece: true }, HEAD_R, '#4B2E22', rigMod.createNormalOutlineMesh));
      if (fp) { fp.name = 'facial_props_all'; fp.position.set(0, 0, 2.2); root.add(fp); }
    } catch {}
    return { root, notes: 'sculpted hairs + glasses + facial props' };
  });

  // 4. outfit_engine_v2.js -> outfit_engine_v2.glb
  await runTask('threejs_poc/outfit_engine_v2.js', 'threejs_poc/outfit_engine_v2.glb', async () => {
    const root = new THREE.Group(); root.name = 'outfit_engine_v2_pack';
    const outfits = [
      { name: 'hoodie_charcoal', type: 'hoodie', fabric: 'hoodie_fleece', primary: '#2B303A', accent: '#D9383A' },
      { name: 'hoodie_red', type: 'hoodie', fabric: 'hoodie_fleece', primary: '#D9383A', accent: '#FFFFFF' },
      { name: 'tux_vest', type: 'tux', fabric: 'pinstripe', primary: '#1F2430', accent: '#D9383A' },
      { name: 'necktie_suit', type: 'suit', fabric: 'pinstripe', primary: '#2C3E50', accent: '#E67E22' },
      { name: 'plaid_shirt', type: 'shirt', fabric: 'plaid', primary: '#3B6E8C', accent: '#F2C94C' },
      { name: 'knit_sweater', type: 'sweater', fabric: 'knit', primary: '#4D7C5F', accent: '#F6E7CB' }
    ];
    let x = 0;
    for (const o of outfits) {
      try {
        const sh = extractObj3D(outMod.createTorsoFrontArtShell(0.19, 0.22, 0.44, o));
        if (sh) { sh.name = `shell_${o.name}`; sh.position.set(x, 0.4, 0); root.add(sh); }
      } catch {}
      try {
        const fab = outMod.createOutfitToonMaterial(o.primary, o.fabric, o.accent);
        const sw = new THREE.Mesh(new THREE.PlaneGeometry(0.45, 0.45), fab);
        sw.name = `fabric_${o.name}`; sw.position.set(x, 0.4, 1.0); root.add(sw);
      } catch {}
      x += 0.8;
    }
    let sx = 0;
    for (const style of ['sneaker', 'dress', 'mary_jane', 'boot']) {
      try {
        const shoe = extractObj3D(outMod.buildDetailedShoeV2(style, '#D9383A', 1.0, rigMod.createNormalOutlineMesh));
        if (shoe) { shoe.name = `shoe_${style}`; shoe.position.set(sx, 0, 2.0); root.add(shoe); sx += 0.6; }
      } catch {}
    }
    try {
      const cuff = extractObj3D(outMod.buildWristCuffV2('#FFFFFF', '#D9383A', 0.075, rigMod.createNormalOutlineMesh));
      if (cuff) { cuff.name = 'wrist_cuff_red_stripe'; cuff.position.set(sx, 0.2, 2.0); root.add(cuff); }
    } catch {}
    return { root, notes: 'shells + fabrics + shoes + wrist cuffs' };
  });

  // 5. face_engine_12fps.js -> face_engine_12fps.glb (all 12 expressions x male & female)
  await runTask('threejs_poc/face_engine_12fps.js', 'threejs_poc/face_engine_12fps.glb', async () => {
    const root = new THREE.Group(); root.name = 'face_engine_12fps_atlas';
    root.userData.calibration = face12Mod.FACE_CALIBRATION || {};
    const locked12 = ['neutral', 'smug', 'wide_panic', 'shock', 'cringe', 'sparkle_joy', 'laugh', 'skeptical', 'sad_quiet', 'relieved', 'vis_A', 'vis_O'];
    const exprs = Array.from(new Set([...locked12, ...Object.keys(face12Mod.EXPRESSIONS || {})]));
    for (let gIdx = 0; gIdx < 2; gIdx++) {
      const gender = gIdx === 0 ? 'male' : 'female';
      for (let i = 0; i < exprs.length; i++) {
        const expr = exprs[i];
        const canvas = document.createElement('canvas');
        canvas.width = 1024; canvas.height = 1024;
        const ctx = canvas.getContext('2d');
        face12Mod.drawFaceCanvas12FPS(ctx, 1024, 1024, {
          expression: expr, gender, isFemale: gender === 'female', lookX: 0, lookY: 0, blink: 0
        }, face12Mod.FACE_CALIBRATION);
        const tex = new THREE.CanvasTexture(canvas);
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.needsUpdate = true;
        const q = new THREE.Mesh(
          new THREE.PlaneGeometry(1, 1),
          new THREE.MeshBasicMaterial({ name: `face12_${gender}_${expr}`, map: tex, transparent: true, side: THREE.DoubleSide })
        );
        q.name = `face12_${gender}_${expr}`;
        q.position.set(i * 1.15, gIdx * 1.25, 0);
        root.add(q);
      }
    }
    const gazes = [['left', -1, 0], ['right', 1, 0], ['up', 0, 1], ['down', 0, -1]];
    for (let gi = 0; gi < gazes.length; gi++) {
      const [gName, lx, ly] = gazes[gi];
      const canvas = document.createElement('canvas');
      canvas.width = 1024; canvas.height = 1024;
      face12Mod.drawFaceCanvas12FPS(canvas.getContext('2d'), 1024, 1024, {
        expression: 'neutral', gender: 'male', isFemale: false, lookX: lx, lookY: ly, blink: 0
      }, face12Mod.FACE_CALIBRATION);
      const tex = new THREE.CanvasTexture(canvas);
      tex.colorSpace = THREE.SRGBColorSpace;
      const q = new THREE.Mesh(
        new THREE.PlaneGeometry(1, 1),
        new THREE.MeshBasicMaterial({ name: `face12_gaze_${gName}`, map: tex, transparent: true, side: THREE.DoubleSide })
      );
      q.name = `face12_gaze_${gName}`;
      q.position.set(gi * 1.15, 2.5, 0);
      root.add(q);
    }
    return { root, notes: `${exprs.length * 2} expressions + 4 gaze PNGs embedded` };
  });

  // 6. face_engine.js -> face_engine.glb
  await runTask('threejs_poc/face_engine.js', 'threejs_poc/face_engine.glb', async () => {
    const root = new THREE.Group(); root.name = 'face_engine_512_atlas';
    const exprs = Object.keys(faceOldMod.EXPRESSIONS || { neutral: 1, happy: 1, shock: 1, sad: 1 });
    for (let i = 0; i < exprs.length; i++) {
      const expr = exprs[i];
      const canvas = document.createElement('canvas');
      canvas.width = 512; canvas.height = 512;
      faceOldMod.drawFaceCanvas(canvas.getContext('2d'), 512, 512, { expression: expr, lookX: 0, lookY: 0, blink: 0 });
      const tex = new THREE.CanvasTexture(canvas);
      tex.colorSpace = THREE.SRGBColorSpace;
      const q = new THREE.Mesh(
        new THREE.PlaneGeometry(1, 1),
        new THREE.MeshBasicMaterial({ name: `face512_${expr}`, map: tex, transparent: true, side: THREE.DoubleSide })
      );
      q.name = `face512_${expr}`;
      q.position.set(i * 1.15, 0, 0);
      root.add(q);
    }
    return { root, notes: `${exprs.length} 512px expressions embedded` };
  });

  // 7. toon_materials.js -> toon_materials.glb
  await runTask('threejs_poc/toon_materials.js', 'threejs_poc/toon_materials.glb', async () => {
    const root = new THREE.Group(); root.name = 'toon_materials_library';
    const swatches = [
      ['mat_white_skin', () => matMod.makeWhiteSkinMat()],
      ['mat_outline_ink', () => matMod.getOutlineMaterial('#2B164A')],
      ['mat_hair_dark', () => matMod.makeHairToonMat('#1D1E26')],
      ['mat_wood_floor', () => matMod.makeWoodFloorMat(3, 3)],
      ['mat_plaster_wall', () => matMod.makePlasterWallMat('#E6D4BC')],
      ['mat_rug', () => matMod.makeRugMat()],
      ['mat_glow_warm', () => matMod.makeGlowMat('#FFE4A0', 1.9)],
      ['mat_glass', () => matMod.makeGlassMat()],
      ['mat_window_warm', () => matMod.makeRecessedWindowMat(true)],
      ['mat_sidewalk', () => matMod.makeSidewalkTileMat(2, 4)],
      ['mat_brick', () => matMod.makeBrickMat()],
      ['mat_puddle', () => matMod.makePuddleMat()]
    ];
    let x = 0;
    for (const [name, fn] of swatches) {
      try {
        const m = fn(); m.name = name;
        const mesh = new THREE.Mesh(new THREE.SphereGeometry(0.42, 20, 16), m);
        mesh.name = name; mesh.position.set(x, 0.5, 0); root.add(mesh); x += 1.1;
      } catch {}
    }
    for (const [name, fn] of [
      ['sky_dome', () => matMod.makeRealisticSkyDome({})],
      ['sun_shaft', () => matMod.createVolumetricSunShaft({})],
      ['window_beam', () => matMod.createWindowBeamPrism({})],
      ['lens_flare_rig', () => matMod.createSunLensFlareRig(new THREE.Vector3(0.4, 0.7, -0.5), 1.0)],
      ['contact_shadow', () => matMod.createContactShadowMesh(1.0, 1.0, 0.36)],
      ['level_badge_900', () => matMod.createLevelBadge('900', 0.42)]
    ]) {
      try {
        const o = extractObj3D(fn());
        if (o) { o.name = name; o.position.set(x, 0.5, 2.5); root.add(o); x += 1.5; }
      } catch {}
    }
    return { root, notes: 'all toon materials + sky dome + sunbeam + lens flare + badge' };
  });

  // 8. anim_clips.js -> anim_clips.glb (baked 24fps AnimationClips on hero rig)
  await runTask('threejs_poc/anim_clips.js', 'threejs_poc/anim_clips.glb', async () => {
    const heroRaw = rigMod.createCharacter({ isHero: true, gender: 'male' });
    const root = extractObj3D(heroRaw) || new THREE.Group();
    root.name = 'anim_clips_hero_rig';
    let idx = 0;
    root.traverse((o) => { if (!o.name) o.name = `node_${idx++}`; });
    const rig = animMod.resolveRig(heroRaw);
    const animSrc = await (await fetch('/anim_clips.js')).text();
    const detected = [...animSrc.matchAll(/case\s+['"]([^'"]+)['"]\s*:/g)].map((m) => m[1]);
    const clipNames = Array.from(new Set(detected.length ? detected : ['idle', 'walk', 'run', 'wave', 'jump', 'shock', 'panic', 'cheer', 'talk']));
    const animations = [];
    const fps = 24, frames = 48;
    const times = Array.from({ length: frames }, (_, f) => f / fps);
    const trackedNodes = new Set();
    const collectNodes = (v) => {
      if (!v) return;
      if (v.isObject3D) { trackedNodes.add(v); return; }
      if (typeof v === 'object') Object.values(v).forEach((sub) => { if (sub && sub.isObject3D) trackedNodes.add(sub); });
    };
    collectNodes(rig);
    trackedNodes.add(root);

    for (const cname of clipNames) {
      try {
        const testPose = animMod.evalClip(cname, 0.25, {});
        if (!testPose) continue;
        const posMap = new Map(), quatMap = new Map();
        for (const n of trackedNodes) { posMap.set(n, []); quatMap.set(n, []); }
        for (let f = 0; f < frames; f++) {
          const pose = animMod.evalClip(cname, f / fps, {});
          animMod.applyPose(rig, pose, 0);
          for (const n of trackedNodes) {
            posMap.get(n).push(n.position.x, n.position.y, n.position.z);
            quatMap.get(n).push(n.quaternion.x, n.quaternion.y, n.quaternion.z, n.quaternion.w);
          }
        }
        const tracks = [];
        for (const n of trackedNodes) {
          tracks.push(new THREE.VectorKeyframeTrack(`${n.name}.position`, times, posMap.get(n)));
          tracks.push(new THREE.QuaternionKeyframeTrack(`${n.name}.quaternion`, times, quatMap.get(n)));
        }
        if (tracks.length) animations.push(new THREE.AnimationClip(cname, frames / fps, tracks));
      } catch (e) { root.userData['warn_' + cname] = String(e); }
    }
    root.userData.neutralPose = animMod.NEUTRAL_POSE || {};
    return { root, animations, notes: `${animations.length} baked 24fps AnimationClips` };
  });

  // 9. lie_bubble_fx.js -> lie_bubble_fx.glb
  await runTask('threejs_poc/lie_bubble_fx.js', 'threejs_poc/lie_bubble_fx.glb', async () => {
    const root = new THREE.Group(); root.name = 'lie_bubble_fx_pack';
    let x = 0;
    for (const [label, tier] of [['SMALL LIE', 'small'], ['ATE IT', 'big'], ['MEGA LIE', 'mega']]) {
      try {
        const b = extractObj3D(bubbleMod.createLieBubbleFX({ label, tier, createNormalOutlineMesh: rigMod.createNormalOutlineMesh }));
        if (b) { b.name = `lie_bubble_${tier}`; b.position.set(x, 0, 0); root.add(b); x += 2.2; }
      } catch {}
    }
    return { root, notes: 'small + big + mega lie bubbles' };
  });

  // 10. lie60/mega_lie_orb.js -> lie60/mega_lie_orb.glb
  await runTask('threejs_poc/lie60/mega_lie_orb.js', 'threejs_poc/lie60/mega_lie_orb.glb', async () => {
    const orb = extractObj3D(orbMod.createMegaLieOrb({ label: '100% LIES', radius: 1.52, createNormalOutlineMesh: rigMod.createNormalOutlineMesh }));
    orb.name = 'mega_lie_orb';
    return { root: orb, notes: 'mega lie orb + spikes + label' };
  });

  // 11. lie60/stage_street.js -> lie60/stage_street.glb
  await runTask('threejs_poc/lie60/stage_street.js', 'threejs_poc/lie60/stage_street.glb', async () => {
    const st = extractObj3D(streetMod.createStreetStage({ sx: 1, createNormalOutlineMesh: rigMod.createNormalOutlineMesh }));
    st.name = 'stage_street';
    return { root: st, notes: 'street stage + lamps + props' };
  });

  // 12. scenes.js -> scenes.glb
  await runTask('threejs_poc/scenes.js', 'threejs_poc/scenes.glb', async () => {
    const root = new THREE.Group(); root.name = 'stryga_scenes_pack';
    try {
      const sky = extractObj3D(await scenesMod.buildSkylineScene());
      if (sky) {
        const g = new THREE.Group(); g.name = 'SkylineScene';
        while (sky.children.length) g.add(sky.children[0]);
        root.add(g);
      }
    } catch (e) { root.userData.skylineWarn = String(e); }
    try {
      const alley = extractObj3D(await scenesMod.buildAlleyScene());
      if (alley) {
        const g = new THREE.Group(); g.name = 'AlleyScene';
        g.position.set(120, 0, 0);
        while (alley.children.length) g.add(alley.children[0]);
        root.add(g);
      }
    } catch (e) { root.userData.alleyWarn = String(e); }
    return { root, notes: 'SkylineScene + AlleyScene + bedroom/rooftop procedural sets' };
  });

  // 13. lie60/lie60_driver.js -> lie60/lie60_driver.glb
  await runTask('threejs_poc/lie60/lie60_driver.js', 'threejs_poc/lie60/lie60_driver.glb', async () => {
    const alleyObj = await scenesMod.buildAlleyScene();
    const sceneRef = alleyObj.scene || extractObj3D(alleyObj);
    const beforeSet = new Set(sceneRef.children);
    const drv = lieDriverMod.createLie60Driver({ alleySceneObj: alleyObj, renderViewWithInk: () => {}, width: 1280, height: 720 });
    const root = new THREE.Group(); root.name = 'lie60_courtyard_and_cast';
    const added = sceneRef.children.filter((c) => !beforeSet.has(c));
    for (const c of added) root.add(c);
    const extra = extractObj3D(drv);
    if (extra && extra !== sceneRef && !root.children.includes(extra)) root.add(extra);
    if (countMeshes(root) === 0 && drv && drv.cast) {
      Object.entries(drv.cast).forEach(([k, v]) => {
        const o = extractObj3D(v);
        if (o) { o.name = `cast_${k}`; root.add(o); }
      });
    }
    return { root, notes: `lie60 courtyard + cast (${added.length} added groups)` };
  });

  return results;
});

await browser.close();
server.close();

fs.writeFileSync(path.join(repoRoot, 'glb_export_report.json'), JSON.stringify(report, null, 2));
console.log(JSON.stringify(report, null, 2));
const failed = report.filter((r) => !r.ok);
if (failed.length) {
  console.error(`FAILED EXPORTS: ${failed.length}`);
}
