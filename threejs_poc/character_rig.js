import * as THREE from 'three';
import {
  INK_HEX,
  getOutlineMaterial,
  makeOutlineGeometry,
  makeToonMat,
  createLevelBadge,
} from './toon_materials.js';

export const EXPRESSION_STATES = ['neutral', 'happy', 'cheer', 'awkward', 'panic', 'shock', 'confident'];
export const CROWD_HAIR_STYLES = [
  'short_crop',
  'side_part_bob',
  'elder_tufts',
  'long_bob',
  'twin_buns',
  'high_ponytail',
  'curly_cap',
  'wavy_curtains',
  'buzz_cut',
  'top_bun',
];

// Wide marshmallow head proportions (~16% wider than tall, fuller lower cheeks — eliminates "potato/egg" shape)
const HEAD_RX = 0.228;
const HEAD_RY = 0.196;
const HEAD_RZ = 0.205;
const HEAD_YC = 0.200;

// Sculpted A-line hoodie profile (y, rx, rz) at height scale = 1.0
const TORSO_PROFILE = [
  [0.000, 0.142, 0.090],
  [0.036, 0.156, 0.098],
  [0.115, 0.154, 0.095],
  [0.215, 0.148, 0.091],
  [0.310, 0.140, 0.085],
  [0.365, 0.112, 0.072],
  [0.392, 0.076, 0.062],
];

const _geomCache = new Map();
const _outlineCache = new Map();
const _faceMatCache = new Map();

function cachedGeom(key, builder) {
  if (_geomCache.has(key)) return _geomCache.get(key);
  const g = builder();
  _geomCache.set(key, g);
  return g;
}

function cachedOutlineGeom(key, srcGeom, thickness) {
  const oKey = `${key}_out_${thickness.toFixed(4)}`;
  if (_outlineCache.has(oKey)) return _outlineCache.get(oKey);
  const g = makeOutlineGeometry(srcGeom, thickness);
  _outlineCache.set(oKey, g);
  return g;
}

function evalTorsoRadii(y) {
  if (y <= TORSO_PROFILE[0][0]) return [TORSO_PROFILE[0][1], TORSO_PROFILE[0][2]];
  for (let i = 0; i < TORSO_PROFILE.length - 1; i++) {
    const [y0, rx0, rz0] = TORSO_PROFILE[i];
    const [y1, rx1, rz1] = TORSO_PROFILE[i + 1];
    if (y >= y0 && y <= y1) {
      const t = (y - y0) / Math.max(y1 - y0, 1e-6);
      return [rx0 + (rx1 - rx0) * t, rz0 + (rz1 - rz0) * t];
    }
  }
  const last = TORSO_PROFILE[TORSO_PROFILE.length - 1];
  return [last[1], last[2]];
}

function marshmallowPoint(theta, phi, extra = 0) {
  // theta: azimuth around Y (0 = +Z front, +PI/2 = +X character-left), phi: polar from +Y top pole (0..PI)
  const sp = Math.sin(phi);
  const cp = Math.cos(phi);
  // Subtle lower-cheek marshmallow fullness for phi > PI/2 (lower half of face)
  const cheekBoost = cp < 0 ? 1.0 + 0.045 * Math.sin(Math.min(1, -cp) * Math.PI) : 1.0;
  const rx = (HEAD_RX + extra) * cheekBoost;
  const ry = HEAD_RY + extra;
  const rz = (HEAD_RZ + extra) * (1.0 + (cheekBoost - 1.0) * 0.5);
  return new THREE.Vector3(
    rx * sp * Math.sin(theta),
    HEAD_YC + ry * cp,
    rz * sp * Math.cos(theta),
  );
}

/**
 * Helper to create a cel-shaded mesh with a non-shadow-casting #240C78 indigo outline child.
 */
function makeOutlinedPart(geomKey, geom, mat, outlineThickness = 0.0085, castShadow = true) {
  const mesh = new THREE.Mesh(geom, mat);
  mesh.castShadow = castShadow;
  mesh.receiveShadow = true;
  if (outlineThickness > 0) {
    const outGeom = cachedOutlineGeom(geomKey, geom, outlineThickness);
    const outMesh = new THREE.Mesh(outGeom, getOutlineMaterial(INK_HEX));
    outMesh.castShadow = false;
    outMesh.receiveShadow = false;
    mesh.add(outMesh);
  }
  return mesh;
}

