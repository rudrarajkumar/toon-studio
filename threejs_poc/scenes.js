import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import {
  INK_HEX,
  addArchEdges,
  convertGlbToToon,
  createContactShadowMesh,
  createLevelBadge,
  getOutlineMaterial,
  loadLogoDecalMaterial,
  makeBrickMat,
  makeGlassMat,
  makeOutlineGeometry,
  makePuddleMat,
  makeRecessedWindowMat,
  makeSidewalkTileMat,
  makeToonMat,
} from './toon_materials.js';
import { CROWD_HAIR_STYLES, createCharacter } from './character_rig.js';

const MUSTACHE_ALLOWED = new Set(['short_crop', 'side_part_bob', 'elder_tufts', 'buzz_cut', 'curly_cap']);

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

function makeBox(w, h, d, mat, pos, castShadow = true, receiveShadow = true, edges = true) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  mesh.position.set(pos[0], pos[1], pos[2]);
  mesh.castShadow = castShadow;
  mesh.receiveShadow = receiveShadow;
  if (edges) addArchEdges(mesh, 24, '#141722', 0.86);
  return mesh;
}

function makeWaterTower(x, y, z) {
  const g = new THREE.Group();
  const woodMat = makeToonMat('#A87148');
  const darkWood = makeToonMat('#6E472D');
  const roofMat = makeToonMat('#4F5D75');
  const tankG = new THREE.CylinderGeometry(3.1, 3.1, 4.6, 12);
  const tank = new THREE.Mesh(tankG, woodMat);
  tank.position.set(0, 6.2, 0);
  tank.castShadow = true;
  tank.receiveShadow = true;
  addArchEdges(tank, 24, '#141722', 0.88);
  g.add(tank);

  for (const hy of [4.8, 6.2, 7.6]) {
    const band = new THREE.Mesh(new THREE.TorusGeometry(3.14, 0.10, 6, 18), darkWood);
    band.rotation.x = Math.PI * 0.5;
    band.position.set(0, hy, 0);
    g.add(band);
  }

  const roofG = new THREE.ConeGeometry(3.6, 2.5, 12);
  const roof = new THREE.Mesh(roofG, roofMat);
  roof.position.set(0, 9.75, 0);
  roof.castShadow = true;
  addArchEdges(roof, 24, '#141722', 0.88);
  g.add(roof);

  for (const [lx, lz] of [[-1.9, -1.9], [1.9, -1.9], [-1.9, 1.9], [1.9, 1.9]]) {
    const leg = makeBox(0.38, 4.2, 0.38, darkWood, [lx, 2.1, lz]);
    g.add(leg);
  }
  g.add(makeBox(4.4, 0.32, 0.28, darkWood, [0, 2.0, 1.9]));
  g.add(makeBox(4.4, 0.32, 0.28, darkWood, [0, 2.0, -1.9]));
  g.add(makeBox(0.28, 0.32, 4.4, darkWood, [1.9, 2.0, 0]));
  g.add(makeBox(0.28, 0.32, 4.4, darkWood, [-1.9, 2.0, 0]));
  g.position.set(x, y, z);
  return g;
}

