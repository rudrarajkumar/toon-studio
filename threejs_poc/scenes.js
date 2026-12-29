import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import {
  INK_HEX,
  convertGlbToToon,
  createContactShadowMesh,
  createLevelBadge,
  createSunLensFlareRig,
  createVolumetricSunShaft,
  createWindowBeamPrism,
  getOutlineMaterial,
  loadLogoDecalMaterial,
  makeBrickMat,
  makeGlassMat,
  makeGlowMat,
  makeOutlineGeometry,
  makePuddleMat,
  makeRealisticSkyDome,
  makeRecessedWindowMat,
  makeSidewalkTileMat,
  makeToonMat,
} from './toon_materials.js';
import {
  CROWD_HAIR_STYLES,
  createCharacter,
} from './character_rig.js';

const BEARD_ALLOWED = new Set(['luckbloxx_spiky', 'luckbloxx_parted', 'side_part_bob', 'curly_cap', 'elder_tufts']);

function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeBox(w, h, d, mat, pos, castShadow = true, receiveShadow = true) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  mesh.position.set(pos[0], pos[1], pos[2]);
  mesh.castShadow = castShadow;
  mesh.receiveShadow = receiveShadow;
  return mesh;
}

async function loadNormalizedGlb(loader, url, targetHeight) {
  try {
    const gltf = await loader.loadAsync(url);
    const model = gltf.scene;
    model.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(model);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);

    const anchor = new THREE.Group();
    const scale = size.y > 1e-4 ? targetHeight / size.y : 1.0;
    model.scale.setScalar(scale);
    model.position.set(-center.x * scale, -box.min.y * scale, -center.z * scale);
    anchor.add(model);
    return anchor;
  } catch (err) {
    console.warn(`[ASSETS] Failed to load ${url}:`, err.message);
    return null;
  }
}

async function fetchManifest() {
  try {
    const res = await fetch('/assets_manifest.json');
    if (!res.ok) return { apartments: [], skyscrapers: [], industrial: [], cars: [] };
    return await res.json();
  } catch {
    return { apartments: [], skyscrapers: [], industrial: [], cars: [] };
  }
}

let _treePuffGeomCache = null;
let _treePuffOutCache = null;

function makeLushTree(x, z, trunkMat, leafMat) {
  const g = new THREE.Group();
  const trunkGeom = new THREE.CylinderGeometry(0.20, 0.24, 2.3, 12);
  const trunk = new THREE.Mesh(trunkGeom, trunkMat);
  trunk.position.set(0, 1.15, 0);
  trunk.castShadow = true;
  trunk.receiveShadow = true;
  const trunkOut = new THREE.Mesh(makeOutlineGeometry(trunkGeom, 0.032), getOutlineMaterial(INK_HEX));
  trunkOut.castShadow = false;
  trunkOut.receiveShadow = false;
  trunkOut.userData.noOutline = true;
  trunk.add(trunkOut);
  g.add(trunk);

  if (!_treePuffGeomCache) {
    _treePuffGeomCache = new THREE.SphereGeometry(1.0, 16, 12);
    _treePuffOutCache = makeOutlineGeometry(_treePuffGeomCache, 0.045);
  }
  const outlineMat = getOutlineMaterial(INK_HEX);

  const puffs = [
    [0.0, 3.35, 0.0, 1.48],
    [0.72, 2.95, -0.40, 1.05],
    [-0.70, 3.00, 0.34, 1.08],
    [0.20, 2.85, 0.65, 0.98],
    [-0.30, 3.05, -0.62, 1.02],
  ];
  for (const [ox, oy, oz, rad] of puffs) {
    const lf = new THREE.Mesh(_treePuffGeomCache, leafMat);
    lf.position.set(ox, oy, oz);
    lf.scale.set(rad * 1.06, rad * 0.82, rad * 1.06);
    lf.castShadow = true;
    lf.receiveShadow = true;
    const out = new THREE.Mesh(_treePuffOutCache, outlineMat);
    out.castShadow = false;
    out.receiveShadow = false;
    out.userData.noOutline = true;
    lf.add(out);
    g.add(lf);
  }
  const shadow = createContactShadowMesh(3.2, 3.2, 0.28);
  shadow.position.set(0, 0.04, 0);
  g.add(shadow);
  g.position.set(x, 0, z);
  return g;
}

function makeSignTexture(text, bgHex = '#F59E0B') {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 512;
  const ctx = c.getContext('2d');
  ctx.fillStyle = bgHex;
  ctx.fillRect(0, 0, 256, 512);
  ctx.strokeStyle = INK_HEX;
  ctx.lineWidth = 14;
  ctx.strokeRect(7, 7, 242, 498);
  ctx.font = '900 108px "DejaVu Sans", "Arial Black", sans-serif';
  ctx.fillStyle = '#FFFFFF';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 128, 256);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/**
 * SHOT 01: Golden-Hour Coastal Metropolis Avenue + Aerial Dive (Panels 1 & 2)
 * with Realistic Golden Sky, Volumetric Diagonal Sun Rays & Optical Sun Lens Flare.
 */