function buildMarshmallowHeadGeom() {
  const uSegs = 32;
  const vSegs = 20;
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let iv = 0; iv <= vSegs; iv++) {
    const v = iv / vSegs;
    const phi = v * Math.PI;
    for (let iu = 0; iu <= uSegs; iu++) {
      const u = iu / uSegs;
      const theta = (u - 0.5) * Math.PI * 2;
      const p = marshmallowPoint(theta, phi, 0);
      positions.push(p.x, p.y, p.z);
      uvs.push(u, 1 - v);
    }
  }
  for (let iv = 0; iv < vSegs; iv++) {
    for (let iu = 0; iu < uSegs; iu++) {
      const a = iv * (uSegs + 1) + iu;
      const b = a + 1;
      const c = a + (uSegs + 1);
      const d = c + 1;
      indices.push(a, c, b, b, c, d);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

function buildTorsoGeom() {
  const segs = 24;
  const sampleYs = [0.000, 0.012, 0.028, 0.052, 0.095, 0.145, 0.195, 0.245, 0.295, 0.332, 0.358, 0.376, 0.392];
  const positions = [];
  const indices = [];

  for (let r = 0; r < sampleYs.length; r++) {
    const y = sampleYs[r];
    let [rx, rz] = evalTorsoRadii(y);
    if (r === 0) { rx *= 0.88; rz *= 0.88; }
    if (r === sampleYs.length - 1) { rx *= 0.84; rz *= 0.84; }
    for (let i = 0; i <= segs; i++) {
      const ang = (i / segs) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      const x = rx * Math.sign(ca) * (Math.abs(ca) ** 0.88);
      const z = rz * Math.sign(sa) * (Math.abs(sa) ** 0.88);
      positions.push(x, y, z);
    }
  }

  for (let r = 0; r < sampleYs.length - 1; r++) {
    for (let i = 0; i < segs; i++) {
      const a = r * (segs + 1) + i;
      const b = a + 1;
      const c = a + (segs + 1);
      const d = c + 1;
      indices.push(a, c, b, b, c, d);
    }
  }
  const botCenter = positions.length / 3;
  positions.push(0, -0.004, 0);
  const topCenter = positions.length / 3;
  positions.push(0, 0.396, 0);
  for (let i = 0; i < segs; i++) {
    indices.push(botCenter, i, i + 1);
    const tBase = (sampleYs.length - 1) * (segs + 1);
    indices.push(topCenter, tBase + i + 1, tBase + i);
  }

  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

function buildCurvedFacePatchGeom() {
  const nx = 12;
  const ny = 12;
  const maxTheta = THREE.MathUtils.degToRad(44);
  const minPhi = THREE.MathUtils.degToRad(52);
  const maxPhi = THREE.MathUtils.degToRad(128);
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let iy = 0; iy <= ny; iy++) {
    const v = iy / ny; // 0 = bottom (maxPhi), 1 = top (minPhi)
    const phi = maxPhi + (minPhi - maxPhi) * v;
    for (let ix = 0; ix <= nx; ix++) {
      const u = ix / nx; // 0 = viewer left (-X), 1 = viewer right (+X)
      const theta = (u - 0.5) * 2 * maxTheta;
      const p = marshmallowPoint(theta, phi, 0.0048);
      positions.push(p.x, p.y, p.z);
      uvs.push(u, v);
    }
  }
  for (let iy = 0; iy < ny; iy++) {
    for (let ix = 0; ix < nx; ix++) {
      const a = iy * (nx + 1) + ix;
      const b = a + 1;
      const c = a + (nx + 1);
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

/**
 * Curved hoodie decal patch hugging the exact lofted hoodie torso.
 * Front (+Z): xCenter = +0.062 places the smaller emblem cleanly on the Hero's left chest (heart area).
 * Back (-Z): xCenter = 0.0 places the large emblem centered across the back.
 */
function buildCurvedHoodieLogoGeom(size, xCenter, yCenter, isBack, offset = 0.0046) {
  const nx = 10;
  const ny = 10;
  const half = size * 0.5;
  const signZ = isBack ? -1 : 1;
  const expInv = 2.0 / 0.88;
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let iy = 0; iy <= ny; iy++) {
    const v = iy / ny;
    const yLocal = yCenter - half + size * v;
    const [rx, rz] = evalTorsoRadii(yLocal);
    for (let ix = 0; ix <= nx; ix++) {
      const u = ix / nx;
      // Front (+Z): viewer left is -X (u=0) -> viewer right is +X (u=1)
      // Back (-Z): viewer left is +X (u=0) -> viewer right is -X (u=1)
      const xLocal = isBack ? (xCenter + half - size * u) : (xCenter - half + size * u);
      const ratio = Math.min(0.95, Math.abs(xLocal) / Math.max(rx, 1e-5));
      const zSurf = rz * ((1.0 - (ratio ** expInv)) ** (0.88 * 0.5));
      const zLocal = signZ * (zSurf + offset);
      positions.push(xLocal, yLocal, zLocal);
      uvs.push(u, v);
    }
  }
  for (let iy = 0; iy < ny; iy++) {
    for (let ix = 0; ix < nx; ix++) {
      const a = iy * (nx + 1) + ix;
      const b = a + 1;
      const c = a + (nx + 1);
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

function buildBezierLockGeom(rootArr, tipArr, bendArr, baseR, segs = 10, rings = 7) {
  const p0 = new THREE.Vector3(...rootArr);
  const p2 = new THREE.Vector3(...tipArr);
  const p1 = p0.clone().add(p2).multiplyScalar(0.5).add(new THREE.Vector3(...bendArr));
  const chord = p2.clone().sub(p0).normalize();
  const ref = Math.abs(chord.y) < 0.85 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);

  const positions = [];
  const indices = [];

  for (let k = 0; k < rings; k++) {
    const t = k / (rings - 1);
    const mt = 1 - t;
    const pos = p0.clone().multiplyScalar(mt * mt)
      .add(p1.clone().multiplyScalar(2 * mt * t))
      .add(p2.clone().multiplyScalar(t * t));
    const tan = p1.clone().sub(p0).multiplyScalar(2 * mt)
      .add(p2.clone().sub(p1).multiplyScalar(2 * t));
    if (tan.lengthSq() < 1e-8) tan.copy(chord);
    else tan.normalize();

    const side = new THREE.Vector3().crossVectors(tan, ref);
    if (side.lengthSq() < 1e-8) side.crossVectors(tan, new THREE.Vector3(0, 0, 1));
    side.normalize();
    const binorm = new THREE.Vector3().crossVectors(side, tan).normalize();

    const r = baseR * Math.max(0.06, (1 - t) ** 0.72) * (k === 0 ? 0.92 : 1.0);
    for (let i = 0; i <= segs; i++) {
      const ang = (i / segs) * Math.PI * 2;
      const v = pos.clone()
        .addScaledVector(side, r * 1.15 * Math.cos(ang))
        .addScaledVector(binorm, r * 0.82 * Math.sin(ang));
      positions.push(v.x, v.y, v.z);
    }
  }
  for (let k = 0; k < rings - 1; k++) {
    for (let i = 0; i < segs; i++) {
      const a = k * (segs + 1) + i;
      const b = a + 1;
      const c = a + (segs + 1);
      const d = c + 1;
      indices.push(a, c, b, b, c, d);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

function buildFittedScalpGeom(phiFn, thickness = 0.015, segs = 28, rings = 7) {
  const positions = [];
  const indices = [];

  for (let r = 0; r <= rings; r++) {
    const frac = r / rings;
    const rimT = r === rings ? thickness * 0.52 : thickness;
    for (let s = 0; s <= segs; s++) {
      const th = (s / segs) * Math.PI * 2;
      const phi = phiFn(th) * frac;
      const p = marshmallowPoint(th, phi, rimT);
      positions.push(p.x, p.y, p.z);
    }
  }
  for (let r = 0; r < rings; r++) {
    for (let s = 0; s < segs; s++) {
      const a = r * (segs + 1) + s;
      const b = a + 1;
      const c = a + (segs + 1);
      const d = c + 1;
      indices.push(a, c, b, b, c, d);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

/**
 * Exact "In Your Shoes" Hero V-crest hair:
 * - Pure white skull on back & sides
 * - Sharp widow's-peak V hairline on top-front forehead
 * - 2 chunky sweeping cartoon spikes rising cleanly ~6.5cm above the crown
 */
function buildHeroHairGroup(hairMat, outlineT) {
  const group = new THREE.Group();

  // 1) Widow's-peak V-tapered top-front crown patch
  const vCapGeom = cachedGeom('hero_vcap', () => {
    const nu = 10;
    const nv = 10;
    const thick = 0.016;
    const positions = [];
    const indices = [];
    for (let iv = 0; iv <= nv; iv++) {
      const v = iv / nv; // 0 = front forehead V-point, 1 = top-back crown edge (leaves back white!)
      const phiZ = THREE.MathUtils.degToRad(50 - 70 * v); // +50 deg forward down to -20 deg behind crown
      const halfX = THREE.MathUtils.degToRad(4 + 34 * (Math.sin(v * Math.PI) ** 0.65));
      for (let iu = 0; iu <= nu; iu++) {
        const u = (iu / nu) * 2 - 1;
        const angX = u * halfX;
        const sx = Math.sin(angX);
        const sz = Math.cos(angX) * Math.sin(phiZ);
        const sy = Math.cos(angX) * Math.cos(phiZ);
        const boost = 0.014 * (1 - u * u) * Math.sin(v * Math.PI);
        const edge = (iu === 0 || iu === nu || iv === 0 || iv === nv) ? 0.35 : 1.0;
        const t = (thick + boost) * edge;
        positions.push(
          (HEAD_RX + t) * sx,
          HEAD_YC + (HEAD_RY + t) * sy,
          (HEAD_RZ + t) * sz,
        );
      }
    }
    for (let iv = 0; iv < nv; iv++) {
      for (let iu = 0; iu < nu; iu++) {
        const a = iv * (nu + 1) + iu;
        const b = a + 1;
        const c = a + (nu + 1);
        const d = c + 1;
        indices.push(a, b, c, b, d, c);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    g.setIndex(indices);
    g.computeVertexNormals();
    return g;
  });
  group.add(makeOutlinedPart('hero_vcap', vCapGeom, hairMat, outlineT * 0.85));

  // 2) Two chunky, sweeping protagonist cartoon spikes curving gracefully up-and-right (viewer right = +X)
  const spike1 = cachedGeom('hero_spike_main', () =>
    buildBezierLockGeom([-0.015, HEAD_YC + HEAD_RY - 0.012, 0.048], [0.088, HEAD_YC + HEAD_RY + 0.074, 0.032], [0.012, 0.028, 0.018], 0.052)
  );
  const spike2 = cachedGeom('hero_spike_sub', () =>
    buildBezierLockGeom([-0.052, HEAD_YC + HEAD_RY - 0.018, 0.022], [-0.022, HEAD_YC + HEAD_RY + 0.058, 0.008], [-0.026, 0.022, 0.010], 0.042)
  );
  const spike3 = cachedGeom('hero_spike_back', () =>
    buildBezierLockGeom([0.038, HEAD_YC + HEAD_RY - 0.018, -0.008], [0.102, HEAD_YC + HEAD_RY + 0.042, -0.028], [0.022, 0.016, -0.004], 0.038)
  );
  group.add(makeOutlinedPart('hero_spike_main', spike1, hairMat, outlineT * 0.85));
  group.add(makeOutlinedPart('hero_spike_sub', spike2, hairMat, outlineT * 0.80));
  group.add(makeOutlinedPart('hero_spike_back', spike3, hairMat, outlineT * 0.80));

  return group;
}

function buildCrowdHairGroup(style, hairMat, outlineT) {
  const group = new THREE.Group();

  if (style === 'elder_tufts') {
    const puffG = cachedGeom('hair_elder_puff', () => new THREE.SphereGeometry(0.056, 12, 8));
    for (const sx of [-1, 1]) {
      const m1 = makeOutlinedPart('hair_elder_puff', puffG, hairMat, outlineT * 0.8);
      m1.position.set(sx * (HEAD_RX + 0.004), HEAD_YC + 0.042, -0.015);
      m1.scale.set(0.82, 1.15, 1.10);
      group.add(m1);
    }
    return group;
  }

  const phiMap = {
    short_crop: (th) => THREE.MathUtils.degToRad(74 - 24 * Math.max(0, Math.cos(th)) + 15 * Math.max(0, -Math.cos(th))),
    side_part_bob: (th) => {
      const front = Math.max(0, Math.cos(th));
      const asym = 0.5 + 0.5 * Math.sin(th + 0.6);
      return THREE.MathUtils.degToRad(82 - 26 * front + 10 * front * asym + 18 * Math.max(0, -Math.cos(th)));
    },
    long_bob: (th) => THREE.MathUtils.degToRad(108 - 52 * (Math.max(0, Math.cos(th)) ** 1.4) + 12 * Math.max(0, -Math.cos(th))),
    twin_buns: (th) => THREE.MathUtils.degToRad(78 - 26 * Math.max(0, Math.cos(th)) + 14 * Math.max(0, -Math.cos(th))),
    high_ponytail: (th) => THREE.MathUtils.degToRad(76 - 24 * Math.max(0, Math.cos(th)) + 14 * Math.max(0, -Math.cos(th))),
    curly_cap: (th) => THREE.MathUtils.degToRad(72 - 22 * Math.max(0, Math.cos(th)) + 14 * Math.max(0, -Math.cos(th))),
    wavy_curtains: (th) => {
      const front = Math.max(0, Math.cos(th));
      return THREE.MathUtils.degToRad(88 - 24 * front - 14 * (front ** 4) + 14 * Math.max(0, -Math.cos(th)));
    },
    buzz_cut: (th) => THREE.MathUtils.degToRad(64 - 18 * Math.max(0, Math.cos(th)) + 14 * Math.max(0, -Math.cos(th))),
    top_bun: (th) => THREE.MathUtils.degToRad(74 - 22 * Math.max(0, Math.cos(th)) + 14 * Math.max(0, -Math.cos(th))),
  };

  const fn = phiMap[style] || phiMap.short_crop;
  const thick = style === 'buzz_cut' ? 0.010 : 0.016;
  const capGeom = cachedGeom(`hair_cap_${style}`, () => buildFittedScalpGeom(fn, thick));
  group.add(makeOutlinedPart(`hair_cap_${style}`, capGeom, hairMat, outlineT * 0.85));

  if (style === 'twin_buns') {
    const bunG = cachedGeom('hair_bun', () => new THREE.SphereGeometry(0.064, 12, 10));
    for (const sx of [-1, 1]) {
      const b = makeOutlinedPart('hair_bun', bunG, hairMat, outlineT * 0.8);
      b.position.set(sx * 0.195, HEAD_YC + 0.145, -0.045);
      group.add(b);
    }
  } else if (style === 'top_bun') {
    const bunG = cachedGeom('hair_bun', () => new THREE.SphereGeometry(0.064, 12, 10));
    const b = makeOutlinedPart('hair_bun', bunG, hairMat, outlineT * 0.8);
    b.position.set(0, HEAD_YC + HEAD_RY + 0.040, -0.045);
    b.scale.set(1.08, 0.92, 1.08);
    group.add(b);
  } else if (style === 'high_ponytail') {
    const ponyG = cachedGeom('hair_ponytail', () =>
      buildBezierLockGeom([0, HEAD_YC + 0.135, -0.165], [0, HEAD_YC - 0.025, -0.295], [0, 0.048, -0.075], 0.052)
    );
    group.add(makeOutlinedPart('hair_ponytail', ponyG, hairMat, outlineT * 0.8));
  } else if (style === 'curly_cap') {
    const curlG = cachedGeom('hair_curl_puff', () => new THREE.SphereGeometry(0.054, 10, 8));
    const coords = [
      [-0.13, HEAD_YC + 0.145, 0.05],
      [0.0, HEAD_YC + 0.172, 0.08],
      [0.13, HEAD_YC + 0.145, 0.05],
      [-0.12, HEAD_YC + 0.162, -0.07],
      [0.12, HEAD_YC + 0.162, -0.07],
      [0.0, HEAD_YC + 0.195, -0.01],
    ];
    for (const [cx, cy, cz] of coords) {
      const m = makeOutlinedPart('hair_curl_puff', curlG, hairMat, outlineT * 0.72);
      m.position.set(cx, cy, cz);
      m.scale.set(1.05, 0.88, 1.05);
      group.add(m);
    }
  }
  return group;
}

/**
 * Authentic "In Your Shoes" / TOI 2D comic face expressions (wide-spaced matte-black eyes,
 * thin arched brows cleanly higher on forehead, lower friendly smile, ZERO blush/anime sparkles).
 */
function getFaceMaterial(state) {
  if (_faceMatCache.has(state)) return _faceMatCache.get(state);

  const S = 512;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, S, S);

  const ink = '#140A38';
  const lx = S * 0.30;
  const rx = S * 0.70;
  const ey = S * 0.50;
  const my = S * 0.72;

  ctx.strokeStyle = ink;
  ctx.fillStyle = ink;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  const drawOvalEye = (cx, cy, erx, ery) => {
    ctx.beginPath();
    ctx.ellipse(cx, cy, erx, ery, 0, 0, Math.PI * 2);
    ctx.fill();
  };

  if (state === 'neutral') {
    drawOvalEye(lx, ey, S * 0.052, S * 0.072);
    drawOvalEye(rx, ey, S * 0.052, S * 0.072);
    ctx.lineWidth = 11;
    ctx.beginPath(); ctx.quadraticCurveTo(lx, ey - 86, lx + 28, ey - 74); ctx.moveTo(lx - 30, ey - 72); ctx.quadraticCurveTo(lx, ey - 88, lx + 28, ey - 74); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 28, ey - 74); ctx.quadraticCurveTo(rx, ey - 88, rx + 30, ey - 72); ctx.stroke();
    ctx.lineWidth = 11;
    ctx.beginPath(); ctx.arc(S * 0.50, my - 22, 46, Math.PI * 0.22, Math.PI * 0.78); ctx.stroke();
  } else if (state === 'confident') {
    // Authentic clean friendly-confident comic face: large wide-spaced matte-black eyes, thin arched brows, smooth smile
    drawOvalEye(lx, ey, S * 0.054, S * 0.074);
    drawOvalEye(rx, ey, S * 0.054, S * 0.074);
    ctx.lineWidth = 10.5;
    ctx.beginPath(); ctx.moveTo(lx - 34, ey - 78); ctx.quadraticCurveTo(lx - 2, ey - 96, lx + 30, ey - 76); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 30, ey - 76); ctx.quadraticCurveTo(rx + 2, ey - 96, rx + 34, ey - 78); ctx.stroke();
    ctx.lineWidth = 11;
    ctx.beginPath(); ctx.arc(S * 0.50, my - 34, 58, Math.PI * 0.18, Math.PI * 0.80); ctx.stroke();
  } else if (state === 'happy') {
    ctx.lineWidth = 13;
    ctx.beginPath(); ctx.arc(lx, ey + 14, 34, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey + 14, 34, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.lineWidth = 10;
    ctx.beginPath(); ctx.arc(lx, ey - 58, 28, Math.PI * 1.2, Math.PI * 1.8); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey - 58, 28, Math.PI * 1.2, Math.PI * 1.8); ctx.stroke();
    ctx.lineWidth = 12;
    ctx.beginPath(); ctx.arc(S * 0.50, my - 30, 52, Math.PI * 0.16, Math.PI * 0.84); ctx.stroke();
  } else if (state === 'cheer') {
    ctx.lineWidth = 13;
    ctx.beginPath(); ctx.arc(lx, ey + 10, 32, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey + 10, 32, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.lineWidth = 10;
    ctx.beginPath(); ctx.moveTo(lx - 30, ey - 68); ctx.lineTo(lx + 24, ey - 80); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 24, ey - 80); ctx.lineTo(rx + 30, ey - 68); ctx.stroke();
    // Wide open comic D-mouth
    ctx.fillStyle = ink;
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 4, 74, 52, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#E0484F';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 24, 54, 28, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my - 24, 54, 12, 0, 0, Math.PI * 2); ctx.fill();
  } else if (state === 'shock') {
    drawOvalEye(lx, ey, S * 0.062, S * 0.082);
    drawOvalEye(rx, ey, S * 0.062, S * 0.082);
    ctx.lineWidth = 10.5;
    ctx.beginPath(); ctx.arc(lx, ey - 66, 32, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey - 66, 32, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.fillStyle = ink;
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 4, 38, 48, 0, 0, Math.PI * 2); ctx.fill();
  } else if (state === 'panic') {
    for (const cx of [lx, rx]) {
      ctx.fillStyle = ink;
      ctx.beginPath(); ctx.ellipse(cx, ey, 50, 56, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath(); ctx.ellipse(cx, ey, 40, 46, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = ink;
      ctx.beginPath(); ctx.ellipse(cx, ey, 13, 16, 0, 0, Math.PI * 2); ctx.fill();
    }
    ctx.lineWidth = 11;
    ctx.beginPath(); ctx.moveTo(lx - 36, ey - 72); ctx.lineTo(lx + 26, ey - 90); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 26, ey - 90); ctx.lineTo(rx + 36, ey - 72); ctx.stroke();
    ctx.fillStyle = ink;
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 8, 56, 54, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#E0484F';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 24, 40, 30, 0, 0, Math.PI * 2); ctx.fill();
  } else { // awkward
    drawOvalEye(lx, ey + 6, S * 0.050, S * 0.064);
    drawOvalEye(rx, ey + 6, S * 0.050, S * 0.064);
    ctx.lineWidth = 12;
    ctx.beginPath(); ctx.moveTo(lx - 36, ey - 32); ctx.lineTo(lx + 34, ey - 32); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 34, ey - 32); ctx.lineTo(rx + 36, ey - 32); ctx.stroke();
    ctx.lineWidth = 10;
    ctx.beginPath(); ctx.moveTo(S * 0.40, my); ctx.quadraticCurveTo(S * 0.50, my - 12, S * 0.60, my + 6); ctx.stroke();
    ctx.fillStyle = '#58C4FF';
    ctx.beginPath(); ctx.ellipse(S * 0.85, S * 0.30, 12, 22, 0, 0, Math.PI * 2); ctx.fill();
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;

  const mat = new THREE.MeshBasicMaterial({
    map: tex,
    transparent: true,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -2,
    polygonOffsetUnits: -2,
  });
  _faceMatCache.set(state, mat);
  return mat;
}

function buildGlassesGroup(square = false) {
  const g = new THREE.Group();
  const mat = getOutlineMaterial(INK_HEX);
  const gz = HEAD_RZ + 0.010;
  const gy = HEAD_YC + 0.002;
  const rimG = cachedGeom(square ? 'glass_rim_sq' : 'glass_rim_rd', () =>
    new THREE.TorusGeometry(square ? 0.056 : 0.050, 0.0065, 8, square ? 4 : 20)
  );
  for (const sx of [-1, 1]) {
    const rim = new THREE.Mesh(rimG, mat);
    rim.position.set(sx * 0.072, gy, gz);
    if (square) rim.rotation.z = Math.PI * 0.25;
    rim.castShadow = false;
    g.add(rim);
  }
  const brG = cachedGeom('glass_bridge', () => new THREE.BoxGeometry(0.054, 0.009, 0.009));
  const br = new THREE.Mesh(brG, mat);
  br.position.set(0, gy, gz);
  br.castShadow = false;
  g.add(br);
  return g;
}

/**
 * Create a slender stylized "In Your Shoes" character rig in Three.js.
 * Coordinate convention: +Y up, +Z front (facing camera), +X character-left (heart side).
 */
export function createCharacter(opts = {}) {
  const {
    height = 1.25,
    shirtHex = '#4A505C',
    pantsHex = '#324B74',
    hairHex = '#141624',
    skinHex = '#FFFFFF',
    shoeHex = '#2A303C',
    hairStyle = 'hero_signature',
    expression = 'confident',
    hasHoodie = true,
    hasRedBracelet = false,
    hasGlasses = false,
    squareGlasses = false,
    hasMustache = false,
    logoMat = null,
    levelText = '',
    hairVar = 0,
  } = opts;

  const s = height / 1.25;
  const outlineT = 0.0085;

  const skinMat = makeToonMat(skinHex);
  const shirtMat = makeToonMat(shirtHex);
  const pocketColor = new THREE.Color(shirtHex).multiplyScalar(0.86).getStyle();
  const pocketMat = makeToonMat(pocketColor);
  const pantsMat = makeToonMat(pantsHex);
  const hairMat = makeToonMat(hairHex);
  const shoeMat = makeToonMat(shoeHex);
  const soleMat = makeToonMat('#F8FAFC');
  const stringMat = makeToonMat('#E2E8F0');

  const root = new THREE.Group();
  root.scale.setScalar(s);

  const hip = new THREE.Group();
  hip.position.set(0, 0.49, 0);
  root.add(hip);

  // Sculpted hoodie torso
  const torsoGeom = cachedGeom('char_torso', buildTorsoGeom);
  hip.add(makeOutlinedPart('char_torso', torsoGeom, shirtMat, outlineT));

  if (hasHoodie) {
    const hemGeom = cachedGeom('char_hem', () => {
      const g = new THREE.TorusGeometry(0.122, 0.017, 10, 22);
      g.rotateX(Math.PI * 0.5);
      g.scale(1.16, 1.0, 0.74);
      return g;
    });
    const hem = makeOutlinedPart('char_hem', hemGeom, pocketMat, outlineT * 0.65);
    hem.position.set(0, 0.015, 0);
    hip.add(hem);

    const pocketGeom = cachedGeom('char_pocket', () => new THREE.BoxGeometry(0.175, 0.095, 0.032));
    const pocket = makeOutlinedPart('char_pocket', pocketGeom, pocketMat, outlineT * 0.6);
    pocket.position.set(0, 0.086, 0.082);
    hip.add(pocket);

    const hoodGeom = cachedGeom('char_hood', () => {
      const g = new THREE.SphereGeometry(0.115, 16, 12);
      g.scale(1.02, 0.52, 0.58);
      return g;
    });
    const hood = makeOutlinedPart('char_hood', hoodGeom, shirtMat, outlineT * 0.8);
    hood.position.set(0, 0.348, -0.078);
    hood.rotation.x = THREE.MathUtils.degToRad(16);
    hip.add(hood);

    const collarGeom = cachedGeom('char_collar', () => {
      const g = new THREE.TorusGeometry(0.082, 0.024, 10, 20);
      g.rotateX(Math.PI * 0.5);
      return g;
    });
    const collar = makeOutlinedPart('char_collar', collarGeom, shirtMat, outlineT * 0.65);
    collar.position.set(0, 0.382, -0.008);
    collar.rotation.x = THREE.MathUtils.degToRad(-10);
    hip.add(collar);

    // Slim centered drawstrings (x = ±0.026) cleanly clear of the heart-area left-chest logo (+0.062)
    const strGeom = cachedGeom('char_string', () => new THREE.CapsuleGeometry(0.0046, 0.062, 4, 8));
    for (const sx of [-1, 1]) {
      const st = makeOutlinedPart('char_string', strGeom, stringMat, 0.0022);
      st.position.set(sx * 0.026, 0.332, 0.091);
      hip.add(st);
    }
  }

  // Hoodie logos: SMALL heart-area left-chest front logo (+X = +0.064) + LARGE centered back logo
  if (logoMat) {
    const frontLogoGeom = cachedGeom('char_front_logo_heart', () =>
      buildCurvedHoodieLogoGeom(0.076, 0.064, 0.258, false, 0.0048)
    );
    const frontLogo = new THREE.Mesh(frontLogoGeom, logoMat);
    frontLogo.castShadow = false;
    frontLogo.receiveShadow = true;
    hip.add(frontLogo);

    const backLogoGeom = cachedGeom('char_back_logo', () =>
      buildCurvedHoodieLogoGeom(0.228, 0.0, 0.178, true, 0.0048)
    );
    const backLogo = new THREE.Mesh(backLogoGeom, logoMat);
    backLogo.castShadow = false;
    backLogo.receiveShadow = true;
    hip.add(backLogo);
  }

  // Head pivot + wide marshmallow head
  const headPivot = new THREE.Group();
  headPivot.position.set(0, 0.388, 0);
  hip.add(headPivot);

  const headGeom = cachedGeom('char_head_marshmallow', buildMarshmallowHeadGeom);
  const headMesh = makeOutlinedPart('char_head_marshmallow', headGeom, skinMat, outlineT);
  headPivot.add(headMesh);

  // Curved face expression patch
  const faceGeom = cachedGeom('char_face_patch', buildCurvedFacePatchGeom);
  const faceMesh = new THREE.Mesh(faceGeom, getFaceMaterial(expression));
  faceMesh.castShadow = false;
  faceMesh.receiveShadow = false;
  headPivot.add(faceMesh);

  // Hair
  const hairGroup = hairStyle === 'hero_signature'
    ? buildHeroHairGroup(hairMat, outlineT)
    : buildCrowdHairGroup(hairStyle, hairMat, outlineT);
  if (hairStyle !== 'hero_signature') {
    hairGroup.scale.set(1 + 0.025 * hairVar, 1 + 0.025 * Math.abs(hairVar), 1);
    hairGroup.rotation.y = THREE.MathUtils.degToRad(5 * hairVar);
  }
  headPivot.add(hairGroup);

  if (hasGlasses) {
    headPivot.add(buildGlassesGroup(squareGlasses));
  }
  if (hasMustache) {
    const stG = cachedGeom('char_stache', () => new THREE.SphereGeometry(0.022, 10, 8));
    for (const sx of [-1, 1]) {
      const m = makeOutlinedPart('char_stache', stG, hairMat, outlineT * 0.45, false);
      m.position.set(sx * 0.032, HEAD_YC - 0.048, HEAD_RZ + 0.008);
      m.scale.set(1.85, 0.72, 0.65);
      headPivot.add(m);
    }
  }

  // Slender capsule arms + hands
  const pivots = { root, hip, head: headPivot };
  const upArmG = cachedGeom('char_up_arm', () => new THREE.CapsuleGeometry(0.038, 0.125, 6, 14));
  const loArmG = cachedGeom('char_lo_arm', () => new THREE.CapsuleGeometry(0.033, 0.118, 6, 14));
  const handG = cachedGeom('char_hand', () => new THREE.SphereGeometry(0.036, 14, 10));
  const braceG = cachedGeom('char_brace', () => new THREE.CylinderGeometry(0.039, 0.039, 0.026, 14));

  for (const [side, sx] of [['l', 1], ['r', -1]]) {
    const sh = new THREE.Group();
    sh.position.set(sx * 0.156, 0.330, 0);
    hip.add(sh);

    const ua = makeOutlinedPart('char_up_arm', upArmG, shirtMat, outlineT * 0.78);
    ua.position.set(0, -0.078, 0);
    sh.add(ua);

    const el = new THREE.Group();
    el.position.set(0, -0.155, 0);
    sh.add(el);

    const la = makeOutlinedPart('char_lo_arm', loArmG, shirtMat, outlineT * 0.78);
    la.position.set(0, -0.072, 0);
    el.add(la);

    const hd = makeOutlinedPart('char_hand', handG, skinMat, outlineT * 0.70);
    hd.position.set(0, -0.150, 0);
    el.add(hd);

    if (hasRedBracelet && side === 'r') {
      const br = makeOutlinedPart('char_brace', braceG, makeToonMat('#EF4444'), outlineT * 0.42);
      br.position.set(0, -0.122, 0);
      el.add(br);
    }

    pivots[`shoulder_${side}`] = sh;
    pivots[`elbow_${side}`] = el;
  }

  // Slender capsule jeans legs + sneakers
  const upLegG = cachedGeom('char_up_leg', () => new THREE.CapsuleGeometry(0.044, 0.185, 6, 14));
  const loLegG = cachedGeom('char_lo_leg', () => new THREE.CapsuleGeometry(0.039, 0.175, 6, 14));
  const shoeG = cachedGeom('char_shoe', () => new THREE.BoxGeometry(0.092, 0.064, 0.170));
  const soleG = cachedGeom('char_sole', () => new THREE.BoxGeometry(0.098, 0.022, 0.178));

  for (const [side, sx] of [['l', 1], ['r', -1]]) {
    const leg = new THREE.Group();
    leg.position.set(sx * 0.066, 0.015, 0);
    hip.add(leg);

    const ul = makeOutlinedPart('char_up_leg', upLegG, pantsMat, outlineT * 0.80);
    ul.position.set(0, -0.115, 0);
    leg.add(ul);

    const kn = new THREE.Group();
    kn.position.set(0, -0.225, 0);
    leg.add(kn);

    const ll = makeOutlinedPart('char_lo_leg', loLegG, pantsMat, outlineT * 0.80);
    ll.position.set(0, -0.105, 0);
    kn.add(ll);

    const sh = makeOutlinedPart('char_shoe', shoeG, shoeMat, outlineT * 0.78);
    sh.position.set(0, -0.226, 0.030);
    kn.add(sh);

    const so = makeOutlinedPart('char_sole', soleG, soleMat, outlineT * 0.45);
    so.position.set(0, -0.256, 0.032);
    kn.add(so);

    pivots[`hip_${side}`] = leg;
    pivots[`knee_${side}`] = kn;
  }

  let levelBadge = null;
  if (levelText) {
    levelBadge = createLevelBadge(levelText, 0.30);
    levelBadge.position.set(0, 0.54, 0);
    headPivot.add(levelBadge);
  }

  return { root, pivots, headMesh, faceMesh, levelBadge };
}