function makeSkyDome(horizonHex = '#EAF6FF', zenithHex = '#58B0F5') {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');

  const grad = ctx.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0.0, zenithHex);
  grad.addColorStop(0.45, '#9BD5FC');
  grad.addColorStop(0.55, horizonHex);
  grad.addColorStop(1.0, '#DCEAF8');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 512, 256);

  ctx.fillStyle = 'rgba(255, 253, 248, 0.66)';
  const clouds = [
    [70, 88, 48, 15], [104, 84, 34, 14], [210, 74, 58, 16], [248, 78, 36, 13],
    [355, 92, 54, 15], [395, 86, 38, 14], [465, 76, 46, 13],
  ];
  for (const [cx, cy, rx, ry] of clouds) {
    ctx.beginPath();
    ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.MeshBasicMaterial({ map: tex, side: THREE.BackSide, fog: false, depthWrite: false });
  const dome = new THREE.Mesh(new THREE.SphereGeometry(420, 24, 16), mat);
  dome.renderOrder = -10;
  return dome;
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
 * SHOT 01: Sunlit Coastal Metropolis Avenue + Aerial Dive (Panels 1 & 2).
 * Screen-space normal/depth outlines handle crisp architectural ink without wireframe noise;
 * diagonal-slash curtain glass & recessed windows match the reference video.
 */
export async function buildSkylineScene() {
  const t0 = performance.now();
  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog('#CFE8FF', 135, 360);
  scene.add(makeSkyDome('#E3F3FF', '#4FA6F0'));

  const hemi = new THREE.HemisphereLight('#C9D8F5', '#8D9BBE', 1.25);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight('#FFF3DC', 1.85);
  sun.position.set(60, 88, 55);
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

  const groundMat = makeToonMat('#9BA8B8');
  const roadMat = makeToonMat('#4F5C6E');
  const walkMat = makeSidewalkTileMat(2, 54);
  const stripeMat = new THREE.MeshBasicMaterial({ color: '#F8FAFC' });
  const oceanMat = makeToonMat('#6ABDF2');
  const hillMat = makeToonMat('#89C49E');
  const trunkMat = makeToonMat('#754B31');
  const leafGreen = makeToonMat('#27AE60');
  const leafPink = makeToonMat('#F472B6');
  const poleMat = makeToonMat('#2A3648');
  const lampGlow = new THREE.MeshBasicMaterial({ color: '#FEF3C7' });
  const brickOrange = makeToonMat('#DC7945');
  const brickCream = makeToonMat('#E6B987');
  const winDay = makeRecessedWindowMat(false);
  const winWarm = makeRecessedWindowMat(true);
  const trimWhite = makeToonMat('#EDE4D6');
  const darkSteel = makeToonMat('#223044');
  const roofSlab = makeToonMat('#CFC3B2');
  const awnRed = makeToonMat('#DC2626');
  const awnBlue = makeToonMat('#2563EB');
  const awnWht = makeToonMat('#F8FAFC');
  const bridgeRed = makeToonMat('#CC2222');
  const bridgeDeck = makeToonMat('#3B485A');

  scene.add(makeBox(340, 0.5, 270, groundMat, [0, -0.35, -95], false, true, false));
  scene.add(makeBox(760, 0.4, 320, oceanMat, [0, -0.55, -365], false, false, false));
  for (const [hx, hz, sx, sy] of [[-145, -470, 175, 24], [20, -495, 210, 30], [175, -475, 185, 22]]) {
    const hill = new THREE.Mesh(new THREE.SphereGeometry(1, 18, 12), hillMat);
    hill.position.set(hx, -5, hz);
    hill.scale.set(sx, sy, 68);
    scene.add(hill);
  }

  scene.add(makeBox(16.4, 0.2, 260, roadMat, [0, -0.05, -95], false, true, false));
  scene.add(makeBox(130, 0.2, 12, roadMat, [0, -0.04, -14], false, true, false));
  scene.add(makeBox(5.6, 0.24, 195, walkMat, [-11.0, 0.08, -105], false, true, true));
  scene.add(makeBox(5.6, 0.24, 195, walkMat, [11.0, 0.08, -105], false, true, true));

  for (let dz = 12; dz >= -205; dz -= 9) {
    if (dz <= -8 && dz >= -21) continue;
    scene.add(makeBox(0.28, 0.03, 3.8, stripeMat, [0, 0.07, dz], false, false, false));
    scene.add(makeBox(0.18, 0.03, 2.8, stripeMat, [-4.1, 0.07, dz], false, false, false));
    scene.add(makeBox(0.18, 0.03, 2.8, stripeMat, [4.1, 0.07, dz], false, false, false));
  }
  for (const cx of [-6.0, -3.6, -1.2, 1.2, 3.6, 6.0]) {
    scene.add(makeBox(1.0, 0.03, 3.4, stripeMat, [cx, 0.07, -21.8], false, false, false));
  }

  // Left-side warm apartment storefronts with recessed windows & diagonal glass sheen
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

  // Right-side vivid cobalt diagonal-slash glass curtain-wall towers
  const rightSpecs = [
    [20.5, -30, 38],
    [20.5, -48, 30],
    [20.5, -82, 44],
  ];
  rightSpecs.forEach(([bx, bz, bh], ti) => {
    const towerGlass = makeGlassMat('#92D2FF', '#4AA4F0', '#2C76C6', 1, Math.max(2, Math.round(bh / 10)));
    scene.add(makeBox(13, bh, 15, towerGlass, [bx, bh * 0.5, bz]));
    scene.add(makeBox(13.5, 0.9, 15.5, darkSteel, [bx, bh + 0.45, bz]));
    scene.add(makeBox(4.4, 2.4, 4.4, roofSlab, [bx + 1.0, bh + 2.1, bz]));
    for (let fy = 5; fy < bh; fy += 4) {
      scene.add(makeBox(13.22, 0.28, 15.22, darkSteel, [bx, fy, bz], false, false));
    }
    for (const vz of [bz - 5.0, bz - 1.7, bz + 1.7, bz + 5.0]) {
      scene.add(makeBox(0.24, bh - 0.6, 0.24, darkSteel, [bx - 6.53, bh * 0.5, vz], false, false));
    }
    for (const vx of [bx - 3.6, bx, bx + 3.6]) {
      scene.add(makeBox(0.24, bh - 0.6, 0.24, darkSteel, [vx, bh * 0.5, bz + 7.53], false, false));
    }
    for (const wy of [11, 19, 27]) {
      if (wy < bh - 3) {
        const wz = bz + ((ti + wy) % 2 === 0 ? -3.35 : 3.35);
        scene.add(makeBox(0.08, 3.4, 2.9, winWarm, [bx - 6.52, wy, wz], false, false));
      }
    }
    scene.add(makeBox(0.24, 3.4, 12.4, winWarm, [bx - 6.52, 2.1, bz], false, true));
    const bShadow = createContactShadowMesh(15.8, 17.8, 0.40);
    bShadow.position.set(bx, 0.04, bz);
    scene.add(bShadow);
  });

  // Iconic cartoon wooden rooftop water tower visible in aerial & skyline shots
  scene.add(makeWaterTower(20.5, 30.9, -48));

  // Red arched pedestrian bridge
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
        scene.add(makeBox(0.45, 0.14, 0.28, lampGlow, [x - sx * 1.25, 5.32, tz - 6.5], false, false));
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
  const bldgTints = ['#E69C62', '#64ACEB', '#E8BA55', '#DE7D62', '#7BA8CE', '#D9B68E', '#5EB8A2'];

  const placeBldg = (bi, bx, bz, tall) => {
    const pool = (tall && validSkys.length) ? validSkys : allBldgs;
    const tint = bldgTints[bi % bldgTints.length];
    if (pool.length) {
      const inst = pool[bi % pool.length].clone(true);
      convertGlbToToon(inst, tint, 0.28, true);
      inst.position.set(bx, 0, bz);
      inst.rotation.y = (Math.PI * 0.5) * (bi % 4);
      const sm = 0.90 + rng() * 0.22;
      inst.scale.set(sm, 0.94 + rng() * 0.30, sm);
      scene.add(inst);
    } else {
      const h = (tall ? 38 : 20) + rng() * 12;
      scene.add(makeBox(12, h, 12, makeToonMat(tint), [bx, h * 0.5, bz]));
    }
    const bShadow = createContactShadowMesh(14.5, 14.5, 0.38);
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

  const carTints = ['#F5B800', '#E85D04', '#F5B800', '#2563EB', '#DC2626', '#EAB308', '#059669', '#EA580C'];
  const lanes = [-5.8, -2.0, 2.0, 5.8];
  for (let ci = 0; ci < 34; ci++) {
    const lIdx = ci % 4;
    const lx = lanes[lIdx];
    const cz = -6 - Math.floor(ci / 4) * 15.5 - lIdx * 3.7;
    if (validCars.length) {
      const inst = validCars[ci % validCars.length].clone(true);
      convertGlbToToon(inst, carTints[ci % carTints.length], 0.38, true);
      inst.position.set(lx, 0.05, cz);
      inst.rotation.y = lIdx < 2 ? Math.PI : 0;
      scene.add(inst);
    } else {
      scene.add(makeBox(1.8, 1.3, 3.6, makeToonMat(carTints[ci % carTints.length]), [lx, 0.7, cz]));
    }
    const cShadow = createContactShadowMesh(2.6, 4.9, 0.50);
    cShadow.position.set(lx, 0.04, cz);
    scene.add(cShadow);
  }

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
      { id: 'shot_01_skyline_hero', camera: camHero },
      { id: 'shot_01_skyline_aerial', camera: camAerial },
    ],
    seekToFrame: () => {},
  };
}

