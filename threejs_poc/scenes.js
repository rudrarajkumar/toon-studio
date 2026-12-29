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
  makePlasterWallMat,
  makePuddleMat,
  makeRealisticSkyDome,
  makeRecessedWindowMat,
  makeRugMat,
  makeSidewalkTileMat,
  makeToonMat,
  makeWoodFloorMat,
} from './toon_materials.js';
import {
  CROWD_HAIR_STYLES,
  createCharacter,
} from './character_rig.js';

const BEARD_ALLOWED = new Set(['spiky_quiff', 'classic_side_part', 'swept_side_wave', 'curly_afro', 'elder_waves', 'textured_crop', 'pompadour_part']);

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

async function loadNormalizedGlb(loader, url, target = 1.0, mode = 'height') {
  try {
    const gltf = await loader.loadAsync(url);
    const model = gltf.scene;
    model.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(model);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);

    const maxHoriz = Math.max(size.x, size.z, 1e-4);
    if (size.y < 1e-4 && maxHoriz < 1e-3) return null;

    const scale = mode === 'length'
      ? target / maxHoriz
      : (size.y > 1e-4 ? target / size.y : 1.0);

    const anchor = new THREE.Group();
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
    if (!res.ok) return { apartments: [], skyscrapers: [], industrial: [], cars: [], furniture: [] };
    const data = await res.json();
    if (!Array.isArray(data.furniture)) data.furniture = [];
    return data;
  } catch {
    return { apartments: [], skyscrapers: [], industrial: [], cars: [], furniture: [] };
  }
}

function findFurnitureUrl(furnitureList, keywords, exclude = []) {
  const lowered = furnitureList.map((u) => ({
    url: u,
    base: decodeURIComponent(u.split('/').pop() || '').toLowerCase().replace(/\.(glb|gltf)$/, ''),
    full: u.toLowerCase(),
  }));
  const ordered = [
    ...lowered.filter((x) => x.full.includes('kaykit')),
    ...lowered.filter((x) => !x.full.includes('kaykit')),
  ];
  for (const kw of keywords) {
    const k = kw.toLowerCase();
    const hit = ordered.find((x) => x.base.includes(k) && !exclude.some((ex) => x.base.includes(ex)));
    if (hit) return hit.url;
  }
  return null;
}

