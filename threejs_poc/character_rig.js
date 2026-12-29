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

// Clean rounded "In Your Shoes" head proportions (balanced cute marshmallow sphere, never tall potato)
const HEAD_RX = 0.214;
const HEAD_RY = 0.200;
const HEAD_RZ = 0.204;
const HEAD_YC = 0.202;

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

function headPoint(theta, phi, extra = 0) {
  const sp = Math.sin(phi);
  const cp = Math.cos(phi);
  const cheekBoost = cp < 0 ? 1.0 + 0.035 * Math.sin(Math.min(1, -cp) * Math.PI) : 1.0;
  const rx = (HEAD_RX + extra) * cheekBoost;
  const ry = HEAD_RY + extra;
  const rz = (HEAD_RZ + extra) * (1.0 + (cheekBoost - 1.0) * 0.45);
  return new THREE.Vector3(
    rx * sp * Math.sin(theta),
    HEAD_YC + ry * cp,
    rz * sp * Math.cos(theta),
  );
}

/**
 * Create a cel-shaded mesh with a crisp non-shadow-casting charcoal (#15151C) outline child.
 */
function makeOutlinedPart(geomKey, geom, mat, outlineThickness = 0.0078, castShadow = true) {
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
      const p = headPoint(theta, phi, 0);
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
  const minPhi = THREE.MathUtils.degToRad(50);
  const maxPhi = THREE.MathUtils.degToRad(130);
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let iy = 0; iy <= ny; iy++) {
    const v = iy / ny;
    const phi = maxPhi + (minPhi - maxPhi) * v;
    for (let ix = 0; ix <= nx; ix++) {
      const u = ix / nx;
      const theta = (u - 0.5) * 2 * maxTheta;
      const p = headPoint(theta, phi, 0.0048);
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

    const r = baseR * Math.max(0.05, (1 - t) ** 0.72) * (k === 0 ? 0.92 : 1.0);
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
      const p = headPoint(th, phi, rimT);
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
 * Exact "In Your Shoes" Hero hair (00:08, 00:20, 00:23, 00:28):
 * - Pure white skull on back & sides
 * - Sharp black widow's-peak V hairline on upper forehead
 * - 3 bold sculpted cartoon spikes rising cleanly and sweeping slightly up-and-back
 */
function buildHeroHairGroup(hairMat, outlineT) {
  const group = new THREE.Group();

  const vCapGeom = cachedGeom('hero_vcap_v2', () => {
    const nu = 10;
    const nv = 10;
    const thick = 0.015;
    const positions = [];
    const indices = [];
    for (let iv = 0; iv <= nv; iv++) {
      const v = iv / nv;
      const phiZ = THREE.MathUtils.degToRad(52 - 68 * v); // +52° forehead V-point -> -16° behind top crown
      const halfX = THREE.MathUtils.degToRad(3.5 + 30 * (Math.sin(v * Math.PI) ** 0.68));
      for (let iu = 0; iu <= nu; iu++) {
        const u = (iu / nu) * 2 - 1;
        const angX = u * halfX;
        const sx = Math.sin(angX);
        const sz = Math.cos(angX) * Math.sin(phiZ);
        const sy = Math.cos(angX) * Math.cos(phiZ);
        const boost = 0.013 * (1 - u * u) * Math.sin(v * Math.PI);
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
  group.add(makeOutlinedPart('hero_vcap_v2', vCapGeom, hairMat, outlineT * 0.80));

  const topY = HEAD_YC + HEAD_RY;
  const spike1 = cachedGeom('hero_spike_main_v2', () =>
    buildBezierLockGeom([-0.006, topY - 0.012, 0.048], [0.068, topY + 0.086, 0.014], [0.008, 0.032, 0.022], 0.048)
  );
  const spike2 = cachedGeom('hero_spike_left_v2', () =>
    buildBezierLockGeom([-0.048, topY - 0.018, 0.026], [-0.042, topY + 0.066, -0.006], [-0.022, 0.024, 0.012], 0.040)
  );
  const spike3 = cachedGeom('hero_spike_right_v2', () =>
    buildBezierLockGeom([0.042, topY - 0.018, 0.004], [0.104, topY + 0.052, -0.036], [0.022, 0.018, -0.004], 0.036)
  );
  group.add(makeOutlinedPart('hero_spike_main_v2', spike1, hairMat, outlineT * 0.82));
  group.add(makeOutlinedPart('hero_spike_left_v2', spike2, hairMat, outlineT * 0.78));
  group.add(makeOutlinedPart('hero_spike_right_v2', spike3, hairMat, outlineT * 0.78));

  return group;
}

function buildCrowdHairGroup(style, hairMat, outlineT) {
  const group = new THREE.Group();

  if (style === 'elder_tufts') {
    const puffG = cachedGeom('hair_elder_puff', () => new THREE.SphereGeometry(0.054, 12, 8));
    for (const sx of [-1, 1]) {
      const m1 = makeOutlinedPart('hair_elder_puff', puffG, hairMat, outlineT * 0.78);
      m1.position.set(sx * (HEAD_RX + 0.003), HEAD_YC + 0.042, -0.015);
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
  const capGeom = cachedGeom(`hair_cap_v2_${style}`, () => buildFittedScalpGeom(fn, thick));
  group.add(makeOutlinedPart(`hair_cap_v2_${style}`, capGeom, hairMat, outlineT * 0.80));

  if (style === 'twin_buns') {
    const bunG = cachedGeom('hair_bun', () => new THREE.SphereGeometry(0.062, 12, 10));
    for (const sx of [-1, 1]) {
      const b = makeOutlinedPart('hair_bun', bunG, hairMat, outlineT * 0.78);
      b.position.set(sx * 0.188, HEAD_YC + 0.146, -0.045);
      group.add(b);
    }
  } else if (style === 'top_bun') {
    const bunG = cachedGeom('hair_bun', () => new THREE.SphereGeometry(0.062, 12, 10));
    const b = makeOutlinedPart('hair_bun', bunG, hairMat, outlineT * 0.78);
    b.position.set(0, HEAD_YC + HEAD_RY + 0.040, -0.045);
    b.scale.set(1.08, 0.92, 1.08);
    group.add(b);
  } else if (style === 'high_ponytail') {
    const ponyG = cachedGeom('hair_ponytail_v2', () =>
      buildBezierLockGeom([0, HEAD_YC + 0.138, -0.162], [0, HEAD_YC - 0.025, -0.292], [0, 0.048, -0.075], 0.050)
    );
    group.add(makeOutlinedPart('hair_ponytail_v2', ponyG, hairMat, outlineT * 0.78));
  } else if (style === 'curly_cap') {
    const curlG = cachedGeom('hair_curl_puff', () => new THREE.SphereGeometry(0.052, 10, 8));
    const coords = [
      [-0.125, HEAD_YC + 0.148, 0.05],
      [0.0, HEAD_YC + 0.174, 0.08],
      [0.125, HEAD_YC + 0.148, 0.05],
      [-0.115, HEAD_YC + 0.164, -0.07],
      [0.115, HEAD_YC + 0.164, -0.07],
      [0.0, HEAD_YC + 0.198, -0.01],
    ];
    for (const [cx, cy, cz] of coords) {
      const m = makeOutlinedPart('hair_curl_puff', curlG, hairMat, outlineT * 0.70);
      m.position.set(cx, cy, cz);
      m.scale.set(1.05, 0.88, 1.05);
      group.add(m);
    }
  }
  return group;
}

/**
 * Stylized 4-finger cartoon hand matching video_1.mp4 (00:08, 00:16, 00:20, 00:21):
 * Rounded palm + inward-angled thumb + 4 neat stubby fingers (strictly positive scaling for clean outlines).
 */
function buildCartoonHandGroup(sx, skinMat, outlineT) {
  const g = new THREE.Group();
  const palmG = cachedGeom('hand_palm', () => {
    const p = new THREE.SphereGeometry(0.032, 12, 10);
    p.scale(1.08, 1.02, 0.66);
    return p;
  });
  const fingerG = cachedGeom('hand_finger', () => new THREE.CapsuleGeometry(0.0082, 0.024, 4, 8));
  const thumbG = cachedGeom('hand_thumb', () => new THREE.CapsuleGeometry(0.0090, 0.020, 4, 8));

  const palm = makeOutlinedPart('hand_palm', palmG, skinMat, outlineT * 0.56);
  palm.position.set(0, -0.012, 0);
  g.add(palm);

  // 4 fanned stubby fingers extending downward from palm
  const fingerSpecs = [
    [-0.022, -0.044, 0.002, 0.90, -0.14],
    [-0.007, -0.048, 0.005, 1.04, -0.04],
    [0.008, -0.048, 0.005, 1.02, 0.05],
    [0.022, -0.043, 0.001, 0.86, 0.15],
  ];
  for (const [fx, fy, fz, scY, rotZ] of fingerSpecs) {
    const f = makeOutlinedPart('hand_finger', fingerG, skinMat, outlineT * 0.45);
    f.position.set(fx * sx, fy, fz);
    f.scale.set(1, scY, 1);
    f.rotation.z = rotZ * sx;
    f.rotation.x = 0.12;
    g.add(f);
  }

  // Inward-pointing thumb (toward torso / slightly forward)
  const thumb = makeOutlinedPart('hand_thumb', thumbG, skinMat, outlineT * 0.45);
  thumb.position.set(-0.032 * sx, -0.018, 0.015);
  thumb.rotation.z = -0.78 * sx;
  thumb.rotation.x = 0.35;
  g.add(thumb);

  return g;
}

/**
 * Rounded cartoon sneaker matching video_1.mp4 (00:25, 00:28, 00:30, 00:31):
 * Pill-shaped thick white rubber sole, rounded upper + dome toe box, white rubber toe cap, and 3 crisp laces.
 */
function buildCartoonSneakerGroup(shoeMat, soleMat, outlineT) {
  const g = new THREE.Group();

  // Thick pill-shaped white sole (zero sharp brick corners)
  const soleG = cachedGeom('sneaker_sole', () => {
    const s = new THREE.Shape();
    const hw = 0.048;
    const hl = 0.052;
    s.absarc(0, hl, hw, 0, Math.PI, false);
    s.absarc(0, -hl, hw, Math.PI, Math.PI * 2, false);
    const ext = new THREE.ExtrudeGeometry(s, {
      depth: 0.022,
      bevelEnabled: true,
      bevelThickness: 0.004,
      bevelSize: 0.004,
      bevelSegments: 2,
      curveSegments: 12,
    });
    ext.rotateX(Math.PI * 0.5);
    return ext;
  });
  const sole = makeOutlinedPart('sneaker_sole', soleG, soleMat, outlineT * 0.50);
  sole.position.set(0, -0.242, 0.032);
  g.add(sole);

  // Rounded heel & midfoot upper
  const upperG = cachedGeom('sneaker_upper', () => {
    const u = new THREE.SphereGeometry(0.050, 14, 10);
    u.scale(0.92, 0.68, 1.48);
    return u;
  });
  const upper = makeOutlinedPart('sneaker_upper', upperG, shoeMat, outlineT * 0.68);
  upper.position.set(0, -0.222, 0.020);
  g.add(upper);

  // Rounded white sneaker toe cap (classic Converse/Vans cartoon sneaker front)
  const toeG = cachedGeom('sneaker_toe', () => {
    const t = new THREE.SphereGeometry(0.044, 14, 10);
    t.scale(0.98, 0.62, 1.05);
    return t;
  });
  const toe = makeOutlinedPart('sneaker_toe', toeG, soleMat, outlineT * 0.55);
  toe.position.set(0, -0.228, 0.082);
  g.add(toe);

  // 3 crisp white horizontal sneaker laces across the vamp
  const laceG = cachedGeom('sneaker_lace', () => new THREE.CapsuleGeometry(0.0045, 0.042, 4, 6));
  for (let i = 0; i < 3; i++) {
    const lace = new THREE.Mesh(laceG, soleMat);
    lace.rotation.z = Math.PI * 0.5;
    lace.position.set(0, -0.194 - i * 0.007, 0.044 + i * 0.015);
    lace.castShadow = false;
    g.add(lace);
  }

  return g;
}

/**
 * Exact "In Your Shoes" 2D comic face expressions (00:06, 00:08, 00:16, 00:20, 00:21, 00:23, 00:28, 00:31):
 * Bold matte-black oval eyes, tapered expressive brows cleanly above eyes, asymmetric confident smirk,
 * wide open smiling D-mouths with maroon interior + pink tongue + white teeth.
 */
function getFaceMaterial(state) {
  if (_faceMatCache.has(state)) return _faceMatCache.get(state);

  const S = 512;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, S, S);

  const ink = '#15151C';
  const lx = S * 0.34;
  const rx = S * 0.66;
  const ey = S * 0.49;
  const my = S * 0.70;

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
    drawOvalEye(lx, ey, 26, 36);
    drawOvalEye(rx, ey, 26, 36);
    ctx.lineWidth = 10;
    ctx.beginPath(); ctx.moveTo(lx - 26, ey - 58); ctx.quadraticCurveTo(lx, ey - 68, lx + 24, ey - 58); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 24, ey - 58); ctx.quadraticCurveTo(rx, ey - 68, rx + 26, ey - 58); ctx.stroke();
    ctx.lineWidth = 10;
    ctx.beginPath(); ctx.moveTo(S * 0.42, my); ctx.quadraticCurveTo(S * 0.50, my + 16, S * 0.58, my); ctx.stroke();
  } else if (state === 'confident') {
    // Exact video_1.mp4 00:20 / 00:23 Hero face: bold matte-black vertical oval eyes, slightly angled confident brows, crisp comic smirk
    drawOvalEye(lx, ey, 27, 38);
    drawOvalEye(rx, ey, 27, 38);
    ctx.lineWidth = 11;
    ctx.beginPath(); ctx.moveTo(lx - 30, ey - 60); ctx.quadraticCurveTo(lx + 2, ey - 70, lx + 26, ey - 54); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 26, ey - 54); ctx.quadraticCurveTo(rx - 2, ey - 70, rx + 30, ey - 60); ctx.stroke();
    // Asymmetric friendly confident comic smile sweeping up on the right
    ctx.lineWidth = 10.5;
    ctx.beginPath();
    ctx.moveTo(S * 0.39, my - 4);
    ctx.quadraticCurveTo(S * 0.51, my + 24, S * 0.63, my - 12);
    ctx.stroke();
  } else if (state === 'happy') {
    // Exact video_1.mp4 00:16 joyful upward curved eyes + warm open smile
    ctx.lineWidth = 12;
    ctx.beginPath(); ctx.arc(lx, ey + 14, 30, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey + 14, 30, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.lineWidth = 9.5;
    ctx.beginPath(); ctx.arc(lx, ey - 48, 24, Math.PI * 1.2, Math.PI * 1.8); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey - 48, 24, Math.PI * 1.2, Math.PI * 1.8); ctx.stroke();
    ctx.lineWidth = 11;
    ctx.beginPath(); ctx.moveTo(S * 0.37, my - 8); ctx.quadraticCurveTo(S * 0.50, my + 30, S * 0.63, my - 8); ctx.stroke();
  } else if (state === 'cheer') {
    // Exact video_1.mp4 00:08 / 00:28 cheering crowd face: joyful curved eyes + wide D-shaped mouth (maroon interior, pink tongue, crisp white top teeth)
    ctx.lineWidth = 12;
    ctx.beginPath(); ctx.arc(lx, ey + 10, 29, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey + 10, 29, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.lineWidth = 9.5;
    ctx.beginPath(); ctx.moveTo(lx - 26, ey - 54); ctx.lineTo(lx + 22, ey - 66); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 22, ey - 66); ctx.lineTo(rx + 26, ey - 54); ctx.stroke();

    // Clipped D-shaped open comic mouth
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(S * 0.33, my - 22);
    ctx.quadraticCurveTo(S * 0.50, my - 14, S * 0.67, my - 22);
    ctx.bezierCurveTo(S * 0.68, my + 56, S * 0.32, my + 56, S * 0.33, my - 22);
    ctx.closePath();
    ctx.fillStyle = '#6E1824';
    ctx.fill();
    ctx.clip();
    // White upper teeth bar
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(S * 0.30, my - 26, S * 0.40, 20);
    // Bright pink tongue at bottom
    ctx.fillStyle = '#EC6878';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 34, 52, 26, 0, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
    // Clean charcoal mouth outline
    ctx.lineWidth = 9.5;
    ctx.beginPath();
    ctx.moveTo(S * 0.33, my - 22);
    ctx.quadraticCurveTo(S * 0.50, my - 14, S * 0.67, my - 22);
    ctx.bezierCurveTo(S * 0.68, my + 56, S * 0.32, my + 56, S * 0.33, my - 22);
    ctx.closePath();
    ctx.stroke();
  } else if (state === 'shock') {
    // Exact video_1.mp4 00:31 amazed/shocked crowd face: large ringed white eyes + small pupils + open O mouth
    for (const cx of [lx, rx]) {
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath(); ctx.ellipse(cx, ey, 38, 44, 0, 0, Math.PI * 2); ctx.fill();
      ctx.lineWidth = 9;
      ctx.stroke();
      ctx.fillStyle = ink;
      ctx.beginPath(); ctx.ellipse(cx, ey, 14, 18, 0, 0, Math.PI * 2); ctx.fill();
    }
    ctx.lineWidth = 9.5;
    ctx.beginPath(); ctx.arc(lx, ey - 58, 26, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey - 58, 26, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
    ctx.fillStyle = '#6E1824';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 8, 32, 40, 0, 0, Math.PI * 2); ctx.fill();
    ctx.lineWidth = 9;
    ctx.stroke();
  } else if (state === 'panic') {
    // Exact video_1.mp4 00:20 wide-eyed panic with tiny pinprick pupils + worried angled brows
    for (const cx of [lx, rx]) {
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath(); ctx.ellipse(cx, ey, 42, 48, 0, 0, Math.PI * 2); ctx.fill();
      ctx.lineWidth = 9.5;
      ctx.stroke();
      ctx.fillStyle = ink;
      ctx.beginPath(); ctx.ellipse(cx, ey, 11, 13, 0, 0, Math.PI * 2); ctx.fill();
    }
    ctx.lineWidth = 10;
    ctx.beginPath(); ctx.moveTo(lx - 32, ey - 60); ctx.lineTo(lx + 24, ey - 76); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 24, ey - 76); ctx.lineTo(rx + 32, ey - 60); ctx.stroke();
    ctx.fillStyle = '#6E1824';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 12, 46, 42, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#EC6878';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 28, 32, 20, 0, 0, Math.PI * 2); ctx.fill();
    ctx.lineWidth = 9;
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 12, 46, 42, 0, 0, Math.PI * 2); ctx.stroke();
  } else { // awkward (00:21 half-lidded eyes + wavy mouth + sweatdrop)
    drawOvalEye(lx, ey + 6, 24, 30);
    drawOvalEye(rx, ey + 6, 24, 30);
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(lx - 34, ey - 32, 68, 24);
    ctx.fillRect(rx - 34, ey - 32, 68, 24);
    ctx.lineWidth = 10;
    ctx.beginPath(); ctx.moveTo(lx - 32, ey - 8); ctx.lineTo(lx + 32, ey - 8); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 32, ey - 8); ctx.lineTo(rx + 32, ey - 8); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(S * 0.40, my); ctx.quadraticCurveTo(S * 0.50, my - 10, S * 0.60, my + 6); ctx.stroke();
    ctx.fillStyle = '#58C4FF';
    ctx.beginPath(); ctx.ellipse(S * 0.84, S * 0.30, 11, 20, 0, 0, Math.PI * 2); ctx.fill();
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
  const gy = HEAD_YC + 0.004;
  const rimG = cachedGeom(square ? 'glass_rim_sq' : 'glass_rim_rd', () =>
    new THREE.TorusGeometry(square ? 0.054 : 0.048, 0.0062, 8, square ? 4 : 20)
  );
  for (const sx of [-1, 1]) {
    const rim = new THREE.Mesh(rimG, mat);
    rim.position.set(sx * 0.068, gy, gz);
    if (square) rim.rotation.z = Math.PI * 0.25;
    rim.castShadow = false;
    g.add(rim);
  }
  const brG = cachedGeom('glass_bridge', () => new THREE.BoxGeometry(0.048, 0.0085, 0.0085));
  const br = new THREE.Mesh(brG, mat);
  br.position.set(0, gy, gz);
  br.castShadow = false;
  g.add(br);
  return g;
}

/**
 * Create a slender stylized "In Your Shoes" character rig with video-matched eyes/brows/mouth,
 * 4-finger cartoon hands, rounded laced sneakers, charcoal ink outlines & dark charcoal hoodie.
 */
export function createCharacter(opts = {}) {
  const {
    height = 1.25,
    shirtHex = '#565E6C',
    pantsHex = '#324B74',
    hairHex = '#14151D',
    skinHex = '#FFFFFF',
    shoeHex = '#2D3440',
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
  const outlineT = 0.0078;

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
    const hood = makeOutlinedPart('char_hood', hoodGeom, shirtMat, outlineT * 0.78);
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

    const strGeom = cachedGeom('char_string', () => new THREE.CapsuleGeometry(0.0044, 0.060, 4, 8));
    for (const sx of [-1, 1]) {
      const st = makeOutlinedPart('char_string', strGeom, stringMat, 0.0020);
      st.position.set(sx * 0.025, 0.332, 0.091);
      hip.add(st);
    }
  }

  // Heart-area left-chest front logo (smaller) + large centered back logo
  if (logoMat) {
    const frontLogoGeom = cachedGeom('char_front_logo_heart', () =>
      buildCurvedHoodieLogoGeom(0.074, 0.064, 0.258, false, 0.0048)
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

  const headPivot = new THREE.Group();
  headPivot.position.set(0, 0.388, 0);
  hip.add(headPivot);

  const headGeom = cachedGeom('char_head_v2', buildMarshmallowHeadGeom);
  const headMesh = makeOutlinedPart('char_head_v2', headGeom, skinMat, outlineT);
  headPivot.add(headMesh);

  const faceGeom = cachedGeom('char_face_patch_v2', buildCurvedFacePatchGeom);
  const faceMesh = new THREE.Mesh(faceGeom, getFaceMaterial(expression));
  faceMesh.castShadow = false;
  faceMesh.receiveShadow = false;
  headPivot.add(faceMesh);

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
    const stG = cachedGeom('char_stache', () => new THREE.SphereGeometry(0.021, 10, 8));
    for (const sx of [-1, 1]) {
      const m = makeOutlinedPart('char_stache', stG, hairMat, outlineT * 0.42, false);
      m.position.set(sx * 0.030, HEAD_YC - 0.044, HEAD_RZ + 0.008);
      m.scale.set(1.80, 0.70, 0.65);
      headPivot.add(m);
    }
  }

  // Slender capsule arms + sculpted 4-finger cartoon hands
  const pivots = { root, hip, head: headPivot };
  const upArmG = cachedGeom('char_up_arm', () => new THREE.CapsuleGeometry(0.038, 0.125, 6, 14));
  const loArmG = cachedGeom('char_lo_arm', () => new THREE.CapsuleGeometry(0.033, 0.116, 6, 14));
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
    la.position.set(0, -0.070, 0);
    el.add(la);

    const handGrp = buildCartoonHandGroup(sx, skinMat, outlineT);
    handGrp.position.set(0, -0.144, 0);
    el.add(handGrp);

    if (hasRedBracelet && side === 'r') {
      const br = makeOutlinedPart('char_brace', braceG, makeToonMat('#EF4444'), outlineT * 0.42);
      br.position.set(0, -0.120, 0);
      el.add(br);
    }

    pivots[`shoulder_${side}`] = sh;
    pivots[`elbow_${side}`] = el;
  }

  // Slender capsule jeans legs + rounded laced cartoon sneakers
  const upLegG = cachedGeom('char_up_leg', () => new THREE.CapsuleGeometry(0.044, 0.185, 6, 14));
  const loLegG = cachedGeom('char_lo_leg', () => new THREE.CapsuleGeometry(0.039, 0.172, 6, 14));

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
    ll.position.set(0, -0.102, 0);
    kn.add(ll);

    const sneaker = buildCartoonSneakerGroup(shoeMat, soleMat, outlineT);
    kn.add(sneaker);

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