/**
 * SHOT 05: Sunlit Urban Brick Alley + Dark Charcoal Hoodie Hero + 42-Fan Diverse Crowd + Turnaround Stage.
 */
export async function buildAlleyScene() {
  const t0 = performance.now();
  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog('#D4ECFF', 95, 260);
  scene.add(makeSkyDome('#E3F3FF', '#4FA6F0'));

  const hemi = new THREE.HemisphereLight('#C9D8F5', '#8D9BBE', 1.25);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight('#FFF3DC', 1.85);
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

  const setAlleySun = (focusX, focusZ) => {
    sun.position.set(focusX - 6.8, 20.0, focusZ + 11.5);
    sun.target.position.set(focusX, 0, focusZ);
    sun.target.updateMatrixWorld();
  };

  const setStageSun = (focusX, focusZ) => {
    sun.position.set(focusX - 12.0, 6.8, focusZ + 11.0);
    sun.target.position.set(focusX, 0.8, focusZ);
    sun.target.updateMatrixWorld();
  };
  setAlleySun(0, -4);

  const rightBrick = makeBrickMat('#D3A47E', '#C08F6A', '#8E6850', 5.5, 3.6);
  const leftBrick = makeBrickMat('#B9988A', '#A68375', '#745950', 5.5, 3.6);
  const trimMat = makeToonMat('#E6DAC8');
  const shutterMat = makeToonMat('#148264');
  const asphaltMat = makeToonMat('#62738B');
  const curbMat = makeToonMat('#DDD5C8');
  const boxMat = makeToonMat('#BD8452');
  const tapeMat = makeToonMat('#E6D0B0');
  const ironMat = makeToonMat('#4E2822');
  const pipeMat = makeToonMat('#526275');
  const dumpMat = makeToonMat('#3B5C40');
  const dumpRibMat = makeToonMat('#2D4731');
  const winDay = makeRecessedWindowMat(false);
  const winWarm = makeRecessedWindowMat(true);
  const acMat = makeToonMat('#DAE1EB');
  const potMat = makeToonMat('#C96432');
  const leafMat = makeToonMat('#27AE60');

  scene.add(makeBox(90, 0.3, 120, asphaltMat, [0, -0.15, -28], false, true, false));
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

  for (const [px, pz] of [[-2.84, -3.3], [2.84, -6.8]]) {
    const pGeom = new THREE.CylinderGeometry(0.06, 0.06, 8.2, 12);
    const pipe = new THREE.Mesh(pGeom, pipeMat);
    pipe.position.set(px, 4.1, pz);
    pipe.castShadow = true;
    const pOut = new THREE.Mesh(makeOutlineGeometry(pGeom, 0.010), getOutlineMaterial(INK_HEX));
    pOut.castShadow = false;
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
    [-19.5, -34, '#E8A56C', 1.0], [19.5, -34, '#6FA8EB', 1.0],
    [-18.5, -54, '#E6BC5A', 1.15], [18.5, -54, '#DF856A', 1.15],
    [-20.0, -76, '#7DAED9', 1.30], [20.0, -76, '#D9B68E', 1.30],
  ];
  skyPlacements.forEach(([bx, bz, tint, sm], i) => {
    if (skyTmpls.length) {
      const inst = skyTmpls[i % skyTmpls.length].clone(true);
      convertGlbToToon(inst, tint, 0.28, true);
      inst.position.set(bx, 0, bz);
      inst.rotation.y = (Math.PI * 0.5) * (i % 4);
      inst.scale.setScalar(sm);
      scene.add(inst);
    } else {
      scene.add(makeBox(8, 30 * sm, 8, makeToonMat(tint), [bx, 15 * sm, bz]));
    }
  });

  const logoMat = await loadLogoDecalMaterial('/assets/kei_logo.png');

  const hero = createCharacter({
    height: 1.28,
    shirtHex: '#565E6C',
    pantsHex: '#324B74',
    hairHex: '#14151D',
    skinHex: '#FFFFFF',
    shoeHex: '#2D3440',
    hairStyle: 'hero_signature',
    expression: 'confident',
    hasHoodie: true,
    hasRedBracelet: true,
    logoMat,
  });
  hero.root.position.set(0.45, 0, -1.15);
  hero.root.rotation.y = THREE.MathUtils.degToRad(160);
  hero.pivots.hip.position.y -= 0.025;
  hero.pivots.hip.rotation.x = THREE.MathUtils.degToRad(8);
  hero.pivots.head.rotation.set(THREE.MathUtils.degToRad(-6), THREE.MathUtils.degToRad(14), 0);
  hero.pivots.shoulder_l.rotation.set(THREE.MathUtils.degToRad(-22), 0, THREE.MathUtils.degToRad(16));
  hero.pivots.elbow_l.rotation.x = THREE.MathUtils.degToRad(-30);
  hero.pivots.shoulder_r.rotation.set(THREE.MathUtils.degToRad(16), 0, THREE.MathUtils.degToRad(-18));
  hero.pivots.elbow_r.rotation.x = THREE.MathUtils.degToRad(-26);
  hero.pivots.hip_l.rotation.x = THREE.MathUtils.degToRad(-16);
  hero.pivots.knee_l.rotation.x = THREE.MathUtils.degToRad(16);
  hero.pivots.hip_r.rotation.x = THREE.MathUtils.degToRad(14);
  hero.pivots.knee_r.rotation.x = THREE.MathUtils.degToRad(14);
  scene.add(hero.root);

  const heroBadge = createLevelBadge('900', 0.36);
  heroBadge.position.set(0.45, 1.56, -1.15);
  scene.add(heroBadge);

  const rng = mulberry32(505);
  const shirtPalette = ['#EF4444', '#3B82F6', '#F59E0B', '#14B8A6', '#8B5CF6', '#F97316', '#EC4899', '#22C55E', '#6366F1', '#EAB308', '#0EA5E9'];
  const pantsPalette = ['#2E4A7D', '#334155', '#3F3F46', '#1E3A5F', '#475569'];
  const hairPalette = ['#1A1A20', '#4A2E1B', '#7C4A26', '#C27829', '#5C2E1F', '#2B2D42', '#9A3412', '#6B4423', '#D4A373', '#374151'];
  const shoePalette = ['#334155', '#2563EB', '#D97706', '#0D9488', '#E11D48', '#6D28D9'];
  const exprCycle = ['cheer', 'happy', 'shock', 'cheer', 'confident', 'panic'];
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
      const hColor = hStyle === 'elder_tufts' ? '#B8C0CC' : hairPalette[(idx * 3 + 1) % hairPalette.length];
      const allowStache = MUSTACHE_ALLOWED.has(hStyle);
      const fan = createCharacter({
        height: h,
        shirtHex: shirtPalette[idx % shirtPalette.length],
        pantsHex: pantsPalette[idx % pantsPalette.length],
        hairHex: hColor,
        shoeHex: shoePalette[idx % shoePalette.length],
        hairStyle: hStyle,
        expression: exprCycle[idx % exprCycle.length],
        hasHoodie: idx % 2 === 0,
        hasGlasses: idx % 4 === 1 || hStyle === 'elder_tufts',
        squareGlasses: idx % 8 === 5,
        hasMustache: hStyle === 'elder_tufts' || (allowStache && idx % 6 === 0),
        levelText: staggeredLevels[idx] || '',
        hairVar: rng() * 2 - 1,
      });
      fan.root.position.set(px, 0, pz);
      fan.root.rotation.y = THREE.MathUtils.degToRad(rng() * 32 - 16);
      fan.pivots.hip.rotation.x = THREE.MathUtils.degToRad(7 + rng() * 6);
      const armL = THREE.MathUtils.degToRad(-(105 + rng() * 45));
      const armR = THREE.MathUtils.degToRad(-(85 + rng() * 60));
      fan.pivots.shoulder_l.rotation.set(armL, 0, THREE.MathUtils.degToRad(16));
      fan.pivots.shoulder_r.rotation.set(armR, 0, THREE.MathUtils.degToRad(-16));
      fan.pivots.elbow_l.rotation.x = THREE.MathUtils.degToRad(-24);
      fan.pivots.elbow_r.rotation.x = THREE.MathUtils.degToRad(-24);
      const stride = THREE.MathUtils.degToRad(rng() * 56 - 28);
      fan.pivots.hip_l.rotation.x = stride;
      fan.pivots.hip_r.rotation.x = -stride;
      fan.pivots.knee_l.rotation.x = Math.max(0, -stride * 0.75);
      fan.pivots.knee_r.rotation.x = Math.max(0, stride * 0.75);
      fan.baseArmL = armL;
      fan.baseArmR = armR;
      fan.phase = rng() * Math.PI * 2;
      scene.add(fan.root);
      crowd.push(fan);
      idx++;
    }
  }

  const sx = 48.0;
  const stageFloorMat = makeToonMat('#DCE4EE');
  const stageWallMat = makeBrickMat('#EACAA6', '#D9B691', '#B59479', 3.5, 2.2);
  scene.add(makeBox(8, 0.2, 8, stageFloorMat, [sx, -0.1, 0], false, true));
  scene.add(makeBox(8, 4.4, 0.3, stageWallMat, [sx, 2.2, -2.4], false, true));

  const heroFront = createCharacter({
    height: 1.28,
    shirtHex: '#565E6C',
    pantsHex: '#324B74',
    hairHex: '#14151D',
    skinHex: '#FFFFFF',
    shoeHex: '#2D3440',
    hairStyle: 'hero_signature',
    expression: 'confident',
    hasHoodie: true,
    hasRedBracelet: true,
    logoMat,
  });
  heroFront.root.position.set(sx, 0, 0);
  heroFront.root.rotation.y = THREE.MathUtils.degToRad(-16);
  heroFront.pivots.head.rotation.y = THREE.MathUtils.degToRad(10);
  heroFront.pivots.shoulder_l.rotation.set(THREE.MathUtils.degToRad(-10), 0, THREE.MathUtils.degToRad(10));
  heroFront.pivots.elbow_l.rotation.x = THREE.MathUtils.degToRad(-18);
  heroFront.pivots.shoulder_r.rotation.set(THREE.MathUtils.degToRad(8), 0, THREE.MathUtils.degToRad(-12));
  heroFront.pivots.elbow_r.rotation.x = THREE.MathUtils.degToRad(-22);
  scene.add(heroFront.root);

  const camAlley = new THREE.PerspectiveCamera(46, 16 / 9, 0.1, 450);
  camAlley.position.set(-0.16, 0.90, 1.68);
  camAlley.lookAt(0.12, 1.72, -10.2);

  const camFace = new THREE.PerspectiveCamera(28, 16 / 9, 0.1, 100);
  camFace.position.set(sx - 0.22, 1.04, 1.95);
  camFace.lookAt(sx, 0.98, 0);

  const camFull = new THREE.PerspectiveCamera(32, 16 / 9, 0.1, 100);
  camFull.position.set(sx - 0.50, 0.78, 3.45);
  camFull.lookAt(sx, 0.70, 0);

  const camCrowd = new THREE.PerspectiveCamera(35, 16 / 9, 0.1, 200);
  camCrowd.position.set(0.10, 1.12, -3.25);
  camCrowd.lookAt(0.15, 0.94, -7.2);

  const seekToFrame = (f) => {
    const t = f / 24.0;
    hero.pivots.hip.position.y = 0.465 + Math.sin(t * 4.0) * 0.014;
    hero.pivots.head.rotation.z = Math.sin(t * 2.5) * 0.035;
    for (let i = 0; i < crowd.length; i++) {
      const fan = crowd[i];
      const wave = Math.sin(t * 8.0 + fan.phase);
      fan.root.position.y = Math.max(0, wave) * 0.055;
      fan.pivots.shoulder_l.rotation.x = fan.baseArmL + wave * 0.22;
      fan.pivots.shoulder_r.rotation.x = fan.baseArmR - wave * 0.22;
    }
    camAlley.position.z = 1.68 - (f / 120.0) * 0.28;
    camAlley.lookAt(0.12, 1.72, -10.2);
  };

  return {
    scene,
    buildMs: Math.round(performance.now() - t0),
    glbLoaded: { skyscrapers: skyTmpls.length, crowdCount: crowd.length },
    views: [
      { id: 'shot_05_alley_hero', camera: camAlley, beforeRender: () => setAlleySun(0, -4) },
      { id: 'shot_05_hero_face', camera: camFace, beforeRender: () => setStageSun(sx, 0) },
      { id: 'shot_05_hero_full', camera: camFull, beforeRender: () => setStageSun(sx, 0) },
      { id: 'shot_05_crowd_closeup', camera: camCrowd, beforeRender: () => setAlleySun(0, -6) },
    ],
    seekToFrame,
  };
}