export async function buildSkylineScene() {
  const t0 = performance.now();
  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog('#F0D4B4', 86, 275);
  const skySunDir = new THREE.Vector3(0.34, 0.26, -0.90).normalize();
  const skyDome = makeRealisticSkyDome({ sunDir: [0.34, 0.26, -0.90], cloudCoverage: 0.48, timeOffset: 10.0 });
  scene.add(skyDome);

  // Calibrated Three.js r188 golden-hour lighting (zero overexposure)
  const hemi = new THREE.HemisphereLight('#FFF4E4', '#C8AE98', 0.66);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight('#FFE4BE', 1.65);
  sun.position.set(60, 74, 48);
  sun.target.position.set(0, 0, -65);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.camera.near = 10;
  sun.shadow.camera.far = 340;
  sun.shadow.camera.left = -95;
  sun.shadow.camera.right = 95;
  sun.shadow.camera.top = 110;
  sun.shadow.camera.bottom = -95;
  sun.shadow.bias = -0.0005;
  scene.add(sun);
  scene.add(sun.target);

  const groundMat = makeToonMat('#B5B8C2');
  const roadMat = makeToonMat('#5D6778');
  const walkMat = makeSidewalkTileMat(2, 54);
  const stripeMat = new THREE.MeshBasicMaterial({ color: '#EDE6D8' });
  const oceanMat = makeToonMat('#7BB8E8');
  const hillMat = makeToonMat('#A8CCA8');
  const trunkMat = makeToonMat('#8B5A3C');
  const leafGreen = makeToonMat('#4ADE80');
  const leafPink = makeToonMat('#F9A8D4');
  const poleMat = makeToonMat('#334155');
  const lampGlow = makeGlowMat('#FFE4A0', 1.9);
  const brickOrange = makeToonMat('#E88B5A');
  const brickCream = makeToonMat('#F2CFA5');
  const glassTower = makeGlassMat('#DCEEFF', '#8AC2F0', '#5894D4');
  const winDay = makeRecessedWindowMat(false);
  const winWarm = makeRecessedWindowMat(true);
  const trimWhite = makeToonMat('#EAE0D0');
  const darkSteel = makeToonMat('#33475E');
  const roofSlab = makeToonMat('#D2C7B8');
  const awnRed = makeToonMat('#EF4444');
  const awnBlue = makeToonMat('#3B82F6');
  const awnWht = makeToonMat('#EAE5DC');
  const bridgeRed = makeToonMat('#DC2626');
  const bridgeDeck = makeToonMat('#475569');

  scene.add(makeBox(340, 0.5, 270, groundMat, [0, -0.35, -95], false, true));
  scene.add(makeBox(760, 0.4, 320, oceanMat, [0, -0.55, -365], false, false));
  for (const [hx, hz, sx, sy] of [[-145, -470, 175, 24], [20, -495, 210, 30], [175, -475, 185, 22]]) {
    const hill = new THREE.Mesh(new THREE.SphereGeometry(1, 18, 12), hillMat);
    hill.position.set(hx, -5, hz);
    hill.scale.set(sx, sy, 68);
    scene.add(hill);
  }

  scene.add(makeBox(16.4, 0.2, 260, roadMat, [0, -0.05, -95], false, true));
  scene.add(makeBox(130, 0.2, 12, roadMat, [0, -0.04, -14], false, true));
  scene.add(makeBox(5.6, 0.24, 195, walkMat, [-11.0, 0.08, -105], false, true));
  scene.add(makeBox(5.6, 0.24, 195, walkMat, [11.0, 0.08, -105], false, true));

  for (let dz = 12; dz >= -205; dz -= 9) {
    if (dz <= -8 && dz >= -21) continue;
    scene.add(makeBox(0.28, 0.03, 3.8, stripeMat, [0, 0.07, dz], false, false));
    scene.add(makeBox(0.18, 0.03, 2.8, stripeMat, [-4.1, 0.07, dz], false, false));
    scene.add(makeBox(0.18, 0.03, 2.8, stripeMat, [4.1, 0.07, dz], false, false));
  }
  for (const cx of [-6.0, -3.6, -1.2, 1.2, 3.6, 6.0]) {
    scene.add(makeBox(1.0, 0.03, 3.4, stripeMat, [cx, 0.07, -21.8], false, false));
  }

  const leftSpecs = [
    [-20.5, -28, 26, brickOrange, awnRed],
    [-20.5, -45, 22, brickCream, awnBlue],
    [-20.5, -80, 28, brickOrange, awnRed],
  ];
  for (const [bx, bz, bh, wMat, awnC] of leftSpecs) {
    scene.add(makeBox(13, bh, 15, wMat, [bx, bh * 0.5, bz]));
    scene.add(makeBox(13.5, 0.7, 15.5, trimWhite, [bx, bh + 0.35, bz]));
    scene.add(makeBox(3.8, 1.6, 3.2, roofSlab, [bx - 1.5, bh + 1.45, bz - 1.2]));
    scene.add(makeBox(0.22, 3.4, 12.6, winWarm, [bx + 6.52, 2.1, bz], false, true));
    for (let ai = 0; ai < 6; ai++) {
      const az = bz + 5.2 - ai * 2.08;
      const awn = makeBox(1.7, 0.24, 2.02, ai % 2 === 0 ? awnC : awnWht, [bx + 7.25, 4.15, az]);
      awn.rotation.z = THREE.MathUtils.degToRad(-20);
      scene.add(awn);
    }
    const floors = Math.floor((bh - 5) / 4);
    for (let fl = 0; fl < floors; fl++) {
      const wy = 7.0 + fl * 4.0;
      scene.add(makeBox(0.30, 0.22, 14.6, trimWhite, [bx + 6.56, wy - 1.35, bz], false, true));
      for (let wi = 0; wi < 4; wi++) {
        const wz = bz + 4.8 - wi * 3.2;
        scene.add(makeBox(0.14, 2.22, 1.92, trimWhite, [bx + 6.52, wy, wz], false, true));
        scene.add(makeBox(0.08, 1.92, 1.62, (fl + wi) % 7 === 0 ? winWarm : winDay, [bx + 6.59, wy, wz], false, true));
      }
    }
    const bShadow = createContactShadowMesh(15.5, 17.5, 0.34);
    bShadow.position.set(bx, 0.04, bz);
    scene.add(bShadow);
  }

  scene.add(makeBox(0.45, 3.2, 0.22, darkSteel, [-13.85, 11.5, -32]));
  const signMat = new THREE.MeshBasicMaterial({ map: makeSignTexture('900') });
  scene.add(makeBox(2.4, 4.6, 0.34, signMat, [-12.55, 11.5, -32]));

  const rightSpecs = [
    [20.5, -30, 38],
    [20.5, -48, 30],
    [20.5, -82, 44],
  ];
  rightSpecs.forEach(([bx, bz, bh], ti) => {
    scene.add(makeBox(13, bh, 15, glassTower, [bx, bh * 0.5, bz]));
    scene.add(makeBox(13.4, 0.8, 15.4, darkSteel, [bx, bh + 0.45, bz]));
    scene.add(makeBox(4.4, 2.4, 4.4, roofSlab, [bx + 1.0, bh + 2.1, bz]));
    for (let fy = 5; fy < bh; fy += 4) {
      scene.add(makeBox(13.14, 0.15, 15.14, darkSteel, [bx, fy, bz], false, false));
    }
    for (const vz of [bz - 4.8, bz - 1.6, bz + 1.6, bz + 4.8]) {
      scene.add(makeBox(0.14, bh - 0.8, 0.14, darkSteel, [bx - 6.53, bh * 0.5, vz], false, false));
    }
    for (const wy of [11, 19, 27]) {
      if (wy < bh - 3) {
        const wz = bz + ((ti + wy) % 2 === 0 ? -3.2 : 3.2);
        scene.add(makeBox(0.06, 3.5, 2.9, winWarm, [bx - 6.51, wy, wz], false, false));
      }
    }
    scene.add(makeBox(0.22, 3.4, 12.4, winWarm, [bx - 6.52, 2.1, bz], false, true));
    const bShadow = createContactShadowMesh(15.5, 17.5, 0.34);
    bShadow.position.set(bx, 0.04, bz);
    scene.add(bShadow);
  });

  const brZ = -64;
  scene.add(makeBox(24, 0.55, 3.4, bridgeDeck, [0, 6.8, brZ]));
  scene.add(makeBox(0.85, 6.8, 2.8, bridgeRed, [-11.6, 3.4, brZ]));
  scene.add(makeBox(0.85, 6.8, 2.8, bridgeRed, [11.6, 3.4, brZ]));
  for (const dz of [-1.55, 1.55]) {
    const pts = [];
    const steps = 12;
    for (let i = 0; i <= steps; i++) {
      const t = -1 + 2 * (i / steps);
      const x = t * 11.4;
      const y = 6.9 + 4.8 * (1 - t * t);
      pts.push([x, y]);
      if (i > 0 && i < steps && i % 2 === 0) {
        const h = y - 6.9;
        scene.add(makeBox(0.22, h, 0.22, bridgeRed, [x, 6.9 + h * 0.5, brZ + dz]));
      }
    }
    for (let i = 0; i < steps; i++) {
      const [x0, y0] = pts[i];
      const [x1, y1] = pts[i + 1];
      const len = Math.hypot(x1 - x0, y1 - y0);
      const ang = Math.atan2(y1 - y0, x1 - x0);
      const beam = makeBox(len + 0.14, 0.42, 0.34, bridgeRed, [(x0 + x1) * 0.5, (y0 + y1) * 0.5, brZ + dz]);
      beam.rotation.z = ang;
      scene.add(beam);
    }
  }

  let idx = 0;
  for (let tz = -26; tz >= -174; tz -= 13) {
    if (Math.abs(tz - brZ) < 5) { idx++; continue; }
    scene.add(makeLushTree(-9.6, tz, trunkMat, idx % 3 === 1 ? leafPink : leafGreen));
    scene.add(makeLushTree(9.6, tz, trunkMat, idx % 3 === 2 ? leafPink : leafGreen));
    if (idx % 2 === 0) {
      for (const [sx, x] of [[-1, -8.5], [1, 8.5]]) {
        scene.add(makeBox(0.14, 5.6, 0.14, poleMat, [x, 2.8, tz - 6.5]));
        scene.add(makeBox(1.3, 0.12, 0.12, poleMat, [x - sx * 0.65, 5.45, tz - 6.5]));
        const bulb = makeBox(0.45, 0.16, 0.30, lampGlow, [x - sx * 1.25, 5.32, tz - 6.5], false, false);
        bulb.userData.noOutline = true;
        scene.add(bulb);
      }
    }
    idx++;
  }

  const manifest = await fetchManifest();
  const loader = new GLTFLoader();
  const aptPool = [...(manifest.apartments || []), ...(manifest.industrial || [])].slice(0, 10);
  const skyPool = (manifest.skyscrapers || []).slice(0, 6);
  const carPool = (manifest.cars || []).slice(0, 7);

  const [aptTmpls, skyTmpls, carTmpls] = await Promise.all([
    Promise.all(aptPool.map((u, i) => loadNormalizedGlb(loader, u, 20 + (i % 4) * 5))),
    Promise.all(skyPool.map((u, i) => loadNormalizedGlb(loader, u, 38 + (i % 3) * 10))),
    Promise.all(carPool.map((u) => loadNormalizedGlb(loader, u, 1.65))),
  ]);
  const validApts = aptTmpls.filter(Boolean);
  const validSkys = skyTmpls.filter(Boolean);
  const validCars = carTmpls.filter(Boolean);
  const allBldgs = [...validApts, ...validSkys];

  const rng = mulberry32(42);
  const bldgTints = ['#F5B885', '#8EC5FA', '#F6D585', '#F09E82', '#AED2F0', '#F0D5B2', '#9AD9C8'];

  const placeBldg = (bi, bx, bz, tall) => {
    const pool = (tall && validSkys.length) ? validSkys : allBldgs;
    const tint = bldgTints[bi % bldgTints.length];
    if (pool.length) {
      const inst = pool[bi % pool.length].clone(true);
      convertGlbToToon(inst, tint, 0.35);
      inst.position.set(bx, 0, bz);
      inst.rotation.y = (Math.PI * 0.5) * (bi % 4);
      const sm = 0.90 + rng() * 0.22;
      inst.scale.set(sm, 0.94 + rng() * 0.30, sm);
      scene.add(inst);
    } else {
      const h = (tall ? 38 : 20) + rng() * 12;
      scene.add(makeBox(12, h, 12, makeToonMat(tint), [bx, h * 0.5, bz]));
    }
    const bShadow = createContactShadowMesh(14.5, 14.5, 0.30);
    bShadow.position.set(bx, 0.04, bz);
    scene.add(bShadow);
  };

  let bi = 0;
  for (let rowZ = -98; rowZ >= -212; rowZ -= 19) {
    for (const colX of [-78, -58, -39, -20.5, 20.5, 39, 58, 78]) {
      placeBldg(bi++, colX, rowZ, Math.abs(colX) >= 39 || rowZ <= -115);
    }
  }
  for (const rowZ of [-22, -42, -62, -80]) {
    for (const colX of [-78, -58, -39, 39, 58, 78]) {
      placeBldg(bi++, colX, rowZ, Math.abs(colX) >= 58);
    }
  }

  const carTints = ['#FACC15', '#FFD166', '#FACC15', '#38BDF8', '#EF476F', '#FACC15', '#34D399', '#FB923C'];
  const lanes = [-5.8, -2.0, 2.0, 5.8];
  for (let ci = 0; ci < 34; ci++) {
    const lIdx = ci % 4;
    const lx = lanes[lIdx];
    const cz = -6 - Math.floor(ci / 4) * 15.5 - lIdx * 3.7;
    if (validCars.length) {
      const inst = validCars[ci % validCars.length].clone(true);
      convertGlbToToon(inst, carTints[ci % carTints.length], 0.48);
      inst.position.set(lx, 0.05, cz);
      inst.rotation.y = lIdx < 2 ? Math.PI : 0;
      scene.add(inst);
    } else {
      scene.add(makeBox(1.8, 1.3, 3.6, makeToonMat(carTints[ci % carTints.length]), [lx, 0.7, cz]));
    }
    const cShadow = createContactShadowMesh(2.5, 4.8, 0.42);
    cShadow.position.set(lx, 0.04, cz);
    scene.add(cShadow);
  }

  // Diagonal volumetric golden sun shafts slanting across the avenue
  for (const [sx, sy, sz, rotZ, len, rTop, rBot, op] of [
    [13, 32, -44, -0.46, 36, 2.4, 7.5, 0.14],
    [11, 30, -76, -0.44, 38, 2.8, 8.8, 0.13],
    [6, 34, -108, -0.42, 42, 3.2, 9.6, 0.11],
  ]) {
    const shaft = createVolumetricSunShaft({ length: len, radiusTop: rTop, radiusBot: rBot, colorHex: '#FFD58A', opacity: op });
    shaft.position.set(sx, sy, sz);
    shaft.rotation.z = rotZ;
    shaft.rotation.x = 0.22;
    scene.add(shaft);
  }

  const skyFlare = createSunLensFlareRig(skySunDir, 0.88);
  scene.add(skyFlare.group);

  const camHero = new THREE.PerspectiveCamera(46, 16 / 9, 0.5, 900);
  camHero.position.set(0, 11.5, -2.0);
  camHero.lookAt(0, 11.0, -68.0);

  const camAerial = new THREE.PerspectiveCamera(50, 16 / 9, 0.5, 900);
  camAerial.position.set(0, 62.0, 8.0);
  camAerial.lookAt(0, 12.0, -64.0);

  return {
    scene,
    buildMs: Math.round(performance.now() - t0),
    glbLoaded: { apartments: validApts.length, skyscrapers: validSkys.length, cars: validCars.length },
    views: [
      { id: 'shot_01_skyline_hero', camera: camHero, beforeRender: () => skyFlare.update(camHero, true) },
      { id: 'shot_01_skyline_aerial', camera: camAerial, beforeRender: () => skyFlare.update(camAerial, false) },
    ],
    seekToFrame: (f) => {
      skyDome.userData.updateTime(f / 24.0);
    },
  };
}