function makeWallPosterTexture() {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 320;
  const ctx = c.getContext('2d');
  // Warm golden minimalist sunset art print
  const g = ctx.createLinearGradient(0, 0, 0, 320);
  g.addColorStop(0.0, '#F5B57A');
  g.addColorStop(0.55, '#F9DC9E');
  g.addColorStop(1.0, '#D98E62');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 320);
  ctx.fillStyle = '#FFF6D8';
  ctx.beginPath();
  ctx.arc(128, 136, 46, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = '#8F5B48';
  ctx.beginPath();
  ctx.moveTo(0, 232);
  ctx.quadraticCurveTo(86, 178, 168, 224);
  ctx.quadraticCurveTo(220, 198, 256, 214);
  ctx.lineTo(256, 320);
  ctx.lineTo(0, 320);
  ctx.closePath();
  ctx.fill();
  ctx.fillStyle = '#5E3D34';
  ctx.beginPath();
  ctx.moveTo(0, 268);
  ctx.quadraticCurveTo(100, 236, 256, 262);
  ctx.lineTo(256, 320);
  ctx.lineTo(0, 320);
  ctx.closePath();
  ctx.fill();
  // Crisp cream inner mat border
  ctx.strokeStyle = '#F4ECDF';
  ctx.lineWidth = 18;
  ctx.strokeRect(9, 9, 238, 302);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

let _treePuffGeomCache = null;
let _treePuffOutCache = null;

/**
 * Mature urban boulevard tree (~7.5 m tall) with slimmer horizontal canopy (canopyXZScale = 0.78)
 * so storefront awnings, vertical signs, and the red overpass bridge remain clear.
 */
function makeLushTree(x, z, trunkMat, leafMat, scale = 1.0, canopyXZScale = 0.78) {
  const g = new THREE.Group();
  const trunkGeom = new THREE.CylinderGeometry(0.20, 0.27, 3.85, 12);
  const trunk = new THREE.Mesh(trunkGeom, trunkMat);
  trunk.position.set(0, 1.925, 0);
  trunk.castShadow = true;
  trunk.receiveShadow = true;
  const trunkOut = new THREE.Mesh(makeOutlineGeometry(trunkGeom, 0.036), getOutlineMaterial(INK_HEX));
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
    [0.0, 5.55, 0.0, 2.25],
    [1.06, 4.95, -0.56, 1.56],
    [-1.04, 5.02, 0.48, 1.60],
    [0.30, 4.78, 0.90, 1.44],
    [-0.42, 5.10, -0.88, 1.50],
  ];
  for (const [ox, oy, oz, rad] of puffs) {
    const lf = new THREE.Mesh(_treePuffGeomCache, leafMat);
    lf.position.set(ox * canopyXZScale, oy, oz * canopyXZScale);
    lf.scale.set(rad * 1.04 * canopyXZScale, rad * 0.86, rad * 1.04 * canopyXZScale);
    lf.castShadow = true;
    lf.receiveShadow = true;
    const out = new THREE.Mesh(_treePuffOutCache, outlineMat);
    out.castShadow = false;
    out.receiveShadow = false;
    out.userData.noOutline = true;
    lf.add(out);
    g.add(lf);
  }
  const shadow = createContactShadowMesh(3.8, 3.8, 0.28);
  shadow.position.set(0, 0.04, 0);
  g.add(shadow);
  g.position.set(x, 0, z);
  g.scale.setScalar(scale);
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
 * SHOT 01: Real-Scale Golden-Hour Coastal Metropolis Avenue + Aerial Dive (Panels 1 & 2).
 */
export async function buildSkylineScene() {
  const t0 = performance.now();
  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog('#F0D4B4', 78, 255);
  const skySunDir = new THREE.Vector3(0.32, 0.24, -0.92).normalize();
  const skyDome = makeRealisticSkyDome({ sunDir: [0.32, 0.24, -0.92], cloudCoverage: 0.48, timeOffset: 10.0 });
  scene.add(skyDome);

  const hemi = new THREE.HemisphereLight('#FFF5E6', '#D8C2AE', 0.76);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight('#FFE4BE', 1.65);
  sun.position.set(52, 62, 42);
  sun.target.position.set(0, 0, -56);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.camera.near = 10;
  sun.shadow.camera.far = 310;
  sun.shadow.camera.left = -85;
  sun.shadow.camera.right = 85;
  sun.shadow.camera.top = 95;
  sun.shadow.camera.bottom = -85;
  sun.shadow.bias = -0.0005;
  scene.add(sun);
  scene.add(sun.target);

  const groundMat = makeToonMat('#B5B8C2');
  const roadMat = makeToonMat('#5D6778');
  const walkMat = makeSidewalkTileMat(2, 64);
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

  scene.add(makeBox(340, 0.5, 280, groundMat, [0, -0.35, -95], false, true));
  scene.add(makeBox(760, 0.4, 320, oceanMat, [0, -0.55, -365], false, false));
  for (const [hx, hz, sx, sy] of [[-145, -470, 175, 24], [20, -495, 210, 30], [175, -475, 185, 22]]) {
    const hill = new THREE.Mesh(new THREE.SphereGeometry(1, 18, 12), hillMat);
    hill.position.set(hx, -5, hz);
    hill.scale.set(sx, sy, 68);
    scene.add(hill);
  }

  scene.add(makeBox(12.8, 0.2, 260, roadMat, [0, -0.05, -95], false, true));
  scene.add(makeBox(130, 0.2, 10.0, roadMat, [0, -0.04, -12], false, true));
  scene.add(makeBox(3.8, 0.24, 210, walkMat, [-8.3, 0.08, -105], false, true));
  scene.add(makeBox(3.8, 0.24, 210, walkMat, [8.3, 0.08, -105], false, true));

  for (let dz = 10; dz >= -205; dz -= 9) {
    if (dz <= -6 && dz >= -18) continue;
    scene.add(makeBox(0.18, 0.025, 3.2, stripeMat, [0, 0.065, dz], false, false));
    scene.add(makeBox(0.13, 0.025, 2.5, stripeMat, [-3.2, 0.065, dz], false, false));
    scene.add(makeBox(0.13, 0.025, 2.5, stripeMat, [3.2, 0.065, dz], false, false));
  }
  for (const cx of [-4.8, -2.88, -0.96, 0.96, 2.88, 4.8]) {
    scene.add(makeBox(0.75, 0.025, 3.0, stripeMat, [cx, 0.065, -19.2], false, false));
  }

  const leftSpecs = [
    [-16.7, -27, 16.2, brickOrange, awnRed],
    [-16.7, -43, 13.1, brickCream, awnBlue],
    [-16.7, -75, 19.3, brickOrange, awnRed],
  ];
  for (const [bx, bz, bh, wMat, awnC] of leftSpecs) {
    scene.add(makeBox(13, bh, 14.5, wMat, [bx, bh * 0.5, bz]));
    scene.add(makeBox(13.4, 0.55, 14.9, trimWhite, [bx, bh + 0.28, bz]));
    scene.add(makeBox(3.4, 1.4, 2.8, roofSlab, [bx - 1.2, bh + 1.25, bz - 1.0]));
    scene.add(makeBox(0.20, 2.9, 12.0, winWarm, [bx + 6.52, 1.75, bz], false, true));
    for (let ai = 0; ai < 6; ai++) {
      const az = bz + 5.0 - ai * 2.0;
      const awn = makeBox(1.55, 0.20, 1.94, ai % 2 === 0 ? awnC : awnWht, [bx + 7.22, 3.45, az]);
      awn.rotation.z = THREE.MathUtils.degToRad(-20);
      scene.add(awn);
    }
    const floors = Math.round((bh - 3.8) / 3.1);
    for (let fl = 0; fl < floors; fl++) {
      const wy = 5.35 + fl * 3.1;
      scene.add(makeBox(0.26, 0.16, 14.2, trimWhite, [bx + 6.56, wy - 0.90, bz], false, true));
      for (let wi = 0; wi < 4; wi++) {
        const wz = bz + 4.5 - wi * 3.0;
        scene.add(makeBox(0.14, 1.65, 1.45, trimWhite, [bx + 6.52, wy, wz], false, true));
        scene.add(makeBox(0.08, 1.42, 1.24, (fl + wi) % 7 === 0 ? winWarm : winDay, [bx + 6.59, wy, wz], false, true));
      }
    }
    const bShadow = createContactShadowMesh(15.0, 16.5, 0.32);
    bShadow.position.set(bx, 0.04, bz);
    scene.add(bShadow);
  }

  scene.add(makeBox(0.35, 2.1, 0.18, darkSteel, [-10.05, 6.8, -30]));
  const signMat = new THREE.MeshBasicMaterial({ map: makeSignTexture('900') });
  scene.add(makeBox(1.45, 2.9, 0.28, signMat, [-9.25, 6.8, -30]));

  const rightSpecs = [
    [16.7, -28, 22.4],
    [16.7, -45, 19.2],
    [16.7, -76, 28.8],
  ];
  rightSpecs.forEach(([bx, bz, bh], ti) => {
    scene.add(makeBox(13, bh, 14.5, glassTower, [bx, bh * 0.5, bz]));
    scene.add(makeBox(13.3, 0.65, 14.9, darkSteel, [bx, bh + 0.33, bz]));
    scene.add(makeBox(4.0, 1.8, 3.8, roofSlab, [bx + 1.0, bh + 1.55, bz]));
    for (let fy = 4.0; fy < bh; fy += 3.2) {
      scene.add(makeBox(13.12, 0.13, 14.62, darkSteel, [bx, fy, bz], false, false));
    }
    for (const vz of [bz - 4.5, bz - 1.5, bz + 1.5, bz + 4.5]) {
      scene.add(makeBox(0.12, bh - 0.6, 0.12, darkSteel, [bx - 6.53, bh * 0.5, vz], false, false));
    }
    for (const wy of [8.8, 15.2, 21.6]) {
      if (wy < bh - 2.4) {
        const wz = bz + ((ti + Math.round(wy)) % 2 === 0 ? -3.0 : 3.0);
        scene.add(makeBox(0.06, 2.75, 2.6, winWarm, [bx - 6.51, wy, wz], false, false));
      }
    }
    scene.add(makeBox(0.20, 3.0, 11.8, winWarm, [bx - 6.52, 1.8, bz], false, true));
    const bShadow = createContactShadowMesh(15.0, 16.5, 0.32);
    bShadow.position.set(bx, 0.04, bz);
    scene.add(bShadow);
  });

  const brZ = -58;
  scene.add(makeBox(16.0, 0.45, 2.8, bridgeDeck, [0, 5.4, brZ]));
  scene.add(makeBox(0.65, 5.4, 2.4, bridgeRed, [-7.5, 2.7, brZ]));
  scene.add(makeBox(0.65, 5.4, 2.4, bridgeRed, [7.5, 2.7, brZ]));
  for (const dz of [-1.28, 1.28]) {
    const pts = [];
    const steps = 12;
    for (let i = 0; i <= steps; i++) {
      const t = -1 + 2 * (i / steps);
      const x = t * 7.4;
      const y = 5.5 + 3.6 * (1 - t * t);
      pts.push([x, y]);
      if (i > 0 && i < steps && i % 2 === 0) {
        const h = y - 5.5;
        scene.add(makeBox(0.18, h, 0.18, bridgeRed, [x, 5.5 + h * 0.5, brZ + dz]));
      }
    }
    for (let i = 0; i < steps; i++) {
      const [x0, y0] = pts[i];
      const [x1, y1] = pts[i + 1];
      const len = Math.hypot(x1 - x0, y1 - y0);
      const ang = Math.atan2(y1 - y0, x1 - x0);
      const beam = makeBox(len + 0.12, 0.34, 0.28, bridgeRed, [(x0 + x1) * 0.5, (y0 + y1) * 0.5, brZ + dz]);
      beam.rotation.z = ang;
      scene.add(beam);
    }
  }

  // Start trees back at tz = -36 with 0.78x slimmer canopy so foreground awnings, 900 sign & bridge stay clear
  let idx = 0;
  for (let tz = -36; tz >= -170; tz -= 16) {
    if (Math.abs(tz - brZ) < 6) { idx++; continue; }
    scene.add(makeLushTree(-7.8, tz, trunkMat, idx % 3 === 1 ? leafPink : leafGreen, 0.94 + (idx % 3) * 0.05, 0.78));
    scene.add(makeLushTree(7.8, tz, trunkMat, idx % 3 === 2 ? leafPink : leafGreen, 0.92 + ((idx + 1) % 3) * 0.05, 0.78));
    if (idx % 2 === 0) {
      for (const [sx, x] of [[-1, -6.75], [1, 6.75]]) {
        scene.add(makeBox(0.14, 6.8, 0.14, poleMat, [x, 3.4, tz - 8.0]));
        scene.add(makeBox(1.35, 0.12, 0.12, poleMat, [x - sx * 0.67, 6.65, tz - 8.0]));
        const bulb = makeBox(0.45, 0.16, 0.28, lampGlow, [x - sx * 1.25, 6.52, tz - 8.0], false, false);
        bulb.userData.noOutline = true;
        scene.add(bulb);
      }
    }
    idx++;
  }

  const pedSpecs = [
    [-8.9, -22, '#EF4444', 'toi_dome_parted', 'confident', 0],
    [-8.6, -34, '#3B82F6', 'toi_curly_afro', 'happy', 0],
    [8.8, -25, '#F59E0B', 'toi_wavy_fringe', 'confident', Math.PI],
    [9.1, -38, '#22C55E', 'toi_swept_bun', 'happy', Math.PI],
  ];
  for (const [px, pz, shirt, hs, expr, ry] of pedSpecs) {
    const ped = createCharacter({
      height: 1.72,
      shirtHex: shirt,
      skinHex: '#FFFFFF',
      hairStyle: hs,
      expression: expr,
      hasHoodie: true,
    });
    ped.root.position.set(px, 0.20, pz);
    ped.root.rotation.y = ry;
    ped.setArmPose('l', { swingX: 0.22, swingZ: 0.16, bend: 0.35 });
    ped.setArmPose('r', { swingX: -0.22, swingZ: -0.16, bend: 0.35 });
    ped.setLegPose('l', { swingX: -0.20, bend: 0.18 });
    ped.setLegPose('r', { swingX: 0.20, bend: 0.18 });
    scene.add(ped.root);
  }

  const manifest = await fetchManifest();
  const loader = new GLTFLoader();
  const aptPool = [...(manifest.apartments || []), ...(manifest.industrial || [])].slice(0, 10);
  const skyPool = (manifest.skyscrapers || []).slice(0, 6);
  const carPool = (manifest.cars || []).slice(0, 7);

  const [aptTmpls, skyTmpls, carTmpls] = await Promise.all([
    Promise.all(aptPool.map((u, i) => loadNormalizedGlb(loader, u, 12.0 + (i % 4) * 1.8, 'height'))),
    Promise.all(skyPool.map((u, i) => loadNormalizedGlb(loader, u, 22.0 + (i % 3) * 5.0, 'height'))),
    Promise.all(carPool.map((u) => loadNormalizedGlb(loader, u, 4.55, 'length'))),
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
      const sm = 0.92 + rng() * 0.20;
      inst.scale.set(sm, 0.95 + rng() * 0.22, sm);
      scene.add(inst);
    } else {
      const h = (tall ? 24 : 13) + rng() * 6;
      scene.add(makeBox(11, h, 11, makeToonMat(tint), [bx, h * 0.5, bz]));
    }
    const bShadow = createContactShadowMesh(14.0, 14.0, 0.30);
    bShadow.position.set(bx, 0.04, bz);
    scene.add(bShadow);
  };

  let bi = 0;
  for (let rowZ = -92; rowZ >= -202; rowZ -= 17.5) {
    for (const colX of [-64, -46, -30, -16.7, 16.7, 30, 46, 64]) {
      placeBldg(bi++, colX, rowZ, Math.abs(colX) >= 30 || rowZ <= -112);
    }
  }
  for (const rowZ of [-22, -40, -58, -76]) {
    for (const colX of [-64, -46, -30, 30, 46, 64]) {
      placeBldg(bi++, colX, rowZ, Math.abs(colX) >= 46);
    }
  }

  const carTints = ['#FACC15', '#FFD166', '#FACC15', '#38BDF8', '#EF476F', '#FACC15', '#34D399', '#FB923C'];
  const lanes = [-4.8, -1.6, 1.6, 4.8];
  for (let ci = 0; ci < 32; ci++) {
    const lIdx = ci % 4;
    const lx = lanes[lIdx];
    const cz = -6 - Math.floor(ci / 4) * 14.5 - lIdx * 3.2;
    if (validCars.length) {
      const inst = validCars[ci % validCars.length].clone(true);
      convertGlbToToon(inst, carTints[ci % carTints.length], 0.48);
      inst.position.set(lx, 0.05, cz);
      inst.rotation.y = lIdx < 2 ? Math.PI : 0;
      scene.add(inst);
    } else {
      scene.add(makeBox(1.85, 1.45, 4.4, makeToonMat(carTints[ci % carTints.length]), [lx, 0.78, cz]));
    }
    const cShadow = createContactShadowMesh(2.4, 5.1, 0.42);
    cShadow.position.set(lx, 0.04, cz);
    scene.add(cShadow);
  }

  for (const [sx, sy, sz, rotZ, len, rTop, rBot, op] of [
    [10.5, 22, -40, -0.46, 26, 1.8, 5.8, 0.14],
    [9.5, 22, -68, -0.44, 28, 2.1, 6.6, 0.13],
    [5.5, 24, -96, -0.42, 30, 2.5, 7.2, 0.11],
  ]) {
    const shaft = createVolumetricSunShaft({ length: len, radiusTop: rTop, radiusBot: rBot, colorHex: '#FFD58A', opacity: op });
    shaft.position.set(sx, sy, sz);
    shaft.rotation.z = rotZ;
    shaft.rotation.x = 0.22;
    scene.add(shaft);
  }

  const skyFlare = createSunLensFlareRig(skySunDir, 0.85);
  scene.add(skyFlare.group);

  const camHero = new THREE.PerspectiveCamera(46, 16 / 9, 0.5, 900);
  camHero.position.set(0, 7.6, -2.5);
  camHero.lookAt(0, 6.2, -62.0);

  const camAerial = new THREE.PerspectiveCamera(50, 16 / 9, 0.5, 900);
  camAerial.position.set(0, 48.0, 6.0);
  camAerial.lookAt(0, 6.0, -56.0);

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
 * SHOT 05 + SHOT 07 (Furnished Real-Life Room w/ Bounce Fill + Woven Rug + Poster) + SHOT 08 (Hero 'joy' + Lens Flare).
 */
export async function buildAlleyScene() {
  const t0 = performance.now();
  const scene = new THREE.Scene();
  const outdoorFog = new THREE.Fog('#F0D4B4', 60, 195);
  scene.fog = outdoorFog;

  // Higher sun pitch (0.31) clears crowd badges cleanly in alley gap while framing upper-right in Panel 8
  const outdoorSunDir = new THREE.Vector3(0.26, 0.31, -0.915).normalize();
  const skyDome = makeRealisticSkyDome({ sunDir: [0.26, 0.31, -0.915], cloudCoverage: 0.48, timeOffset: 24.0 });
  scene.add(skyDome);

  const hemi = new THREE.HemisphereLight('#FFF5E6', '#D8C2AE', 0.78);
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

  // Room-only shadowless warm sunlit bounce light (toggled strictly inside setRoomSun)
  const rx = -48.0;
  const roomBounce = new THREE.PointLight('#FFD89B', 0.0, 7.5, 2.0);
  roomBounce.position.set(rx + 0.15, 1.45, -0.75);
  roomBounce.castShadow = false;
  scene.add(roomBounce);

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
    hemi.intensity = 0.78;
    hemi.color.set('#FFF5E6');
    hemi.groundColor.set('#D8C2AE');
    sun.intensity = 1.65;
    sun.color.set('#FFE4BE');
    roomBounce.intensity = 0.0;
    sun.position.set(focusX - 5.2, 24.0, focusZ + 12.0);
    sun.target.position.set(focusX, 0, focusZ);
    sun.target.updateMatrixWorld();
    applyShadowBounds(-22, 22, 24, -20, 2, 90);
    outdoorFlare.update(camForFlare || camAlley, Boolean(camForFlare), 0.42);
  };

  const setStageSun = (focusX, focusZ) => {
    scene.fog = outdoorFog;
    hemi.intensity = 0.78;
    hemi.color.set('#FFF5E6');
    hemi.groundColor.set('#D8C2AE');
    sun.intensity = 1.65;
    sun.color.set('#FFE4BE');
    roomBounce.intensity = 0.0;
    sun.position.set(focusX - 11.5, 7.2, focusZ + 10.5);
    sun.target.position.set(focusX, 1.0, focusZ);
    sun.target.updateMatrixWorld();
    applyShadowBounds(-8, 8, 8, -8, 1, 45);
    outdoorFlare.update(camFace, false, 1.0);
  };

  const rightBrick = makeBrickMat('#E2BC96', '#D4AA82', '#AE8A6E', 6.0, 6.5);
  const leftBrick = makeBrickMat('#C8A99A', '#B69788', '#8C7268', 6.0, 6.5);
  const trimMat = makeToonMat('#EAE0D0');
  const shutterMat = makeToonMat('#1E9C7B');
  const asphaltMat = makeToonMat('#728096');
  const curbMat = makeToonMat('#E4DCD0');
  const boxMat = makeToonMat('#C99667');
  const tapeMat = makeToonMat('#E5D2B6');
  const ironMat = makeToonMat('#5E322C');
  const doorMat = makeToonMat('#5B3E2E');
  const pipeMat = makeToonMat('#64748B');
  const dumpMat = makeToonMat('#4B6B4F');
  const dumpRibMat = makeToonMat('#3C5740');
  const winDay = makeRecessedWindowMat(false);
  const winWarm = makeRecessedWindowMat(true);
  const acMat = makeToonMat('#E2E6EE');
  const potMat = makeToonMat('#D97742');
  const leafMat = makeToonMat('#4ADE80');

  scene.add(makeBox(90, 0.3, 120, asphaltMat, [0, -0.15, -28], false, true));
  scene.add(makeBox(0.55, 0.14, 18.0, curbMat, [-2.325, 0.05, -2.5], false, true));
  scene.add(makeBox(0.55, 0.14, 18.0, curbMat, [2.325, 0.05, -2.5], false, true));
  scene.add(makeBox(36, 0.14, 1.4, curbMat, [0, 0.05, -12.0], false, true));

  // Subtler, natural rainwater puddle blended into asphalt
  const puddleShape = new THREE.Shape();
  for (let i = 0; i <= 32; i++) {
    const th = (i / 32) * Math.PI * 2;
    const mod = 1.0 + 0.22 * Math.cos(2 * th - 0.5) + 0.14 * Math.sin(3 * th + 0.4);
    const px = 0.46 * mod * Math.cos(th);
    const py = 1.25 * mod * Math.sin(th);
    if (i === 0) puddleShape.moveTo(px, py);
    else puddleShape.lineTo(px, py);
  }
  const puddle = new THREE.Mesh(new THREE.ShapeGeometry(puddleShape), makePuddleMat());
  puddle.rotation.x = -Math.PI * 0.5;
  puddle.rotation.z = THREE.MathUtils.degToRad(8);
  puddle.position.set(-0.92, 0.010, -2.85);
  puddle.userData.noOutline = true;
  scene.add(puddle);

  scene.add(makeBox(1.5, 10.2, 18.0, rightBrick, [3.35, 5.1, -2.5]));
  scene.add(makeBox(0.36, 0.38, 18.2, trimMat, [2.62, 10.1, -2.5]));
  scene.add(makeBox(1.5, 10.2, 18.0, leftBrick, [-3.35, 5.1, -2.5]));
  scene.add(makeBox(0.36, 0.38, 18.2, trimMat, [-2.62, 10.1, -2.5]));

  scene.add(makeBox(0.14, 2.20, 1.12, trimMat, [-2.58, 1.17, -2.15], false, true));
  scene.add(makeBox(0.12, 2.10, 0.96, doorMat, [-2.55, 1.12, -2.15], true, true));
  const knob = new THREE.Mesh(new THREE.SphereGeometry(0.04, 10, 8), makeToonMat('#D9B35C'));
  knob.position.set(-2.46, 1.04, -1.80);
  scene.add(knob);

  for (const wz of [-1.2, -5.6, -9.2]) {
    for (const wy of [4.65, 7.95]) {
      for (const [wx, inward] of [[2.60, -1], [-2.60, 1]]) {
        scene.add(makeBox(0.14, 1.70, 1.38, trimMat, [wx, wy, wz], false, true));
        scene.add(makeBox(0.05, 1.50, 1.16, (wy > 6 && wz < -4) ? winWarm : winDay, [wx + inward * 0.075, wy, wz], false, true));
        scene.add(makeBox(0.28, 0.11, 1.56, trimMat, [wx + inward * 0.14, wy - 0.88, wz]));
        for (const sz of [-0.90, 0.90]) {
          scene.add(makeBox(0.06, 1.66, 0.36, shutterMat, [wx + inward * 0.09, wy, wz + sz]));
        }
      }
    }
  }
  for (const wz of [-1.8, -5.8]) {
    scene.add(makeBox(0.14, 1.62, 1.32, trimMat, [2.60, 1.98, wz], false, true));
    scene.add(makeBox(0.05, 1.42, 1.12, winDay, [2.52, 1.98, wz], false, true));
    scene.add(makeBox(0.28, 0.11, 1.50, trimMat, [2.46, 1.14, wz]));
  }

  const alleyLamp = new THREE.Mesh(new THREE.SphereGeometry(0.14, 12, 10), makeGlowMat('#FFE298', 1.9));
  alleyLamp.position.set(-2.38, 2.65, -2.15);
  alleyLamp.userData.noOutline = true;
  scene.add(alleyLamp);
  scene.add(makeBox(0.22, 0.08, 0.12, ironMat, [-2.52, 2.76, -2.15], false, false));

  for (const [ax, ay, az, op] of [[1.3, 9.8, -5.0, 0.13], [1.1, 10.2, -9.0, 0.11]]) {
    const sh = createVolumetricSunShaft({ length: 13.5, radiusTop: 0.85, radiusBot: 2.6, colorHex: '#FFD58A', opacity: op });
    sh.position.set(ax, ay, az);
    sh.rotation.z = -0.34;
    sh.rotation.x = 0.16;
    scene.add(sh);
  }

  for (const [px, pz] of [[-2.54, -3.5], [2.54, -7.2]]) {
    const pGeom = new THREE.CylinderGeometry(0.065, 0.065, 10.2, 12);
    const pipe = new THREE.Mesh(pGeom, pipeMat);
    pipe.position.set(px, 5.1, pz);
    pipe.castShadow = true;
    const pOut = new THREE.Mesh(makeOutlineGeometry(pGeom, 0.011), getOutlineMaterial(INK_HEX));
    pOut.castShadow = false;
    pOut.userData.noOutline = true;
    pipe.add(pOut);
    scene.add(pipe);
  }

  for (const fy of [3.85, 7.15]) {
    scene.add(makeBox(1.05, 0.10, 2.6, ironMat, [-2.08, fy, -5.6]));
    scene.add(makeBox(0.06, 0.06, 2.6, ironMat, [-1.58, fy + 1.02, -5.6]));
    for (let pi = 0; pi < 7; pi++) {
      scene.add(makeBox(0.04, 1.02, 0.04, ironMat, [-1.58, fy + 0.51, -4.40 - pi * 0.40], false, false));
    }
  }
  const potG = new THREE.CylinderGeometry(0.18, 0.13, 0.30, 12);
  const pot = new THREE.Mesh(potG, potMat);
  pot.position.set(-1.90, 4.05, -4.75);
  scene.add(pot);
  const bushG = new THREE.SphereGeometry(0.30, 14, 10);
  const bush = new THREE.Mesh(bushG, leafMat);
  bush.position.set(-1.90, 4.42, -4.75);
  const bushOut = new THREE.Mesh(makeOutlineGeometry(bushG, 0.016), getOutlineMaterial(INK_HEX));
  bushOut.castShadow = false;
  bushOut.userData.noOutline = true;
  bush.add(bushOut);
  scene.add(bush);
  const ladder = makeBox(0.07, 3.4, 0.42, ironMat, [-1.80, 5.45, -3.55]);
  ladder.rotation.x = THREE.MathUtils.degToRad(-24);
  scene.add(ladder);

  scene.add(makeBox(0.46, 0.60, 0.88, acMat, [2.36, 3.45, -3.3]));
  scene.add(makeBox(0.04, 0.42, 0.42, ironMat, [2.12, 3.45, -3.3], false, false));

  scene.add(makeBox(1.05, 1.18, 1.95, dumpMat, [-2.02, 0.65, -5.05]));
  for (const rz of [-4.45, -5.05, -5.65]) {
    scene.add(makeBox(0.06, 1.10, 0.12, dumpRibMat, [-1.49, 0.65, rz]));
  }
  scene.add(makeBox(1.12, 0.08, 2.02, dumpRibMat, [-2.02, 1.26, -5.05]));
  const lid = makeBox(1.10, 0.10, 1.98, ironMat, [-2.02, 1.35, -5.05]);
  lid.rotation.z = THREE.MathUtils.degToRad(10);
  scene.add(lid);
  const dShadow = createContactShadowMesh(1.6, 2.4, 0.40);
  dShadow.position.set(-1.95, 0.03, -5.05);
  scene.add(dShadow);

  const flagCols = ['#EF4444', '#FACC15', '#38BDF8', '#4ADE80', '#A855F7', '#FB923C', '#F472B6'];
  [[-4.4, 5.65], [-6.8, 6.20], [-9.2, 6.75]].forEach(([lz, ly], ri) => {
    scene.add(makeBox(5.2, 0.025, 0.025, ironMat, [0, ly, lz], false, false));
    for (let fi = 0; fi < 5; fi++) {
      const fx = -1.6 + fi * 0.80;
      const sag = -0.22 * (1 - ((fx / 2.1) ** 2));
      const gy = ly - 0.36 + sag;
      const fMat = makeToonMat(flagCols[(fi + ri * 2) % flagCols.length]);
      if ((fi + ri) % 2 === 0) {
        scene.add(makeBox(0.50, 0.66, 0.035, fMat, [fx, gy, lz], false, false));
        const sl = makeBox(0.24, 0.26, 0.035, fMat, [fx - 0.32, gy + 0.18, lz], false, false);
        sl.rotation.z = THREE.MathUtils.degToRad(24);
        const sr = makeBox(0.24, 0.26, 0.035, fMat, [fx + 0.32, gy + 0.18, lz], false, false);
        sr.rotation.z = THREE.MathUtils.degToRad(-24);
        scene.add(sl, sr);
      } else {
        scene.add(makeBox(0.46, 0.24, 0.035, fMat, [fx, gy + 0.22, lz], false, false));
        scene.add(makeBox(0.19, 0.56, 0.035, fMat, [fx - 0.12, gy - 0.14, lz], false, false));
        scene.add(makeBox(0.19, 0.56, 0.035, fMat, [fx + 0.12, gy - 0.14, lz], false, false));
      }
    }
  });

  for (const [loc, dims, ry] of [
    [[2.16, 0.26, -1.60], [0.54, 0.50, 0.48], -8],
    [[2.14, 0.68, -1.64], [0.42, 0.36, 0.38], 10],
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
  const skyTmpls = (await Promise.all(skyPool.map((u, i) => loadNormalizedGlb(loader, u, 22 + (i % 3) * 6, 'height')))).filter(Boolean);

  const skyPlacements = [
    [-19.5, -34, '#F6C596', 1.0], [19.5, -34, '#9AC7F5', 1.0],
    [-18.5, -54, '#F5D88E', 1.12], [18.5, -54, '#F2A68D', 1.12],
    [-20.0, -76, '#B9D4EA', 1.24], [20.0, -76, '#EED8BE', 1.24],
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
      scene.add(makeBox(8, 24 * sm, 8, makeToonMat(tint), [bx, 12 * sm, bz]));
    }
  });

  const logoMat = await loadLogoDecalMaterial('/assets/kei_logo.png');

  const heroOpts = {
    height: 1.74,
    shirtHex: '#565E6C',
    pantsHex: '#324B74',
    hairHex: '#1D1E26',
    skinHex: '#FFFFFF',
    shoeHex: '#2D3440',
    hairStyle: 'hero_crown_tuft',
    expression: 'confident',
    hasHoodie: true,
    hasRedBracelet: true,
    logoMat,
    inkHex: INK_HEX,
  };

  const hero = createCharacter(heroOpts);
  hero.root.position.set(0.55, 0, -1.35);
  hero.root.rotation.y = THREE.MathUtils.degToRad(160);
  hero.pivots.hip.position.y -= 0.020;
  hero.pivots.hip.rotation.x = THREE.MathUtils.degToRad(8);
  hero.pivots.head.rotation.set(THREE.MathUtils.degToRad(-6), THREE.MathUtils.degToRad(14), 0);
  hero.setArmPose('l', { swingX: -0.45, swingZ: 0.34, bend: 0.85, bendOut: 0.35 });
  hero.setArmPose('r', { swingX: 0.32, swingZ: -0.34, bend: 0.78, bendOut: 0.35 });
  hero.setLegPose('l', { swingX: -0.32, bend: 0.34 });
  hero.setLegPose('r', { swingX: 0.28, bend: 0.30 });
  scene.add(hero.root);

  const heroBadge = createLevelBadge('900', 0.42);
  heroBadge.position.set(0.55, 2.20, -1.35);
  scene.add(heroBadge);

  const rng = mulberry32(505);
  const shirtPalette = ['#EF4444', '#3B82F6', '#F59E0B', '#14B8A6', '#8B5CF6', '#F97316', '#EC4899', '#22C55E', '#6366F1', '#EAB308', '#0EA5E9'];
  const pantsPalette = ['#2E4A7D', '#334155', '#3F3F46', '#1E3A5F', '#475569'];
  const hairPalette = ['#5C3A21', '#7A4B2A', '#262530', '#C46D3B', '#3E2B22'];
  const shoePalette = ['#334155', '#2563EB', '#D97706', '#0D9488', '#E11D48', '#6D28D9'];
  const exprCycle = ['sad', 'confident', 'happy', 'cheer', 'confident', 'shock'];
  const staggeredLevels = { 1: '31', 4: '72', 7: '45', 10: '18' };

  const rows = [
    [-5.9, [-0.85, 0.05, 0.90, 1.72]],
    [-7.0, [-1.80, -1.05, -0.25, 0.52, 1.28, 1.98]],
    [-8.2, [-1.95, -1.20, -0.45, 0.30, 1.05, 1.80]],
    [-9.4, [-1.90, -1.15, -0.40, 0.35, 1.10, 1.85]],
    [-10.7, [-2.00, -1.28, -0.58, 0.14, 0.86, 1.56, 2.15]],
    [-12.1, [-1.92, -1.16, -0.42, 0.34, 1.10, 1.82]],
    [-13.6, [-1.98, -1.26, -0.56, 0.16, 0.88, 1.58, 2.18]],
  ];

  const crowd = [];
  let idx = 0;
  for (const [rz, xs] of rows) {
    for (const bx of xs) {
      const px = bx + (rng() * 0.24 - 0.12);
      const pz = rz + (rng() * 0.30 - 0.15);
      const h = 1.62 + rng() * 0.22;
      const hStyle = CROWD_HAIR_STYLES[idx % CROWD_HAIR_STYLES.length];
      const hColor = hStyle === 'toi_swept_bun' && idx % 12 === 3
        ? '#A8A4B8'
        : hairPalette[idx % hairPalette.length];
      const hasFullBeard = false;
      const fan = createCharacter({
        height: h,
        shirtHex: shirtPalette[idx % shirtPalette.length],
        pantsHex: pantsPalette[idx % pantsPalette.length],
        hairHex: hColor,
        skinHex: '#FFFFFF',
        shoeHex: shoePalette[idx % shoePalette.length],
        hairStyle: hStyle,
        expression: exprCycle[idx % exprCycle.length],
        hasHoodie: idx % 2 === 0,
        hasFullBeard,
        hasGlasses: idx % 5 === 2 || (hStyle === 'toi_swept_bun' && idx % 12 === 3),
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

  const sx = 48.0;
  const stageFloorMat = makeToonMat('#D2CEC8');
  const stageWallMat = makeBrickMat('#DFBC96', '#D0AA82', '#AC896E', 4.5, 4.5);
  scene.add(makeBox(8, 0.2, 8, stageFloorMat, [sx, -0.1, 0], false, true));
  scene.add(makeBox(8, 4.0, 0.3, stageWallMat, [sx, 2.0, -2.4], false, true));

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
  // PANEL 7 STAGE (X = -48): REAL-LIFE FURNISHED 4.4 m x 4.2 m x 2.85 m ROOM
  // =========================================================================
  const roomWallMat = makePlasterWallMat('#EADAC4');
  const roomFloorMat = makeWoodFloorMat(3, 3);
  const roomTrimMat = makeToonMat('#5E4432');
  const roomCeilMat = makePlasterWallMat('#DBCCB6');
  const curtainMat = makeToonMat('#B8845E');

  scene.add(makeBox(4.6, 0.20, 4.4, roomFloorMat, [rx, -0.10, 0.0], false, true));
  scene.add(makeBox(4.6, 0.20, 4.4, roomCeilMat, [rx, 2.95, 0.0], true, true));
  scene.add(makeBox(4.6, 2.90, 0.22, roomWallMat, [rx, 1.45, -2.11], true, true));
  scene.add(makeBox(0.22, 2.90, 4.4, roomWallMat, [rx + 2.21, 1.45, 0.0], true, true));
  scene.add(makeBox(4.4, 0.13, 0.04, roomTrimMat, [rx, 0.065, -1.99], false, true));
  scene.add(makeBox(0.04, 0.13, 4.2, roomTrimMat, [rx + 2.09, 0.065, 0.0], false, true));

  const wx = rx - 2.20;
  scene.add(makeBox(0.22, 0.85, 4.4, roomWallMat, [wx, 0.425, 0.0], true, true));
  scene.add(makeBox(0.22, 0.65, 4.4, roomWallMat, [wx, 2.575, 0.0], true, true));
  scene.add(makeBox(0.22, 1.40, 1.55, roomWallMat, [wx, 1.55, -1.425], true, true));
  scene.add(makeBox(0.22, 1.40, 1.35, roomWallMat, [wx, 1.55, 1.525], true, true));

  scene.add(makeBox(0.28, 0.08, 1.58, roomTrimMat, [wx, 0.85, 0.10], true, true));
  scene.add(makeBox(0.28, 0.08, 1.58, roomTrimMat, [wx, 2.25, 0.10], true, true));
  scene.add(makeBox(0.28, 1.40, 0.08, roomTrimMat, [wx, 1.55, -0.65], true, true));
  scene.add(makeBox(0.28, 1.40, 0.08, roomTrimMat, [wx, 1.55, 0.85], true, true));
  scene.add(makeBox(0.22, 1.40, 0.08, roomTrimMat, [wx, 1.55, 0.10], true, true));
  scene.add(makeBox(0.22, 0.08, 1.50, roomTrimMat, [wx, 1.55, 0.10], true, true));

  scene.add(makeBox(0.05, 0.05, 2.15, roomTrimMat, [wx + 0.18, 2.38, 0.10], true, true));
  scene.add(makeBox(0.10, 2.18, 0.28, curtainMat, [wx + 0.18, 1.28, -0.80], true, true));
  scene.add(makeBox(0.10, 2.18, 0.28, curtainMat, [wx + 0.18, 1.28, 1.00], true, true));

  const extGlow = makeBox(0.06, 1.65, 1.75, makeGlowMat('#FFE2A0', 1.85), [wx - 0.30, 1.55, 0.10], false, false);
  extGlow.userData.noOutline = true;
  scene.add(extGlow);

  // Patterned woven rug (replaces plain brown GLB rug mat)
  const rug = makeBox(2.25, 0.018, 1.55, makeRugMat(), [rx + 0.04, 0.009, -0.45], false, true);
  rug.userData.noOutline = true;
  scene.add(rug);

  // Framed minimalist golden sunset poster shifted RIGHT clear of Hero's head
  const posterMat = new THREE.MeshToonMaterial({ map: makeWallPosterTexture() });
  scene.add(makeBox(0.68, 0.84, 0.04, roomTrimMat, [rx + 0.82, 1.88, -1.98], true, true));
  scene.add(makeBox(0.58, 0.74, 0.05, posterMat, [rx + 0.82, 1.88, -1.972], false, true));

  // Ray calibrated so ALL 4 window panes land unbroken across the sunlit back wall!
  const roomRayDir = new THREE.Vector3(1.95, -0.46, -2.10).normalize();
  const paneRight = new THREE.Vector3(0, 0, 1);
  const paneUp = new THREE.Vector3(0, 1, 0);

  for (const pz of [-0.28, 0.48]) {
    for (const py of [1.20, 1.90]) {
      const prism = createWindowBeamPrism({
        paneCenter: new THREE.Vector3(wx + 0.12, py, pz),
        paneRight,
        paneUp,
        width: 0.65,
        height: 0.60,
        rayDir: roomRayDir,
        length: 3.15,
        colorHex: '#FFD27D',
        opacity: 0.105,
      });
      scene.add(prism);
    }
  }

  const furnitureList = manifest.furniture || [];
  let loadedFurnitureCount = 0;
  const placeFurniture = async (label, keywords, target, mode, pos, rotY = 0, exclude = []) => {
    const url = findFurnitureUrl(furnitureList, keywords, exclude);
    if (!url) {
      console.warn(`[FURNITURE] No match for ${label} (${keywords.join(',')})`);
      return null;
    }
    const obj = await loadNormalizedGlb(loader, url, target, mode);
    if (!obj) return null;
    convertGlbToToon(obj, '#FFF8EE', 0.12);
    obj.position.set(pos[0], pos[1], pos[2]);
    obj.rotation.y = rotY;
    scene.add(obj);
    loadedFurnitureCount++;
    console.log(`[FURNITURE] Placed ${label}: ${url}`);
    return obj;
  };

  await Promise.all([
    placeFurniture('bookshelf', ['bookcase', 'bookshelf', 'shelf'], 1.85, 'height', [rx + 1.56, 0, -1.78], -0.22, ['small', 'wall']),
    placeFurniture('desk', ['desk', 'table_medium', 'table'], 0.76, 'height', [rx - 1.32, 0, -1.68], 0, ['coffee', 'side', 'end', 'lamp', 'round']),
    placeFurniture('chair', ['chair_desk', 'chair_c', 'chair_b', 'chair_a', 'chair'], 0.86, 'height', [rx - 1.32, 0, -1.08], Math.PI, ['arm', 'stool']),
    placeFurniture('nightstand', ['cabinet_small', 'nightstand', 'sidetable', 'table_side', 'endtable'], 0.56, 'height', [rx + 0.84, 0, -1.76], 0),
    placeFurniture('lamp', ['lamp_table', 'lamp_desk', 'lamp'], 0.44, 'height', [rx + 0.84, 0.56, -1.76], 0, ['floor', 'standing', 'roundfloor']),
    placeFurniture('armchair', ['armchair', 'loungechair', 'chair_a', 'couch_small', 'sofa'], 0.84, 'height', [rx + 1.52, 0, -0.62], -Math.PI * 0.5),
    placeFurniture('plant', ['pottedplant', 'plant_a', 'plant_b', 'plant'], 0.96, 'height', [rx - 1.66, 0, 1.08], 0.4, ['small']),
  ]);

  const heroRoom = createCharacter({ ...heroOpts, expression: 'confident' });
  heroRoom.root.position.set(rx - 0.36, 0, -1.05);
  heroRoom.root.rotation.y = THREE.MathUtils.degToRad(-24);
  heroRoom.pivots.head.rotation.y = THREE.MathUtils.degToRad(16);
  heroRoom.setArmPose('l', { swingX: -0.18, swingZ: 0.22, bend: 0.62, bendOut: 0.25 });
  heroRoom.setArmPose('r', { swingX: -0.30, swingZ: -0.24, bend: 0.74, bendOut: 0.25 });
  heroRoom.setLegPose('l', { swingX: -0.10, swingZ: 0.04, bend: 0.16 });
  heroRoom.setLegPose('r', { swingX: 0.12, swingZ: -0.04, bend: 0.18 });
  scene.add(heroRoom.root);

  const setRoomSun = () => {
    scene.fog = null;
    hemi.intensity = 0.64;
    hemi.color.set('#FFF2DE');
    hemi.groundColor.set('#BCA48C');
    sun.intensity = 2.45;
    sun.color.set('#FFD080');
    roomBounce.intensity = 0.0;
    sun.position.set(
      wx - roomRayDir.x * 12.0,
      1.55 - roomRayDir.y * 12.0,
      0.10 - roomRayDir.z * 12.0,
    );
    sun.target.position.set(rx - 0.25, 1.09, -2.00);
    sun.target.updateMatrixWorld();
    applyShadowBounds(-4.5, 4.5, 4.5, -4.5, 2, 28);
    outdoorFlare.update(camRoom, false, 1.0);
  };

  // =========================================================================
  // PANEL 8 STAGE (X = +96): HERO EYEBROW-LESS 'JOY' + SUN RAYS + LENS FLARE
  // =========================================================================
  const jx = 96.0;
  scene.add(makeBox(10, 0.24, 10, makeToonMat('#C8C0B4'), [jx, -0.12, 0], false, true));
  scene.add(makeBox(10, 1.05, 0.34, makeBrickMat('#DFBC96', '#D0AA82', '#AC896E', 5.0, 1.2), [jx, 0.525, -2.1], true, true));
  scene.add(makeBox(10.2, 0.10, 0.42, trimMat, [jx, 1.08, -2.1], true, true));

  const heroJoy = createCharacter({
    ...heroOpts,
    expression: 'joy',
  });
  heroJoy.root.position.set(jx - 0.38, 0, 0.0);
  heroJoy.root.rotation.y = THREE.MathUtils.degToRad(16);
  heroJoy.pivots.head.rotation.set(THREE.MathUtils.degToRad(-4), THREE.MathUtils.degToRad(-6), THREE.MathUtils.degToRad(4));
  heroJoy.setArmPose('l', { swingX: -1.15, swingZ: 0.48, bend: 0.92, bendOut: 0.42 });
  heroJoy.setArmPose('r', { swingX: -0.95, swingZ: -0.44, bend: 0.88, bendOut: 0.42 });
  heroJoy.setLegPose('l', { swingX: -0.12, swingZ: 0.05, bend: 0.20 });
  heroJoy.setLegPose('r', { swingX: 0.14, swingZ: -0.05, bend: 0.22 });
  scene.add(heroJoy.root);

  for (const [ox, oy, oz, op] of [[1.55, 4.2, -1.8, 0.15], [0.75, 4.4, -2.5, 0.13]]) {
    const sh = createVolumetricSunShaft({ length: 7.4, radiusTop: 0.48, radiusBot: 1.55, colorHex: '#FFD58A', opacity: op });
    sh.position.set(jx + ox, oy, oz);
    sh.rotation.z = -0.46;
    sh.rotation.x = 0.20;
    scene.add(sh);
  }

  const setJoySun = () => {
    scene.fog = outdoorFog;
    hemi.intensity = 0.82;
    hemi.color.set('#FFF5E6');
    hemi.groundColor.set('#DEC8B4');
    sun.intensity = 1.65;
    sun.color.set('#FFE4BE');
    roomBounce.intensity = 0.0;
    sun.position.set(jx + 6.5, 7.2, -10.5);
    sun.target.position.set(jx - 0.38, 1.25, 0);
    sun.target.updateMatrixWorld();
    applyShadowBounds(-8, 8, 8, -8, 1, 45);
    outdoorFlare.update(camJoy, true, 0.72);
  };

  const camAlley = new THREE.PerspectiveCamera(46, 16 / 9, 0.1, 450);
  camAlley.position.set(-0.18, 1.38, 2.45);
  camAlley.lookAt(0.15, 1.95, -10.5);

  const camFace = new THREE.PerspectiveCamera(30, 16 / 9, 0.1, 100);
  camFace.position.set(sx - 0.34, 1.46, 2.55);
  camFace.lookAt(sx, 1.38, 0);

  const camFull = new THREE.PerspectiveCamera(32, 16 / 9, 0.1, 100);
  camFull.position.set(sx - 0.65, 1.08, 4.45);
  camFull.lookAt(sx, 0.94, 0);

  const camCrowd = new THREE.PerspectiveCamera(38, 16 / 9, 0.1, 200);
  camCrowd.position.set(0.12, 1.54, -2.55);
  camCrowd.lookAt(0.10, 1.38, -7.2);

  // Pulled slightly back/left & wider FOV (55) so sofa, bookshelf, desk, rug, Hero & 2x2 window frame cleanly
  const camRoom = new THREE.PerspectiveCamera(55, 16 / 9, 0.1, 100);
  camRoom.position.set(rx + 1.05, 1.54, 2.38);
  camRoom.lookAt(rx - 0.15, 1.24, -1.15);

  const camJoy = new THREE.PerspectiveCamera(38, 16 / 9, 0.1, 450);
  camJoy.position.set(jx + 0.14, 1.44, 2.75);
  camJoy.lookAt(jx - 0.18, 1.56, 0.0);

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
    if (f === 0) {
      hero.resetHairPhysics();
      for (let i = 0; i < crowd.length; i++) crowd[i].resetHairPhysics();
    } else {
      hero.updateHairPhysics(1 / 24);
      for (let i = 0; i < crowd.length; i++) crowd[i].updateHairPhysics(1 / 24);
    }
    camAlley.position.z = 2.45 - (f / 120.0) * 0.28;
    camAlley.lookAt(0.15, 1.95, -10.5);
  };

  return {
    scene,
    buildMs: Math.round(performance.now() - t0),
    glbLoaded: {
      skyscrapers: skyTmpls.length,
      crowdCount: crowd.length,
      furnitureCount: loadedFurnitureCount,
    },
    views: [
      { id: 'shot_05_alley_hero', camera: camAlley, beforeRender: () => setAlleySun(0, -4, camAlley) },
      { id: 'shot_05_hero_face', camera: camFace, beforeRender: () => setStageSun(sx, 0) },
      { id: 'shot_05_hero_full', camera: camFull, beforeRender: () => setStageSun(sx, 0) },
      { id: 'shot_05_crowd_closeup', camera: camCrowd, beforeRender: () => setAlleySun(0, -6, null) },
      { id: 'shot_07_room_sunrays', camera: camRoom, beforeRender: setRoomSun },
      { id: 'shot_08_hero_joy_lensflare', camera: camJoy, beforeRender: setJoySun },
    ],
    refs: {
      hero,
      heroBadge,
      crowd,
      heroFront,
      heroRoom,
      heroJoy,
      stageOffsets: { sx, rx, jx },
      setAlleySun,
      setStageSun,
      setRoomSun,
      setJoySun,
    },
    seekToFrame,
  };
}
