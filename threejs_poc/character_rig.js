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

// Clean rounded marshmallow head proportions matching reference video
const HEAD_RX = 0.214;
const HEAD_RY = 0.200;
const HEAD_RZ = 0.204;
const HEAD_YC = 0.202;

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
  const nx = 14;
  const ny = 14;
  const maxTheta = THREE.MathUtils.degToRad(48);
  const minPhi = THREE.MathUtils.degToRad(46);
  const maxPhi = THREE.MathUtils.degToRad(132);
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

    const r = baseR * Math.max(0.04, (1 - t) ** 0.72) * (k === 0 ? 0.92 : 1.0);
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
 * Crisp graphic 3-spike crown fan rising from a sharp triangular widow's peak
 * (matches reference video head-on & top-down, keeping back & sides 100% pure white).
 */
function buildHeroHairGroup(hairMat, outlineT) {
  const group = new THREE.Group();

  // Sharp triangular widow's-peak forehead patch
  const vCapGeom = cachedGeom('hero_vcap_v3', () => {
    const nu = 10;
    const nv = 10;
    const thick = 0.015;
    const positions = [];
    const indices = [];
    for (let iv = 0; iv <= nv; iv++) {
      const v = iv / nv;
      const phiZ = THREE.MathUtils.degToRad(50 - 62 * v);
      const halfX = THREE.MathUtils.degToRad(2.5 + 29 * (Math.sin(v * Math.PI) ** 0.72));
      for (let iu = 0; iu <= nu; iu++) {
        const u = (iu / nu) * 2 - 1;
        const angX = u * halfX;
        const sx = Math.sin(angX);
        const sz = Math.cos(angX) * Math.sin(phiZ);
        const sy = Math.cos(angX) * Math.cos(phiZ);
        const boost = 0.012 * (1 - u * u) * Math.sin(v * Math.PI);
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
  group.add(makeOutlinedPart('hero_vcap_v3', vCapGeom, hairMat, outlineT * 0.78));

  // 3 crisp graphic fan spikes (taller center-right peak, bold left peak, sleek right side peak)
  const topY = HEAD_YC + HEAD_RY;
  const spikeCenter = cachedGeom('hero_fan_center_v3', () =>
    buildBezierLockGeom([0.004, topY - 0.012, 0.044], [0.036, topY + 0.098, 0.012], [0.006, 0.022, 0.012], 0.046, 8, 6)
  );
  const spikeLeft = cachedGeom('hero_fan_left_v3', () =>
    buildBezierLockGeom([-0.044, topY - 0.018, 0.028], [-0.078, topY + 0.072, 0.002], [-0.016, 0.016, 0.008], 0.039, 8, 6)
  );
  const spikeRight = cachedGeom('hero_fan_right_v3', () =>
    buildBezierLockGeom([0.048, topY - 0.018, 0.016], [0.106, topY + 0.062, -0.014], [0.018, 0.014, 0.004], 0.037, 8, 6)
  );
  group.add(makeOutlinedPart('hero_fan_center_v3', spikeCenter, hairMat, outlineT * 0.80));
  group.add(makeOutlinedPart('hero_fan_left_v3', spikeLeft, hairMat, outlineT * 0.76));
  group.add(makeOutlinedPart('hero_fan_right_v3', spikeRight, hairMat, outlineT * 0.76));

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

  const thumb = makeOutlinedPart('hand_thumb', thumbG, skinMat, outlineT * 0.45);
  thumb.position.set(-0.032 * sx, -0.018, 0.015);
  thumb.rotation.z = -0.78 * sx;
  thumb.rotation.x = 0.35;
  g.add(thumb);

  return g;
}

function buildCartoonSneakerGroup(shoeMat, soleMat, outlineT) {
  const g = new THREE.Group();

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

  const upperG = cachedGeom('sneaker_upper', () => {
    const u = new THREE.SphereGeometry(0.050, 14, 10);
    u.scale(0.92, 0.68, 1.48);
    return u;
  });
  const upper = makeOutlinedPart('sneaker_upper', upperG, shoeMat, outlineT * 0.68);
  upper.position.set(0, -0.222, 0.020);
  g.add(upper);

  const toeG = cachedGeom('sneaker_toe', () => {
    const t = new THREE.SphereGeometry(0.044, 14, 10);
    t.scale(0.98, 0.62, 1.05);
    return t;
  });
  const toe = makeOutlinedPart('sneaker_toe', toeG, soleMat, outlineT * 0.55);
  toe.position.set(0, -0.228, 0.082);
  g.add(toe);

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
 * Reference-matched 2D comic faces ("À ta place" / "In Your Shoes"):
 * - 2x larger glossy black oval eyes with crisp upper-left white specular catchlights
 * - Thick tapered ink-brush eyebrows (filled tapered strokes, thicker at inner corner)
 * - Small tucked cute smile & bold rounded open D-mouths (maroon interior + coral tongue + white teeth)
 * - Expression-driven soft peach cheek blush ovals (#F6A598) on warm/expressive states (happy, cheer, awkward)
 */
function getFaceMaterial(state) {
  if (_faceMatCache.has(state)) return _faceMatCache.get(state);

  const S = 512;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, S, S);

  const ink = '#14141B';
  const lx = S * 0.32;
  const rx = S * 0.68;
  const ey = S * 0.52;
  const my = S * 0.71;

  ctx.strokeStyle = ink;
  ctx.fillStyle = ink;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  const drawGlossyEye = (cx, cy, erx = 38, ery = 50) => {
    ctx.fillStyle = ink;
    ctx.beginPath();
    ctx.ellipse(cx, cy, erx, ery, 0, 0, Math.PI * 2);
    ctx.fill();
    // Crisp upper-left white specular catchlight dot
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.ellipse(cx - erx * 0.28, cy - ery * 0.28, erx * 0.26, ery * 0.22, -0.25, 0, Math.PI * 2);
    ctx.fill();
  };

  // Filled tapered ink-brush eyebrow (thicker at inner end, tapers cleanly to outer tip)
  const drawBrushBrow = (xInner, yInner, xOuter, yOuter, archLift = -14, innerThick = 11.5, outerThick = 4.5) => {
    const mx = (xInner + xOuter) * 0.5;
    const myB = (yInner + yOuter) * 0.5 + archLift;
    ctx.fillStyle = ink;
    ctx.beginPath();
    ctx.moveTo(xInner, yInner - innerThick);
    ctx.quadraticCurveTo(mx, myB - (innerThick + outerThick) * 0.5, xOuter, yOuter - outerThick);
    ctx.quadraticCurveTo(xOuter + (xOuter > xInner ? 5 : -5), yOuter, xOuter, yOuter + outerThick);
    ctx.quadraticCurveTo(mx, myB + (innerThick + outerThick) * 0.45, xInner, yInner + innerThick);
    ctx.quadraticCurveTo(xInner + (xInner > xOuter ? 7 : -7), yInner, xInner, yInner - innerThick);
    ctx.closePath();
    ctx.fill();
  };

  // Expression-driven soft peach cheek blush ovals (#F6A598)
  const drawPeachBlush = (alpha = 0.52) => {
    ctx.fillStyle = `rgba(246, 165, 152, ${alpha})`;
    ctx.beginPath();
    ctx.ellipse(lx - 42, ey + 64, 34, 18, -0.08, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.ellipse(rx + 42, ey + 64, 34, 18, 0.08, 0, Math.PI * 2);
    ctx.fill();
  };

  if (state === 'neutral') {
    drawGlossyEye(lx, ey, 36, 48);
    drawGlossyEye(rx, ey, 36, 48);
    drawBrushBrow(lx + 34, ey - 76, lx - 40, ey - 72, -12, 10.5, 4.5);
    drawBrushBrow(rx - 34, ey - 76, rx + 40, ey - 72, -12, 10.5, 4.5);
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(S * 0.44, my - 4);
    ctx.quadraticCurveTo(S * 0.50, my + 14, S * 0.56, my - 4);
    ctx.stroke();
  } else if (state === 'confident') {
    // Large glossy black eyes with catchlights, bold tapered confident brows, small tucked smirk
    drawGlossyEye(lx, ey, 38, 50);
    drawGlossyEye(rx, ey, 38, 50);
    drawBrushBrow(lx + 36, ey - 70, lx - 42, ey - 84, -12, 11.5, 4.5);
    drawBrushBrow(rx - 36, ey - 70, rx + 42, ey - 84, -12, 11.5, 4.5);
    ctx.lineWidth = 10.5;
    ctx.beginPath();
    ctx.moveTo(S * 0.42, my - 6);
    ctx.quadraticCurveTo(S * 0.51, my + 20, S * 0.60, my - 14);
    ctx.stroke();
  } else if (state === 'happy') {
    drawPeachBlush(0.55);
    ctx.lineWidth = 14;
    ctx.beginPath(); ctx.arc(lx, ey + 14, 34, Math.PI * 1.14, Math.PI * 1.86); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey + 14, 34, Math.PI * 1.14, Math.PI * 1.86); ctx.stroke();
    drawBrushBrow(lx + 32, ey - 66, lx - 38, ey - 62, -14, 10.0, 4.0);
    drawBrushBrow(rx - 32, ey - 66, rx + 38, ey - 62, -14, 10.0, 4.0);
    ctx.lineWidth = 11.5;
    ctx.beginPath();
    ctx.moveTo(S * 0.40, my - 10);
    ctx.quadraticCurveTo(S * 0.50, my + 26, S * 0.60, my - 10);
    ctx.stroke();
  } else if (state === 'cheer') {
    drawPeachBlush(0.50);
    ctx.lineWidth = 14;
    ctx.beginPath(); ctx.arc(lx, ey + 10, 33, Math.PI * 1.14, Math.PI * 1.86); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey + 10, 33, Math.PI * 1.14, Math.PI * 1.86); ctx.stroke();
    drawBrushBrow(lx + 32, ey - 72, lx - 38, ey - 60, -10, 10.5, 4.0);
    drawBrushBrow(rx - 32, ey - 72, rx + 38, ey - 60, -10, 10.5, 4.0);

    // Bold rounded open D-mouth with maroon interior, coral tongue & white upper teeth
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(S * 0.34, my - 22);
    ctx.quadraticCurveTo(S * 0.50, my - 14, S * 0.66, my - 22);
    ctx.bezierCurveTo(S * 0.67, my + 56, S * 0.33, my + 56, S * 0.34, my - 22);
    ctx.closePath();
    ctx.fillStyle = '#5E1420';
    ctx.fill();
    ctx.clip();
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(S * 0.30, my - 26, S * 0.40, 20);
    ctx.fillStyle = '#F06E7E';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 34, 52, 26, 0, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
    ctx.lineWidth = 9.5;
    ctx.beginPath();
    ctx.moveTo(S * 0.34, my - 22);
    ctx.quadraticCurveTo(S * 0.50, my - 14, S * 0.66, my - 22);
    ctx.bezierCurveTo(S * 0.67, my + 56, S * 0.33, my + 56, S * 0.34, my - 22);
    ctx.closePath();
    ctx.stroke();
  } else if (state === 'shock') {
    for (const cx of [lx, rx]) {
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath(); ctx.ellipse(cx, ey, 44, 52, 0, 0, Math.PI * 2); ctx.fill();
      ctx.lineWidth = 9.5;
      ctx.stroke();
      ctx.fillStyle = ink;
      ctx.beginPath(); ctx.ellipse(cx, ey, 16, 20, 0, 0, Math.PI * 2); ctx.fill();
    }
    drawBrushBrow(lx + 34, ey - 84, lx - 40, ey - 74, -14, 10.5, 4.5);
    drawBrushBrow(rx - 34, ey - 84, rx + 40, ey - 74, -14, 10.5, 4.5);
    ctx.fillStyle = '#5E1420';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 10, 34, 42, 0, 0, Math.PI * 2); ctx.fill();
    ctx.lineWidth = 9.5;
    ctx.stroke();
  } else if (state === 'panic') {
    for (const cx of [lx, rx]) {
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath(); ctx.ellipse(cx, ey, 46, 54, 0, 0, Math.PI * 2); ctx.fill();
      ctx.lineWidth = 10;
      ctx.stroke();
      ctx.fillStyle = ink;
      ctx.beginPath(); ctx.ellipse(cx, ey, 12, 14, 0, 0, Math.PI * 2); ctx.fill();
    }
    drawBrushBrow(lx + 34, ey - 88, lx - 42, ey - 68, -8, 11.0, 4.5);
    drawBrushBrow(rx - 34, ey - 88, rx + 42, ey - 68, -8, 11.0, 4.5);
    ctx.fillStyle = '#5E1420';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 12, 48, 44, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#F06E7E';
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 28, 34, 22, 0, 0, Math.PI * 2); ctx.fill();
    ctx.lineWidth = 9.5;
    ctx.beginPath(); ctx.ellipse(S * 0.50, my + 12, 48, 44, 0, 0, Math.PI * 2); ctx.stroke();
  } else { // awkward
    drawPeachBlush(0.45);
    drawGlossyEye(lx, ey + 6, 34, 42);
    drawGlossyEye(rx, ey + 6, 34, 42);
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(lx - 42, ey - 42, 84, 30);
    ctx.fillRect(rx - 42, ey - 42, 84, 30);
    ctx.lineWidth = 11;
    ctx.beginPath(); ctx.moveTo(lx - 38, ey - 12); ctx.lineTo(lx + 38, ey - 12); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx - 38, ey - 12); ctx.lineTo(rx + 38, ey - 12); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(S * 0.41, my); ctx.quadraticCurveTo(S * 0.50, my - 10, S * 0.59, my + 6); ctx.stroke();
    ctx.fillStyle = '#58C4FF';
    ctx.beginPath(); ctx.ellipse(S * 0.85, S * 0.28, 12, 22, 0, 0, Math.PI * 2); ctx.fill();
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
    new THREE.TorusGeometry(square ? 0.056 : 0.050, 0.0062, 8, square ? 4 : 20)
  );
  for (const sx of [-1, 1]) {
    const rim = new THREE.Mesh(rimG, mat);
    rim.position.set(sx * 0.070, gy, gz);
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
 * Single continuous smooth curved rubber-hose tube with hemispherical end caps
 * and parallel-transport frames (zero twisting, zero stick-joint seam).
 */
function buildRubberTubeGeom(curve, radius, tubularSegs = 18, radialSegs = 12, capRings = 3) {
  const positions = [];
  const indices = [];

  const points = curve.getPoints(tubularSegs);
  const tangents = [];
  for (let i = 0; i <= tubularSegs; i++) {
    const t = i / tubularSegs;
    const tan = curve.getTangent(t).normalize();
    tangents.push(tan);
  }

  // Parallel-transport initial frame
  let ref = Math.abs(tangents[0].z) < 0.85
    ? new THREE.Vector3(0, 0, 1)
    : new THREE.Vector3(1, 0, 0);
  let normal = new THREE.Vector3().crossVectors(tangents[0], ref).normalize();
  let binorm = new THREE.Vector3().crossVectors(tangents[0], normal).normalize();

  const rings = [];
  const addRing = (center, nVec, bVec, r) => {
    const base = positions.length / 3;
    for (let j = 0; j <= radialSegs; j++) {
      const ang = (j / radialSegs) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      positions.push(
        center.x + (nVec.x * ca + bVec.x * sa) * r,
        center.y + (nVec.y * ca + bVec.y * sa) * r,
        center.z + (nVec.z * ca + bVec.z * sa) * r,
      );
    }
    rings.push(base);
  };

  // Start hemispherical cap (from pole outward to t=0 ring)
  for (let c = capRings; c >= 1; c--) {
    const phi = (c / capRings) * (Math.PI * 0.5);
    const center = points[0].clone().addScaledVector(tangents[0], -Math.sin(phi) * radius);
    const r = Math.max(0.002, Math.cos(phi) * radius);
    addRing(center, normal, binorm, r);
  }

  // Body rings along curve with parallel transport
  const q = new THREE.Quaternion();
  for (let i = 0; i <= tubularSegs; i++) {
    if (i > 0) {
      q.setFromUnitVectors(tangents[i - 1], tangents[i]);
      normal.applyQuaternion(q).normalize();
      binorm.crossVectors(tangents[i], normal).normalize();
      normal.crossVectors(binorm, tangents[i]).normalize();
    }
    addRing(points[i], normal, binorm, radius);
  }

  // End hemispherical cap (from t=1 ring to pole)
  const lastP = points[tubularSegs];
  const lastT = tangents[tubularSegs];
  for (let c = 1; c <= capRings; c++) {
    const phi = (c / capRings) * (Math.PI * 0.5);
    const center = lastP.clone().addScaledVector(lastT, Math.sin(phi) * radius);
    const r = Math.max(0.002, Math.cos(phi) * radius);
    addRing(center, normal, binorm, r);
  }

  for (let r = 0; r < rings.length - 1; r++) {
    const a0 = rings[r];
    const b0 = rings[r + 1];
    for (let j = 0; j < radialSegs; j++) {
      const a = a0 + j;
      const b = a + 1;
      const c = b0 + j;
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }

  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

/**
 * Create a single continuous rubber-hose limb mesh + outline + end pivot.
 * Calling update(bendEuler) smoothly curves the elbow/knee like rubber with zero seam.
 */
function createRubberLimb(mat, tipObj, outlineT, L1, L2, radius) {
  const root = new THREE.Group();
  const mesh = new THREE.Mesh(new THREE.BufferGeometry(), mat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  root.add(mesh);

  const outMesh = new THREE.Mesh(new THREE.BufferGeometry(), getOutlineMaterial(INK_HEX));
  outMesh.castShadow = false;
  outMesh.receiveShadow = false;
  root.add(outMesh);

  const tipPivot = new THREE.Group();
  tipPivot.add(tipObj);
  root.add(tipPivot);

  const upQuat = new THREE.Quaternion();
  const downDir = new THREE.Vector3(0, -1, 0);
  let lastKey = '';

  const update = (bendX = 0, bendY = 0, bendZ = 0, bowOutX = 0) => {
    const key = `${bendX.toFixed(3)},${bendY.toFixed(3)},${bendZ.toFixed(3)},${bowOutX.toFixed(3)}`;
    if (key === lastKey) return;
    lastKey = key;

    const p0 = new THREE.Vector3(0, 0, 0);
    const p1 = new THREE.Vector3(bowOutX, -L1, 0);
    const lowerVec = new THREE.Vector3(0, -L2, 0).applyEuler(new THREE.Euler(bendX, bendY, bendZ, 'XYZ'));
    const p2 = p1.clone().add(lowerVec);

    const curve = new THREE.QuadraticBezierCurve3(p0, p1, p2);
    const newGeom = buildRubberTubeGeom(curve, radius, 16, 12, 3);
    const newOutGeom = makeOutlineGeometry(newGeom, outlineT);

    if (mesh.geometry) mesh.geometry.dispose();
    if (outMesh.geometry) outMesh.geometry.dispose();
    mesh.geometry = newGeom;
    outMesh.geometry = newOutGeom;

    tipPivot.position.copy(p2);
    const endTan = curve.getTangent(1).normalize();
    upQuat.setFromUnitVectors(downDir, endTan);
    tipPivot.quaternion.copy(upQuat);
  };

  update(0, 0, 0, 0);
  return { root, mesh, outMesh, tipPivot, update };
}

/**
 * Cozy sculpted sweatshirt hood pulled UP over the head and baseball_cap.glb crown
 * (matches the hooded man + baseball cap reference photo).
 */
function buildHoodUpGroup(hoodMat, innerMat, outlineT) {
  const group = new THREE.Group();

  const uSegs = 32;
  const vSegs = 18;
  const positions = [];
  const indices = [];
  const rimPts = [];

  // Wrap smoothly from snug front face opening over the cap crown, around cheeks, down into collar
  for (let iv = 0; iv <= vSegs; iv++) {
    const v = iv / vSegs; // 0 = front opening edge, 1 = rear back/collar
    for (let iu = 0; iu <= uSegs; iu++) {
      const u = iu / uSegs; // 0 = bottom-left chin/collar, 0.5 = top crown, 1 = bottom-right chin/collar
      const s = (u - 0.5) * 2; // -1 .. +1
      const absS = Math.abs(s);

      // Front opening curve: snug rounded arch framing the white marshmallow face & cap visor
      const frontX = Math.sin(s * Math.PI * 0.50) * (HEAD_RX + 0.022);
      const frontY = HEAD_YC + 0.145 * Math.cos(absS * Math.PI * 0.48) - 0.165 * (absS ** 1.32);
      const frontZ = 0.095 * Math.cos(absS * Math.PI * 0.55) - 0.015 * absS;

      if (iv === 0) {
        rimPts.push(new THREE.Vector3(frontX, frontY, frontZ));
      }

      // Sweep cleanly backwards over head into a full cozy back hood & shoulder drape
      const phiBack = THREE.MathUtils.lerp(0.0, Math.PI, v);
      const swell = Math.sin(v * Math.PI) * 0.032;
      const rearRx = (HEAD_RX + 0.028 + swell) * Math.sin(Math.max(0.18, Math.min(Math.PI * 0.52, (1 - v * 0.35) * Math.PI * 0.5)));
      const backX = Math.sin(s * Math.PI * 0.50) * rearRx;
      const backY = THREE.MathUtils.lerp(frontY, HEAD_YC + 0.045 - 0.15 * absS, v * 0.65)
        + Math.sin(v * Math.PI * 0.85) * 0.068 * Math.max(0, 1 - absS * 1.15)
        - (v * v) * 0.10 * (0.4 + 0.6 * absS);
      const backZ = THREE.MathUtils.lerp(frontZ, -(HEAD_RZ + 0.068 + swell * 0.5), Math.sin(phiBack * 0.5));

      const px = THREE.MathUtils.lerp(frontX, backX, v);
      const py = Math.max(-0.045, backY);
      const pz = backZ;
      positions.push(px, py, pz);
    }
  }

  for (let iv = 0; iv < vSegs; iv++) {
    for (let iu = 0; iu < uSegs; iu++) {
      const a = iv * (uSegs + 1) + iu;
      const b = a + 1;
      const c = a + (uSegs + 1);
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }

  const hoodGeom = new THREE.BufferGeometry();
  hoodGeom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  hoodGeom.setIndex(indices);
  hoodGeom.computeVertexNormals();

  // Solid outer cloth shell + crisp dark outer outline
  const outerShell = new THREE.Mesh(hoodGeom, hoodMat);
  outerShell.castShadow = true;
  outerShell.receiveShadow = true;
  group.add(outerShell);

  const hoodOut = new THREE.Mesh(makeOutlineGeometry(hoodGeom, outlineT * 0.90), getOutlineMaterial(INK_HEX));
  hoodOut.castShadow = false;
  hoodOut.receiveShadow = false;
  group.add(hoodOut);

  // Dark inner shadow lining visible inside the hood framing the cap & face
  const innerGeom = makeOutlineGeometry(hoodGeom, -0.008);
  const innerMesh = new THREE.Mesh(innerGeom, innerMat);
  innerMesh.castShadow = false;
  innerMesh.receiveShadow = false;
  group.add(innerMesh);

  // Cozy rolled sweatshirt hem along the front face opening
  const rimCurve = new THREE.CatmullRomCurve3(rimPts);
  const rimGeom = new THREE.TubeGeometry(rimCurve, 32, 0.022, 10, false);
  const rimMesh = new THREE.Mesh(rimGeom, hoodMat);
  rimMesh.castShadow = true;
  rimMesh.receiveShadow = true;
  const rimOut = new THREE.Mesh(makeOutlineGeometry(rimGeom, outlineT * 0.72), getOutlineMaterial(INK_HEX));
  rimOut.castShadow = false;
  rimOut.receiveShadow = false;
  rimMesh.add(rimOut);
  group.add(rimMesh);

  // Rounded back hood cap closing off the back of the head completely
  const backCapG = new THREE.SphereGeometry(HEAD_RX + 0.044, 22, 16);
  backCapG.scale(1.04, 1.02, 1.08);
  const backCap = new THREE.Mesh(backCapG, hoodMat);
  backCap.position.set(0, HEAD_YC + 0.028, -0.056);
  backCap.castShadow = true;
  backCap.receiveShadow = true;
  const backCapOut = new THREE.Mesh(makeOutlineGeometry(backCapG, outlineT * 0.90), getOutlineMaterial(INK_HEX));
  backCapOut.castShadow = false;
  backCapOut.receiveShadow = false;
  backCap.add(backCapOut);
  group.add(backCap);

  return group;
}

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
    hoodUp = false,
    baseballCapProto = null,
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
  const innerHoodColor = new THREE.Color(shirtHex).multiplyScalar(0.36).getStyle();
  const innerHoodMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(innerHoodColor),
    side: THREE.BackSide,
  });
  const hoodOuterMat = makeToonMat(shirtHex, { side: THREE.DoubleSide, keySuffix: 'hood_up' });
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

    if (!hoodUp) {
      const hoodGeom = cachedGeom('char_hood', () => {
        const g = new THREE.SphereGeometry(0.115, 16, 12);
        g.scale(1.02, 0.52, 0.58);
        return g;
      });
      const hood = makeOutlinedPart('char_hood', hoodGeom, shirtMat, outlineT * 0.78);
      hood.position.set(0, 0.348, -0.078);
      hood.rotation.x = THREE.MathUtils.degToRad(16);
      hip.add(hood);
    }

    const collarGeom = cachedGeom('char_collar', () => {
      const g = new THREE.TorusGeometry(0.086, 0.026, 10, 20);
      g.rotateX(Math.PI * 0.5);
      return g;
    });
    const collar = makeOutlinedPart('char_collar', collarGeom, shirtMat, outlineT * 0.65);
    collar.position.set(0, 0.382, -0.008);
    collar.rotation.x = THREE.MathUtils.degToRad(-10);
    hip.add(collar);

    const strGeom = cachedGeom('char_string', () => new THREE.CapsuleGeometry(0.0044, hoodUp ? 0.075 : 0.060, 4, 8));
    for (const sx of [-1, 1]) {
      const st = makeOutlinedPart('char_string', strGeom, stringMat, 0.0020);
      st.position.set(sx * 0.028, hoodUp ? 0.320 : 0.332, 0.094);
      hip.add(st);
    }
  }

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

  const faceGeom = cachedGeom('char_face_patch_v3', buildCurvedFacePatchGeom);
  const faceMesh = new THREE.Mesh(faceGeom, getFaceMaterial(expression));
  faceMesh.castShadow = false;
  faceMesh.receiveShadow = false;
  headPivot.add(faceMesh);

  if (hoodUp) {
    // Hood UP + Box3-normalized baseball_cap.glb (width == 0.45m, visor facing +Z above eyebrows)
    if (baseballCapProto) {
      const cap = baseballCapProto.clone(true);
      cap.scale.set(0.45, 0.43, 0.47);
      cap.position.set(0, HEAD_YC + 0.055, 0.088);
      cap.rotation.x = THREE.MathUtils.degToRad(-5);
      headPivot.add(cap);
    }
    const hoodUpGrp = buildHoodUpGroup(hoodOuterMat, innerHoodMat, outlineT);
    headPivot.add(hoodUpGrp);
  } else {
    const hairGroup = hairStyle === 'hero_signature'
      ? buildHeroHairGroup(hairMat, outlineT)
      : buildCrowdHairGroup(hairStyle, hairMat, outlineT);
    if (hairStyle !== 'hero_signature') {
      hairGroup.scale.set(1 + 0.025 * hairVar, 1 + 0.025 * Math.abs(hairVar), 1);
      hairGroup.rotation.y = THREE.MathUtils.degToRad(5 * hairVar);
    }
    headPivot.add(hairGroup);
  }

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

  const pivots = { root, hip, head: headPivot };
  const rubberLimbs = {};
  const braceG = cachedGeom('char_brace', () => new THREE.CylinderGeometry(0.040, 0.040, 0.028, 14));

  // Continuous curved rubber-hose ARMS (zero elbow stick seam!)
  for (const [side, sx] of [['l', 1], ['r', -1]]) {
    const sh = new THREE.Group();
    sh.position.set(sx * 0.156, 0.330, 0);
    hip.add(sh);

    const el = new THREE.Group(); // logical elbow rotation container read by updateLimbs()
    const tipHolder = new THREE.Group();
    const handGrp = buildCartoonHandGroup(sx, skinMat, outlineT);
    handGrp.position.set(0, 0, 0);
    tipHolder.add(handGrp);

    if (hasRedBracelet && side === 'r') {
      const br = makeOutlinedPart('char_brace', braceG, makeToonMat('#EF4444'), outlineT * 0.42);
      br.position.set(0, 0.028, 0);
      tipHolder.add(br);
    }

    const armLimb = createRubberLimb(shirtMat, tipHolder, outlineT * 0.80, 0.155, 0.144, 0.038);
    sh.add(armLimb.root);

    pivots[`shoulder_${side}`] = sh;
    pivots[`elbow_${side}`] = el;
    rubberLimbs[`arm_${side}`] = { limb: armLimb, bendPivot: el, bowX: sx * 0.028 };
  }

  // Continuous curved rubber-hose LEGS (zero knee stick seam!)
  for (const [side, sx] of [['l', 1], ['r', -1]]) {
    const leg = new THREE.Group();
    leg.position.set(sx * 0.066, 0.015, 0);
    hip.add(leg);

    const kn = new THREE.Group(); // logical knee rotation container read by updateLimbs()
    const sneakerHolder = new THREE.Group();
    const sneaker = buildCartoonSneakerGroup(shoeMat, soleMat, outlineT);
    sneaker.position.set(0, 0.225, 0); // aligns sole bottom cleanly with ground Y=0
    sneakerHolder.add(sneaker);

    const legLimb = createRubberLimb(pantsMat, sneakerHolder, outlineT * 0.82, 0.225, 0.225, 0.044);
    leg.add(legLimb.root);

    pivots[`hip_${side}`] = leg;
    pivots[`knee_${side}`] = kn;
    rubberLimbs[`leg_${side}`] = { limb: legLimb, bendPivot: kn, bowX: sx * 0.008 };
  }

  const updateLimbs = () => {
    for (const [k, entry] of Object.entries(rubberLimbs)) {
      const r = entry.bendPivot.rotation;
      entry.limb.update(r.x, r.y, r.z, entry.bowX);
    }
  };
  updateLimbs();

  let levelBadge = null;
  if (levelText) {
    levelBadge = createLevelBadge(levelText, 0.30);
    levelBadge.position.set(0, hoodUp ? 0.60 : 0.54, 0);
    headPivot.add(levelBadge);
  }

  return { root, pivots, headMesh, faceMesh, levelBadge, updateLimbs };
}