/**
 * SHOT 05 + SHOT 07 (Window-Shaped Room Sunrays) + SHOT 08 (Hero Eyebrow-less 'joy' + Sun Rays + Lens Flare):
 * Panels 3, 4, 5, 6, 7, 8 — all using calibrated golden-hour lighting, long wavy Hero hair,
 * purple/dark-blue normal eyes + bold eyebrows, rubber-hose joints, and realistic warm sky.
 */
export async function buildAlleyScene() {
  const t0 = performance.now();
  const scene = new THREE.Scene();
  const outdoorFog = new THREE.Fog('#F0D4B4', 60, 195);
  scene.fog = outdoorFog;

  // Aligned so sun disk + optical flare appear cleanly in BOTH Panel 3 (Alley sky gap) & Panel 8 (Joy close-up)
  const outdoorSunDir = new THREE.Vector3(0.22, 0.20, -0.95).normalize();
  const skyDome = makeRealisticSkyDome({ sunDir: [0.22, 0.20, -0.95], cloudCoverage: 0.48, timeOffset: 24.0 });
  scene.add(skyDome);

  const hemi = new THREE.HemisphereLight('#FFF5E6', '#C8AE98', 0.66);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight('#FFE4BE', 1.65);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.camera.near = 2;
  sun.shadow.camera.far = 90;
  sun.shadow.camera.left = -22;
  sun.shadow.camera.right = 22;
  sun.shadow.camera.top = 24;
  sun.shadow.camera.bottom = -20;
  sun.shadow.bias = -0.0004;
  scene.add(sun);
  scene.add(sun.target);

  const applyShadowBounds = (l, r, t, b, near, far) => {
    sun.shadow.camera.left = l;
    sun.shadow.camera.right = r;
    sun.shadow.camera.top = t;
    sun.shadow.camera.bottom = b;
    sun.shadow.camera.near = near;
    sun.shadow.camera.far = far;
    sun.shadow.camera.updateProjectionMatrix();
  };

  const outdoorFlare = createSunLensFlareRig(outdoorSunDir, 0.90);
  scene.add(outdoorFlare.group);

  const setAlleySun = (focusX, focusZ, camForFlare = null) => {
    scene.fog = outdoorFog;
    hemi.intensity = 0.66;
    sun.intensity = 1.65;
    sun.color.set('#FFE4BE');
    sun.position.set(focusX - 5.2, 22.0, focusZ + 12.0);
    sun.target.position.set(focusX, 0, focusZ);
    sun.target.updateMatrixWorld();
    applyShadowBounds(-22, 22, 24, -20, 2, 90);
    outdoorFlare.update(camForFlare || camAlley, Boolean(camForFlare));
  };

  const setStageSun = (focusX, focusZ) => {
    scene.fog = outdoorFog;
    hemi.intensity = 0.66;
    sun.intensity = 1.65;
    sun.color.set('#FFE4BE');
    sun.position.set(focusX - 11.5, 6.8, focusZ + 10.5);
    sun.target.position.set(focusX, 0.8, focusZ);
    sun.target.updateMatrixWorld();
    applyShadowBounds(-8, 8, 8, -8, 1, 45);
    outdoorFlare.update(camFace, false);
  };

  const rightBrick = makeBrickMat('#E2BC96', '#D4AA82', '#AE8A6E', 5.5, 3.6);
  const leftBrick = makeBrickMat('#C8A99A', '#B69788', '#8C7268', 5.5, 3.6);
  const trimMat = makeToonMat('#EAE0D0');
  const shutterMat = makeToonMat('#1E9C7B');
  const asphaltMat = makeToonMat('#728096');
  const curbMat = makeToonMat('#E4DCD0');
  const boxMat = makeToonMat('#C99667');
  const tapeMat = makeToonMat('#E5D2B6');
  const ironMat = makeToonMat('#5E322C');
  const pipeMat = makeToonMat('#64748B');
  const dumpMat = makeToonMat('#4B6B4F');
  const dumpRibMat = makeToonMat('#3C5740');
  const winDay = makeRecessedWindowMat(false);
  const winWarm = makeRecessedWindowMat(true);
  const acMat = makeToonMat('#E2E6EE');
  const potMat = makeToonMat('#D97742');
  const leafMat = makeToonMat('#4ADE80');

  scene.add(makeBox(90, 0.3, 120, asphaltMat, [0, -0.15, -28], false, true));
  scene.add(makeBox(0.45, 0.12, 16.5, curbMat, [-2.68, 0.05, -2.0], false, true));
  scene.add(makeBox(0.45, 0.12, 16.5, curbMat, [2.68, 0.05, -2.0], false, true));
  scene.add(makeBox(36, 0.12, 1.4, curbMat, [0, 0.05, -10.6], false, true));

  const puddleShape = new THREE.Shape();
  for (let i = 0; i <= 32; i++) {
    const th = (i / 32) * Math.PI * 2;
    const mod = 1.0 + 0.22 * Math.cos(2 * th - 0.5) + 0.14 * Math.sin(3 * th + 0.4);
    const px = 0.56 * mod * Math.cos(th);
    const py = 1.55 * mod * Math.sin(th);
    if (i === 0) puddleShape.moveTo(px, py);
    else puddleShape.lineTo(px, py);
  }
  const puddle = new THREE.Mesh(new THREE.ShapeGeometry(puddleShape), makePuddleMat());
  puddle.rotation.x = -Math.PI * 0.5;
  puddle.rotation.z = THREE.MathUtils.degToRad(8);
  puddle.position.set(-0.92, 0.012, -2.55);
  puddle.userData.noOutline = true;
  scene.add(puddle);

  scene.add(makeBox(1.5, 8.2, 16.0, rightBrick, [3.65, 4.1, -2.0]));
  scene.add(makeBox(0.36, 0.38, 16.2, trimMat, [2.92, 8.1, -2.0]));
  scene.add(makeBox(1.5, 8.2, 16.0, leftBrick, [-3.65, 4.1, -2.0]));
  scene.add(makeBox(0.36, 0.38, 16.2, trimMat, [-2.92, 8.1, -2.0]));

  for (const wz of [-1.2, -5.2, -8.2]) {
    for (const wy of [2.5, 5.1]) {
      for (const [wx, inward] of [[2.90, -1], [-2.90, 1]]) {
        scene.add(makeBox(0.14, 1.66, 1.38, trimMat, [wx, wy, wz], false, true));
        scene.add(makeBox(0.05, 1.40, 1.12, (wy > 4 && wz < -4) ? winWarm : winDay, [wx + inward * 0.075, wy, wz], false, true));
        scene.add(makeBox(0.28, 0.11, 1.56, trimMat, [wx + inward * 0.14, wy - 0.86, wz]));
        for (const sz of [-0.90, 0.90]) {
          scene.add(makeBox(0.06, 1.62, 0.38, shutterMat, [wx + inward * 0.09, wy, wz + sz]));
        }
      }
    }
  }

  const alleyLamp = new THREE.Mesh(new THREE.SphereGeometry(0.13, 12, 10), makeGlowMat('#FFE298', 1.9));
  alleyLamp.position.set(2.74, 3.15, -3.45);
  alleyLamp.userData.noOutline = true;
  scene.add(alleyLamp);
  scene.add(makeBox(0.22, 0.08, 0.12, ironMat, [2.84, 3.26, -3.45], false, false));

  // Diagonal volumetric golden sun shafts cutting down into the alley
  for (const [ax, ay, az, op] of [[1.4, 8.4, -4.8, 0.14], [1.2, 8.8, -8.5, 0.12]]) {
    const sh = createVolumetricSunShaft({ length: 11.5, radiusTop: 0.75, radiusBot: 2.3, colorHex: '#FFD58A', opacity: op });
    sh.position.set(ax, ay, az);
    sh.rotation.z = -0.34;
    sh.rotation.x = 0.16;
    scene.add(sh);
  }

  for (const [px, pz] of [[-2.84, -3.3], [2.84, -6.8]]) {
    const pGeom = new THREE.CylinderGeometry(0.06, 0.06, 8.2, 12);
    const pipe = new THREE.Mesh(pGeom, pipeMat);
    pipe.position.set(px, 4.1, pz);
    pipe.castShadow = true;
    const pOut = new THREE.Mesh(makeOutlineGeometry(pGeom, 0.010), getOutlineMaterial(INK_HEX));
    pOut.castShadow = false;
    pOut.userData.noOutline = true;
    pipe.add(pOut);
    scene.add(pipe);
  }

  for (const fy of [3.85, 6.45]) {
    scene.add(makeBox(0.98, 0.10, 2.5, ironMat, [-2.42, fy, -5.2]));
    scene.add(makeBox(0.06, 0.06, 2.5, ironMat, [-1.95, fy + 0.65, -5.2]));
    for (let pi = 0; pi < 7; pi++) {
      scene.add(makeBox(0.04, 0.65, 0.04, ironMat, [-1.95, fy + 0.32, -4.05 - pi * 0.38], false, false));
    }
  }
  const potG = new THREE.CylinderGeometry(0.16, 0.12, 0.26, 12);
  const pot = new THREE.Mesh(potG, potMat);
  pot.position.set(-2.25, 4.04, -4.35);
  scene.add(pot);
  const bushG = new THREE.SphereGeometry(0.28, 14, 10);
  const bush = new THREE.Mesh(bushG, leafMat);
  bush.position.set(-2.25, 4.36, -4.35);
  const bushOut = new THREE.Mesh(makeOutlineGeometry(bushG, 0.016), getOutlineMaterial(INK_HEX));
  bushOut.castShadow = false;
  bushOut.userData.noOutline = true;
  bush.add(bushOut);
  scene.add(bush);
  const ladder = makeBox(0.07, 3.0, 0.36, ironMat, [-2.12, 5.15, -3.35]);
  ladder.rotation.x = THREE.MathUtils.degToRad(-24);
  scene.add(ladder);

  scene.add(makeBox(0.48, 0.58, 0.86, acMat, [2.64, 3.45, -3.1]));
  scene.add(makeBox(0.04, 0.42, 0.42, ironMat, [2.39, 3.45, -3.1], false, false));

  scene.add(makeBox(0.86, 0.88, 1.48, dumpMat, [-2.12, 0.52, -5.15]));
  for (const rz of [-4.65, -5.15, -5.65]) {
    scene.add(makeBox(0.06, 0.84, 0.12, dumpRibMat, [-1.68, 0.52, rz]));
  }
  scene.add(makeBox(0.94, 0.08, 1.56, dumpRibMat, [-2.12, 0.98, -5.15]));
  const lid = makeBox(0.92, 0.09, 1.54, ironMat, [-2.12, 1.07, -5.15]);
  lid.rotation.z = THREE.MathUtils.degToRad(10);
  scene.add(lid);
  const dShadow = createContactShadowMesh(1.4, 2.1, 0.40);
  dShadow.position.set(-2.05, 0.03, -5.15);
  scene.add(dShadow);

  const flagCols = ['#EF4444', '#FACC15', '#38BDF8', '#4ADE80', '#A855F7', '#FB923C', '#F472B6'];
  [[-4.2, 4.75], [-6.5, 5.25], [-8.8, 5.75]].forEach(([lz, ly], ri) => {
    scene.add(makeBox(5.8, 0.025, 0.025, ironMat, [0, ly, lz], false, false));
    for (let fi = 0; fi < 5; fi++) {
      const fx = -1.8 + fi * 0.90;
      const sag = -0.24 * (1 - ((fx / 2.2) ** 2));
      const gy = ly - 0.34 + sag;
      const fMat = makeToonMat(flagCols[(fi + ri * 2) % flagCols.length]);
      if ((fi + ri) % 2 === 0) {
        scene.add(makeBox(0.44, 0.56, 0.035, fMat, [fx, gy, lz], false, false));
        const sl = makeBox(0.20, 0.22, 0.035, fMat, [fx - 0.28, gy + 0.14, lz], false, false);
        sl.rotation.z = THREE.MathUtils.degToRad(24);
        const sr = makeBox(0.20, 0.22, 0.035, fMat, [fx + 0.28, gy + 0.14, lz], false, false);
        sr.rotation.z = THREE.MathUtils.degToRad(-24);
        scene.add(sl, sr);
      } else {
        scene.add(makeBox(0.42, 0.20, 0.035, fMat, [fx, gy + 0.18, lz], false, false));
        scene.add(makeBox(0.17, 0.44, 0.035, fMat, [fx - 0.11, gy - 0.10, lz], false, false));
        scene.add(makeBox(0.17, 0.44, 0.035, fMat, [fx + 0.11, gy - 0.10, lz], false, false));
      }
    }
  });

  for (const [loc, dims, ry] of [
    [[2.28, 0.26, -1.55], [0.58, 0.52, 0.52], -8],
    [[2.25, 0.71, -1.60], [0.46, 0.38, 0.44], 10],
  ]) {
    const bx = makeBox(dims[0], dims[1], dims[2], boxMat, loc);
    bx.rotation.y = THREE.MathUtils.degToRad(ry);
    const tp = makeBox(dims[0] * 0.94, 0.012, dims[2] * 0.20, tapeMat, [loc[0], loc[1] + dims[1] * 0.505, loc[2]], false, false);
    tp.rotation.y = THREE.MathUtils.degToRad(ry);
    scene.add(bx, tp);
  }

  const manifest = await fetchManifest();
  const loader = new GLTFLoader();
  const skyPool = [...(manifest.skyscrapers || []), ...(manifest.apartments || [])].slice(0, 6);
  const skyTmpls = (await Promise.all(skyPool.map((u, i) => loadNormalizedGlb(loader, u, 28 + (i % 3) * 10)))).filter(Boolean);

  const skyPlacements = [
    [-19.5, -34, '#F6C596', 1.0], [19.5, -34, '#9AC7F5', 1.0],
    [-18.5, -54, '#F5D88E', 1.15], [18.5, -54, '#F2A68D', 1.15],
    [-20.0, -76, '#B9D4EA', 1.30], [20.0, -76, '#EED8BE', 1.30],
  ];
  skyPlacements.forEach(([bx, bz, tint, sm], i) => {
    if (skyTmpls.length) {
      const inst = skyTmpls[i % skyTmpls.length].clone(true);
      convertGlbToToon(inst, tint, 0.35);
      inst.position.set(bx, 0, bz);
      inst.rotation.y = (Math.PI * 0.5) * (i % 4);
      inst.scale.setScalar(sm);
      scene.add(inst);
    } else {
      scene.add(makeBox(8, 30 * sm, 8, makeToonMat(tint), [bx, 15 * sm, bz]));
    }
  });

  const logoMat = await loadLogoDecalMaterial('/assets/kei_logo.png');

  // HERO: Long wavy flow hair (from photo) + purple/dark-blue normal eyes + bold eyebrows + white skin + rubber-hose limbs
  const heroOpts = {
    height: 1.28,
    shirtHex: '#565E6C',
    pantsHex: '#324B74',
    hairHex: '#181620',
    skinHex: '#FFFFFF',
    shoeHex: '#2D3440',
    hairStyle: 'hero_long_wavy',
    expression: 'confident',
    hasHoodie: true,
    hasRedBracelet: true,
    logoMat,
    inkHex: INK_HEX,
  };

  const hero = createCharacter(heroOpts);
  hero.root.position.set(0.45, 0, -1.15);
  hero.root.rotation.y = THREE.MathUtils.degToRad(160);
  hero.pivots.hip.position.y -= 0.020;
  hero.pivots.hip.rotation.x = THREE.MathUtils.degToRad(8);
  hero.pivots.head.rotation.set(THREE.MathUtils.degToRad(-6), THREE.MathUtils.degToRad(14), 0);
  hero.setArmPose('l', { swingX: -0.45, swingZ: 0.34, bend: 0.85, bendOut: 0.35 });
  hero.setArmPose('r', { swingX: 0.32, swingZ: -0.34, bend: 0.78, bendOut: 0.35 });
  hero.setLegPose('l', { swingX: -0.32, bend: 0.34 });
  hero.setLegPose('r', { swingX: 0.28, bend: 0.30 });
  scene.add(hero.root);

  const heroBadge = createLevelBadge('900', 0.36);
  heroBadge.position.set(0.45, 1.58, -1.15);
  scene.add(heroBadge);

  // 42-fan surging crowd — purple/dark-blue normal eyes, bold eyebrows, beards, varied hair & rubber-hose limbs
  const rng = mulberry32(505);
  const shirtPalette = ['#EF4444', '#3B82F6', '#F59E0B', '#14B8A6', '#8B5CF6', '#F97316', '#EC4899', '#22C55E', '#6366F1', '#EAB308', '#0EA5E9'];
  const pantsPalette = ['#2E4A7D', '#334155', '#3F3F46', '#1E3A5F', '#475569'];
  const hairPalette = ['#4A2E1B', '#2A1D1B', '#6B3E26', '#8C5228', '#3B2820', '#232430', '#9A441A', '#5C3A21', '#B07D48', '#374151'];
  const shoePalette = ['#334155', '#2563EB', '#D97706', '#0D9488', '#E11D48', '#6D28D9'];
  const exprCycle = ['sad', 'confident', 'happy', 'cheer', 'confident', 'shock'];
  const staggeredLevels = { 1: '31', 4: '72', 7: '45', 10: '18' };

  const rows = [
    [-5.7, [-0.85, 0.05, 0.95, 1.80]],
    [-6.6, [-1.85, -1.05, -0.25, 0.55, 1.35, 2.05]],
    [-7.6, [-2.15, -1.35, -0.55, 0.25, 1.05, 1.85]],
    [-8.7, [-2.00, -1.20, -0.40, 0.40, 1.20, 2.00]],
    [-9.9, [-2.20, -1.40, -0.60, 0.20, 1.00, 1.80, 2.35]],
    [-11.2, [-2.05, -1.25, -0.45, 0.35, 1.15, 1.95]],
    [-12.6, [-2.10, -1.30, -0.50, 0.30, 1.10, 1.90, 2.40]],
  ];

  const crowd = [];
  let idx = 0;
  for (const [rz, xs] of rows) {
    for (const bx of xs) {
      const px = bx + (rng() * 0.28 - 0.14);
      const pz = rz + (rng() * 0.36 - 0.18);
      const h = 1.16 + rng() * 0.16;
      const hStyle = CROWD_HAIR_STYLES[idx % CROWD_HAIR_STYLES.length];
      const hColor = hStyle === 'elder_tufts' ? '#B8C0CC' : hairPalette[(idx * 3) % hairPalette.length];
      const canBeard = BEARD_ALLOWED.has(hStyle);
      const hasFullBeard = idx === 0 || (canBeard && (hStyle === 'elder_tufts' || idx % 5 === 0));
      const fan = createCharacter({
        height: h,
        shirtHex: shirtPalette[idx % shirtPalette.length],
        pantsHex: pantsPalette[idx % pantsPalette.length],
        hairHex: hColor,
        shoeHex: shoePalette[idx % shoePalette.length],
        hairStyle: hStyle,
        expression: exprCycle[idx % exprCycle.length],
        hasHoodie: idx % 2 === 0,
        hasFullBeard,
        hasGlasses: idx % 5 === 2 || hStyle === 'elder_tufts',
        squareGlasses: idx % 10 === 7,
        levelText: staggeredLevels[idx] || '',
        hairVar: rng() * 2 - 1,
      });
      fan.root.position.set(px, 0, pz);
      fan.root.rotation.y = THREE.MathUtils.degToRad(rng() * 32 - 16);
      fan.pivots.hip.rotation.x = THREE.MathUtils.degToRad(7 + rng() * 6);

      const armL = THREE.MathUtils.degToRad(-(110 + rng() * 42));
      const armR = THREE.MathUtils.degToRad(-(90 + rng() * 55));
      const stride = THREE.MathUtils.degToRad(rng() * 52 - 26);

      fan.setArmPose('l', { swingX: armL, swingZ: 0.36, bend: 0.58, bendOut: 0.35 });
      fan.setArmPose('r', { swingX: armR, swingZ: -0.36, bend: 0.58, bendOut: 0.35 });
      fan.setLegPose('l', { swingX: stride, bend: Math.max(0.14, -stride * 0.85) });
      fan.setLegPose('r', { swingX: -stride, bend: Math.max(0.14, stride * 0.85) });

      fan.baseArmL = armL;
      fan.baseArmR = armR;
      fan.baseStride = stride;
      fan.phase = rng() * Math.PI * 2;
      scene.add(fan.root);
      crowd.push(fan);
      idx++;
    }
  }

  // Dedicated Turnaround Stage at X = +48 (Panels 4 & 5: Hero Normal Look + Long Wavy Hair)
  const sx = 48.0;
  const stageFloorMat = makeToonMat('#D2CEC8');
  const stageWallMat = makeBrickMat('#DFBC96', '#D0AA82', '#AC896E', 3.5, 2.2);
  scene.add(makeBox(8, 0.2, 8, stageFloorMat, [sx, -0.1, 0], false, true));
  scene.add(makeBox(8, 4.4, 0.3, stageWallMat, [sx, 2.2, -2.4], false, true));

  const heroFront = createCharacter(heroOpts);
  heroFront.root.position.set(sx, 0, 0);
  heroFront.root.rotation.y = THREE.MathUtils.degToRad(-18);
  heroFront.pivots.head.rotation.y = THREE.MathUtils.degToRad(10);
  heroFront.setArmPose('l', { swingX: -0.25, swingZ: 0.30, bend: 0.78, bendOut: 0.35 });
  heroFront.setArmPose('r', { swingX: -0.45, swingZ: -0.34, bend: 0.96, bendOut: 0.35 });
  heroFront.setLegPose('l', { swingX: -0.16, swingZ: 0.05, bend: 0.24 });
  heroFront.setLegPose('r', { swingX: 0.18, swingZ: -0.05, bend: 0.26 });
  scene.add(heroFront.root);

  // =========================================================================
  // PANEL 7 STAGE (X = -48): REAL 3D CUTOUT 2x2 WINDOW ROOM + WINDOW-SHAPED SUNRAYS
  // =========================================================================
  const rx = -48.0;
  const roomWallMat = makeToonMat('#C4AF94');
  const roomFloorMat = makeToonMat('#7D6E62');
  const roomTrimMat = makeToonMat('#5A4638');
  const roomCeilMat = makeToonMat('#9E8D78');

  // Floor, ceiling, back wall & right wall (front side open behind camera)
  scene.add(makeBox(6.8, 0.24, 6.4, roomFloorMat, [rx, -0.12, 0.2], false, true));
  scene.add(makeBox(6.8, 0.24, 6.4, roomCeilMat, [rx, 4.12, 0.2], true, true));
  scene.add(makeBox(6.8, 4.2, 0.30, roomWallMat, [rx, 2.0, -2.75], true, true));
  scene.add(makeBox(0.30, 4.2, 6.4, roomWallMat, [rx + 3.25, 2.0, 0.2], true, true));
  scene.add(makeBox(6.6, 0.18, 0.06, roomTrimMat, [rx, 0.09, -2.58], false, true)); // baseboard

  // Left wall (x = rx - 3.2) with REAL 3D cutout window opening: y in [1.00, 3.10], z in [-0.65, +1.15]
  const wx = rx - 3.20;
  scene.add(makeBox(0.28, 1.00, 6.4, roomWallMat, [wx, 0.50, 0.2], true, true));       // bottom wall under window
  scene.add(makeBox(0.28, 0.90, 6.4, roomWallMat, [wx, 3.55, 0.2], true, true));       // top wall above window
  scene.add(makeBox(0.28, 2.10, 2.35, roomWallMat, [wx, 2.05, -1.825], true, true));   // back side of window
  scene.add(makeBox(0.28, 2.10, 2.25, roomWallMat, [wx, 2.05, 2.275], true, true));    // front side of window

  // Solid 3D window frame & 2x2 crossbar mullions (cast crisp real window-pane shadows onto back wall!)
  scene.add(makeBox(0.34, 0.10, 1.92, roomTrimMat, [wx, 1.00, 0.25], true, true));     // sill
  scene.add(makeBox(0.34, 0.10, 1.92, roomTrimMat, [wx, 3.10, 0.25], true, true));     // header
  scene.add(makeBox(0.34, 2.10, 0.10, roomTrimMat, [wx, 2.05, -0.65], true, true));    // back jamb
  scene.add(makeBox(0.34, 2.10, 0.10, roomTrimMat, [wx, 2.05, 1.15], true, true));     // front jamb
  scene.add(makeBox(0.26, 2.10, 0.10, roomTrimMat, [wx, 2.05, 0.25], true, true));     // center VERTICAL mullion
  scene.add(makeBox(0.26, 0.10, 1.80, roomTrimMat, [wx, 2.05, 0.25], true, true));     // center HORIZONTAL transom

  // Warm sunlit sky glow panel outside the window (triggers soft golden window bloom)
  const extGlow = makeBox(0.06, 2.35, 2.05, makeGlowMat('#FFE2A0', 1.85), [wx - 0.34, 2.05, 0.25], false, false);
  extGlow.userData.noOutline = true;
  scene.add(extGlow);

  // Exact ray direction from window center (wx, 2.05, 0.25) to back-wall target (rx + 0.15, 1.35, -2.60)
  const roomRayDir = new THREE.Vector3(3.35, -0.70, -2.85).normalize();
  const paneRight = new THREE.Vector3(0, 0, 1);
  const paneUp = new THREE.Vector3(0, 1, 0);

  // 4 extruded rectangular volumetric air shafts matching each of the 4 window panes strictly along roomRayDir
  for (const pz of [-0.19, 0.69]) {
    for (const py of [1.54, 2.56]) {
      const prism = createWindowBeamPrism({
        paneCenter: new THREE.Vector3(wx + 0.14, py, pz),
        paneRight,
        paneUp,
        width: 0.78,
        height: 0.92,
        rayDir: roomRayDir,
        length: 4.35,
        colorHex: '#FFD27D',
        opacity: 0.11,
      });
      scene.add(prism);
    }
  }

  // Hero standing cleanly inside the golden window patch against the back wall (matching user's golden-hour room photos)
  const heroRoom = createCharacter({ ...heroOpts, expression: 'confident' });
  heroRoom.root.position.set(rx + 0.05, 0, -2.05);
  heroRoom.root.rotation.y = THREE.MathUtils.degToRad(-24);
  heroRoom.pivots.head.rotation.y = THREE.MathUtils.degToRad(16);
  heroRoom.setArmPose('l', { swingX: -0.18, swingZ: 0.22, bend: 0.62, bendOut: 0.25 });
  heroRoom.setArmPose('r', { swingX: -0.30, swingZ: -0.24, bend: 0.74, bendOut: 0.25 });
  heroRoom.setLegPose('l', { swingX: -0.10, swingZ: 0.04, bend: 0.16 });
  heroRoom.setLegPose('r', { swingX: 0.12, swingZ: -0.04, bend: 0.18 });
  scene.add(heroRoom.root);

  const setRoomSun = () => {
    scene.fog = null; // keep indoor golden shadow contrast rich & clean
    hemi.intensity = 0.24;
    sun.intensity = 2.45;
    sun.color.set('#FFD288');
    sun.position.set(
      wx - roomRayDir.x * 14.0,
      2.05 - roomRayDir.y * 14.0,
      0.25 - roomRayDir.z * 14.0,
    );
    sun.target.position.set(rx + 0.15, 1.35, -2.60);
    sun.target.updateMatrixWorld();
    applyShadowBounds(-5.5, 5.5, 5.5, -5.5, 2, 34);
    outdoorFlare.update(camRoom, false);
  };

  // =========================================================================
  // PANEL 8 STAGE (X = +96): HERO EYEBROW-LESS 'JOY' EXPRESSION + SUN RAYS + LENS FLARE
  // =========================================================================
  const jx = 96.0;
  scene.add(makeBox(10, 0.24, 10, makeToonMat('#C8C0B4'), [jx, -0.12, 0], false, true));
  scene.add(makeBox(10, 0.78, 0.34, makeBrickMat('#DFBC96', '#D0AA82', '#AC896E', 4.5, 0.6), [jx, 0.39, -1.9], true, true));
  scene.add(makeBox(10.2, 0.10, 0.42, trimMat, [jx, 0.82, -1.9], true, true));

  const heroJoy = createCharacter({
    ...heroOpts,
    expression: 'joy', // Eyebrow-less huge glossy dual-highlight wonder/joy eyes + delighted open smile!
  });
  heroJoy.root.position.set(jx - 0.34, 0, 0.0);
  heroJoy.root.rotation.y = THREE.MathUtils.degToRad(16);
  heroJoy.pivots.head.rotation.set(THREE.MathUtils.degToRad(-4), THREE.MathUtils.degToRad(-6), THREE.MathUtils.degToRad(4));
  heroJoy.setArmPose('l', { swingX: -1.15, swingZ: 0.48, bend: 0.92, bendOut: 0.42 });
  heroJoy.setArmPose('r', { swingX: -0.95, swingZ: -0.44, bend: 0.88, bendOut: 0.42 });
  heroJoy.setLegPose('l', { swingX: -0.12, swingZ: 0.05, bend: 0.20 });
  heroJoy.setLegPose('r', { swingX: 0.14, swingZ: -0.05, bend: 0.22 });
  scene.add(heroJoy.root);

  // Diagonal golden volumetric sun shafts streaming from upper-right sky past Hero
  for (const [ox, oy, oz, op] of [[1.35, 3.2, -1.6, 0.15], [0.65, 3.4, -2.2, 0.13]]) {
    const sh = createVolumetricSunShaft({ length: 6.2, radiusTop: 0.38, radiusBot: 1.25, colorHex: '#FFD58A', opacity: op });
    sh.position.set(jx + ox, oy, oz);
    sh.rotation.z = -0.46;
    sh.rotation.x = 0.20;
    scene.add(sh);
  }

  const setJoySun = () => {
    scene.fog = outdoorFog;
    hemi.intensity = 0.66;
    sun.intensity = 1.65;
    sun.color.set('#FFE4BE');
    sun.position.set(jx + 6.5, 6.2, -10.5);
    sun.target.position.set(jx - 0.34, 0.85, 0);
    sun.target.updateMatrixWorld();
    applyShadowBounds(-8, 8, 8, -8, 1, 45);
    outdoorFlare.update(camJoy, true);
  };

  // Cameras for Panels 3–8
  const camAlley = new THREE.PerspectiveCamera(46, 16 / 9, 0.1, 450);
  camAlley.position.set(-0.16, 0.90, 1.68);
  camAlley.lookAt(0.12, 1.72, -10.2);

  const camFace = new THREE.PerspectiveCamera(28, 16 / 9, 0.1, 100);
  camFace.position.set(sx - 0.26, 1.04, 2.08);
  camFace.lookAt(sx, 0.98, 0);

  const camFull = new THREE.PerspectiveCamera(32, 16 / 9, 0.1, 100);
  camFull.position.set(sx - 0.52, 0.78, 3.48);
  camFull.lookAt(sx, 0.70, 0);

  const camCrowd = new THREE.PerspectiveCamera(35, 16 / 9, 0.1, 200);
  camCrowd.position.set(0.10, 1.12, -3.25);
  camCrowd.lookAt(0.15, 0.94, -7.2);

  // Verified trigonometry: frames BOTH the glowing 2x2 window + 4 beams on left AND crisp 4-pane light patch + Hero on right-center
  const camRoom = new THREE.PerspectiveCamera(48, 16 / 9, 0.1, 100);
  camRoom.position.set(rx + 2.45, 1.55, 2.45);
  camRoom.lookAt(rx - 0.85, 1.32, -1.65);

  // Verified trigonometry: Hero eyebrow-less 'joy' portrait on left-center, golden sun + lens flare + shafts at upper-right
  const camJoy = new THREE.PerspectiveCamera(34, 16 / 9, 0.1, 450);
  camJoy.position.set(jx + 0.10, 1.02, 2.05);
  camJoy.lookAt(jx - 0.15, 1.05, 0.0);

  const seekToFrame = (f) => {
    const t = f / 24.0;
    skyDome.userData.updateTime(t);
    hero.pivots.hip.position.y = 0.470 + Math.sin(t * 4.0) * 0.014;
    hero.pivots.head.rotation.z = Math.sin(t * 2.5) * 0.035;
    for (let i = 0; i < crowd.length; i++) {
      const fan = crowd[i];
      const wave = Math.sin(t * 8.0 + fan.phase);
      fan.root.position.y = Math.max(0, wave) * 0.055;
      fan.setArmPose('l', { swingX: fan.baseArmL + wave * 0.24, swingZ: 0.36, bend: 0.58 + wave * 0.15, bendOut: 0.35 });
      fan.setArmPose('r', { swingX: fan.baseArmR - wave * 0.24, swingZ: -0.36, bend: 0.58 - wave * 0.15, bendOut: 0.35 });
    }
    camAlley.position.z = 1.68 - (f / 120.0) * 0.28;
    camAlley.lookAt(0.12, 1.72, -10.2);
  };

  return {
    scene,
    buildMs: Math.round(performance.now() - t0),
    glbLoaded: { skyscrapers: skyTmpls.length, crowdCount: crowd.length },
    views: [
      { id: 'shot_05_alley_hero', camera: camAlley, beforeRender: () => setAlleySun(0, -4, camAlley) },
      { id: 'shot_05_hero_face', camera: camFace, beforeRender: () => setStageSun(sx, 0) },
      { id: 'shot_05_hero_full', camera: camFull, beforeRender: () => setStageSun(sx, 0) },
      { id: 'shot_05_crowd_closeup', camera: camCrowd, beforeRender: () => setAlleySun(0, -6, null) },
      { id: 'shot_07_room_sunrays', camera: camRoom, beforeRender: setRoomSun },
      { id: 'shot_08_hero_joy_lensflare', camera: camJoy, beforeRender: setJoySun },
    ],
    seekToFrame,
  };
}
