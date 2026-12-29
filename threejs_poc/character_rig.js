import * as THREE from 'three';
import {
  INK_HEX,
  getOutlineMaterial,
  makeHairToonMat,
  makeOutlineGeometry,
  makeToonMat,
  createLevelBadge,
} from './toon_materials.js';

export const EXPRESSION_STATES = ['neutral', 'confident', 'happy', 'cheer', 'joy', 'sad', 'sad_bearded', 'shock', 'panic', 'awkward'];
export const CROWD_HAIR_STYLES = [
  'luckbloxx_spiky',
  'luckbloxx_parted',
  'side_part_bob',
  'curly_cap',
  'long_bob',
  'twin_buns',
  'high_ponytail',
  'elder_tufts',
  'wavy_curtains',
  'top_bun',
];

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

function makeOutlinedPart(geomKey, geom, mat, outlineThickness = 0.0078, castShadow = true, inkHex = INK_HEX) {
  const mesh = new THREE.Mesh(geom, mat);
  mesh.castShadow = castShadow;
  mesh.receiveShadow = true;
  if (outlineThickness > 0) {
    const outGeom = cachedOutlineGeom(geomKey, geom, outlineThickness);
    const outMesh = new THREE.Mesh(outGeom, getOutlineMaterial(inkHex));
    outMesh.castShadow = false;
    outMesh.receiveShadow = false;
    outMesh.userData.noOutline = true;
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
  const nx = 16;
  const ny = 16;
  const maxTheta = THREE.MathUtils.degToRad(50);
  const minPhi = THREE.MathUtils.degToRad(44);
  const maxPhi = THREE.MathUtils.degToRad(134);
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

const LIMB_BODY_RINGS = 14;
const LIMB_RADIAL = 12;
const LIMB_CAP_RINGS = 2;

function createRubberHoseLimb({ radiusTop, radiusBot, mat, outlineT, inkHex = INK_HEX }) {
  const totalRings = LIMB_CAP_RINGS + LIMB_BODY_RINGS + LIMB_CAP_RINGS;
  const ringVerts = LIMB_RADIAL + 1;
  const vertCount = totalRings * ringVerts + 2;

  const mainPos = new Float32Array(vertCount * 3);
  const outPos = new Float32Array(vertCount * 3);
  const indices = [];

  for (let r = 0; r < totalRings - 1; r++) {
    for (let i = 0; i < LIMB_RADIAL; i++) {
      const a = r * ringVerts + i;
      const b = a + 1;
      const c = a + ringVerts;
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }
  const startPoleIdx = totalRings * ringVerts;
  const endPoleIdx = startPoleIdx + 1;
  const lastRingBase = (totalRings - 1) * ringVerts;
  for (let i = 0; i < LIMB_RADIAL; i++) {
    indices.push(startPoleIdx, i + 1, i);
    indices.push(endPoleIdx, lastRingBase + i, lastRingBase + i + 1);
  }

  const mainGeom = new THREE.BufferGeometry();
  mainGeom.setAttribute('position', new THREE.BufferAttribute(mainPos, 3));
  mainGeom.setIndex(indices);

  const outGeom = new THREE.BufferGeometry();
  outGeom.setAttribute('position', new THREE.BufferAttribute(outPos, 3));
  outGeom.setIndex(indices);

  const group = new THREE.Group();
  const mainMesh = new THREE.Mesh(mainGeom, mat);
  mainMesh.castShadow = true;
  mainMesh.receiveShadow = true;
  group.add(mainMesh);

  if (outlineT > 0) {
    const outMesh = new THREE.Mesh(outGeom, getOutlineMaterial(inkHex));
    outMesh.castShadow = false;
    outMesh.receiveShadow = false;
    outMesh.userData.noOutline = true;
    group.add(outMesh);
  }

  const endMount = new THREE.Group();
  group.add(endMount);

  const _p = new THREE.Vector3();
  const _t = new THREE.Vector3();
  const _n = new THREE.Vector3();
  const _b = new THREE.Vector3();
  const _ref = new THREE.Vector3();
  const _endTan = new THREE.Vector3();
  const _down = new THREE.Vector3(0, -1, 0);

  function evalBezier(p0, p1, p2, u, outP, outT) {
    const mu = 1 - u;
    outP.set(
      mu * mu * p0.x + 2 * mu * u * p1.x + u * u * p2.x,
      mu * mu * p0.y + 2 * mu * u * p1.y + u * u * p2.y,
      mu * mu * p0.z + 2 * mu * u * p1.z + u * u * p2.z,
    );
    outT.set(
      2 * mu * (p1.x - p0.x) + 2 * u * (p2.x - p1.x),
      2 * mu * (p1.y - p0.y) + 2 * u * (p2.y - p1.y),
      2 * mu * (p1.z - p0.z) + 2 * u * (p2.z - p1.z),
    );
    if (outT.lengthSq() < 1e-8) outT.subVectors(p2, p0);
    outT.normalize();
  }

  function writeRing(ringIdx, center, nVec, bVec, rad, radOut) {
    const base = ringIdx * ringVerts;
    for (let i = 0; i <= LIMB_RADIAL; i++) {
      const ang = (i / LIMB_RADIAL) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      const dx = ca * nVec.x + sa * bVec.x;
      const dy = ca * nVec.y + sa * bVec.y;
      const dz = ca * nVec.z + sa * bVec.z;
      const vi = (base + i) * 3;
      mainPos[vi] = center.x + dx * rad;
      mainPos[vi + 1] = center.y + dy * rad;
      mainPos[vi + 2] = center.z + dz * rad;
      outPos[vi] = center.x + dx * radOut;
      outPos[vi + 1] = center.y + dy * radOut;
      outPos[vi + 2] = center.z + dz * radOut;
    }
  }

  function updateCurve(p0, p1, p2, alignEndMount = true) {
    evalBezier(p0, p1, p2, 0, _p, _t);
    _ref.set(Math.abs(_t.z) < 0.9 ? 0 : 1, 0, Math.abs(_t.z) < 0.9 ? 1 : 0);
    _n.crossVectors(_ref, _t).normalize();
    _b.crossVectors(_t, _n).normalize();

    mainPos[startPoleIdx * 3] = p0.x - _t.x * radiusTop;
    mainPos[startPoleIdx * 3 + 1] = p0.y - _t.y * radiusTop;
    mainPos[startPoleIdx * 3 + 2] = p0.z - _t.z * radiusTop;
    const rTopOut = radiusTop + outlineT;
    outPos[startPoleIdx * 3] = p0.x - _t.x * rTopOut;
    outPos[startPoleIdx * 3 + 1] = p0.y - _t.y * rTopOut;
    outPos[startPoleIdx * 3 + 2] = p0.z - _t.z * rTopOut;

    const capCenter = new THREE.Vector3();
    for (let c = 0; c < LIMB_CAP_RINGS; c++) {
      const phi = ((c + 1) / (LIMB_CAP_RINGS + 1)) * (Math.PI * 0.5);
      const sp = Math.sin(phi);
      const cp = Math.cos(phi);
      capCenter.copy(p0).addScaledVector(_t, -cp * radiusTop);
      writeRing(c, capCenter, _n, _b, radiusTop * sp, rTopOut * sp);
    }

    for (let k = 0; k < LIMB_BODY_RINGS; k++) {
      const u = k / (LIMB_BODY_RINGS - 1);
      evalBezier(p0, p1, p2, u, _p, _t);
      if (k > 0) {
        const dot = _n.dot(_t);
        _n.addScaledVector(_t, -dot);
        if (_n.lengthSq() < 1e-6) {
          _ref.set(Math.abs(_t.z) < 0.9 ? 0 : 1, 0, Math.abs(_t.z) < 0.9 ? 1 : 0);
          _n.crossVectors(_ref, _t);
        }
        _n.normalize();
        _b.crossVectors(_t, _n).normalize();
      }
      const rad = radiusTop + (radiusBot - radiusTop) * u;
      writeRing(LIMB_CAP_RINGS + k, _p, _n, _b, rad, rad + outlineT);
    }
    _endTan.copy(_t);

    const rBotOut = radiusBot + outlineT;
    for (let c = 0; c < LIMB_CAP_RINGS; c++) {
      const phi = ((c + 1) / (LIMB_CAP_RINGS + 1)) * (Math.PI * 0.5);
      const sp = Math.sin(phi);
      const cp = Math.cos(phi);
      capCenter.copy(p2).addScaledVector(_endTan, sp * radiusBot);
      writeRing(LIMB_CAP_RINGS + LIMB_BODY_RINGS + c, capCenter, _n, _b, radiusBot * cp, rBotOut * cp);
    }
    mainPos[endPoleIdx * 3] = p2.x + _endTan.x * radiusBot;
    mainPos[endPoleIdx * 3 + 1] = p2.y + _endTan.y * radiusBot;
    mainPos[endPoleIdx * 3 + 2] = p2.z + _endTan.z * radiusBot;
    outPos[endPoleIdx * 3] = p2.x + _endTan.x * rBotOut;
    outPos[endPoleIdx * 3 + 1] = p2.y + _endTan.y * rBotOut;
    outPos[endPoleIdx * 3 + 2] = p2.z + _endTan.z * rBotOut;

    mainGeom.attributes.position.needsUpdate = true;
    mainGeom.computeVertexNormals();
    outGeom.attributes.position.needsUpdate = true;

    endMount.position.copy(p2);
    if (alignEndMount) {
      endMount.quaternion.setFromUnitVectors(_down, _endTan);
    }
  }

  return { group, endMount, updateCurve };
}

function buildBezierLockGeom(rootArr, tipArr, bendArr, baseR, segs = 10, rings = 7) {
  const p0 = new THREE.Vector3(...rootArr);
  const p2 = new THREE.Vector3(...tipArr);
  const p1 = p0.clone().add(p2).multiplyScalar(0.5).add(new THREE.Vector3(...bendArr));
  const chord = p2.clone().sub(p0).normalize();
  const ref = Math.abs(chord.y) < 0.85 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);

  const positions = [];
  const uvs = [];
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

    const r = baseR * Math.max(0.06, (1 - t) ** 0.68) * (k === 0 ? 0.92 : 1.0);
    for (let i = 0; i <= segs; i++) {
      const ang = (i / segs) * Math.PI * 2;
      const v = pos.clone()
        .addScaledVector(side, r * 1.15 * Math.cos(ang))
        .addScaledVector(binorm, r * 0.82 * Math.sin(ang));
      positions.push(v.x, v.y, v.z);
      uvs.push((i / segs) * 1.5, t);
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
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

/**
 * Watertight S-Wave Sculpted Hair Lock with full directional UVs + outward CCW winding + rounded poles.
 */
function buildWavyLockGeom(controlPts, baseR, tipR = 0.008, tubularSegs = 14, radialSegs = 8) {
  const curve = new THREE.CatmullRomCurve3(controlPts.map((p) => new THREE.Vector3(...p)));
  const frames = curve.computeFrenetFrames(tubularSegs, false);
  const positions = [];
  const uvs = [];
  const indices = [];
  const ringVerts = radialSegs + 1;

  for (let k = 0; k <= tubularSegs; k++) {
    const t = k / tubularSegs;
    const pos = curve.getPointAt(t);
    const N = frames.normals[k];
    const B = frames.binormals[k];
    const r = baseR * (1 - t * 0.72) + tipR * (t * 0.72);
    const swell = 1.0 + 0.10 * Math.sin(t * Math.PI);
    for (let i = 0; i <= radialSegs; i++) {
      const ang = (i / radialSegs) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      const v = pos.clone()
        .addScaledVector(N, r * swell * 1.12 * ca)
        .addScaledVector(B, r * swell * 0.80 * sa);
      positions.push(v.x, v.y, v.z);
      uvs.push((i / radialSegs) * 1.5, t);
    }
  }

  for (let k = 0; k < tubularSegs; k++) {
    for (let i = 0; i < radialSegs; i++) {
      const a = k * ringVerts + i;
      const b = a + 1;
      const c = a + ringVerts;
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }

  const startPos = curve.getPointAt(0).clone().addScaledVector(frames.tangents[0], -baseR * 0.55);
  const endPos = curve.getPointAt(1).clone().addScaledVector(frames.tangents[tubularSegs], tipR * 0.85);
  const startPoleIdx = positions.length / 3;
  positions.push(startPos.x, startPos.y, startPos.z);
  uvs.push(0.5, 0.0);
  const endPoleIdx = positions.length / 3;
  positions.push(endPos.x, endPos.y, endPos.z);
  uvs.push(0.5, 1.0);
  const lastRingBase = tubularSegs * ringVerts;

  for (let i = 0; i < radialSegs; i++) {
    indices.push(startPoleIdx, i + 1, i);
    indices.push(endPoleIdx, lastRingBase + i, lastRingBase + i + 1);
  }

  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

function buildFittedScalpGeom(phiFn, thickness = 0.016, segs = 32, rings = 8) {
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let r = 0; r <= rings; r++) {
    const frac = r / rings;
    const rimT = r === rings ? thickness * 0.50 : thickness;
    for (let s = 0; s <= segs; s++) {
      const th = (s / segs) * Math.PI * 2;
      const phi = phiFn(th) * frac;
      const p = headPoint(th, phi, rimT);
      positions.push(p.x, p.y, p.z);
      uvs.push((s / segs) * 4.0, frac);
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
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  g.setIndex(indices);
  g.computeVertexNormals();
  return g;
}

/**
 * Exact Red T-Shirt Kid Hair (1000326683.mp4 frames 00:00–00:14):
 * - Medium-length dark hair slicked cleanly back over an open forehead down to ear/upper-nape length
 * - Two distinct slender wavy/curly bundles falling down on EACH side of the forehead/temples (4 tendrils total)
 * - Short tousled medium-length flicks at the back/nape (neither too long nor too short; clears collar cleanly)
 */
function buildSlickBackTendrilHair(hairMat, outlineT, inkHex = INK_HEX) {
  const group = new THREE.Group();

  // Sleek combed-back medium scalp: open forehead (phi=46 deg in front), wraps temples (96 deg) & mid-nape (126 deg)
  const scalpGeom = cachedGeom('hero_slick_tendril_scalp_v1', () =>
    buildFittedScalpGeom((th) => {
      const front = Math.max(0, Math.cos(th));
      const back = Math.max(0, -Math.cos(th));
      const templeDip = Math.exp(-(((Math.abs(th) - 1.15) / 0.45) ** 2)) * 8;
      return THREE.MathUtils.degToRad(90 - 44 * (front ** 1.35) + 36 * (back ** 1.1) + templeDip);
    }, 0.020)
  );
  group.add(makeOutlinedPart('hero_slick_tendril_scalp_v1', scalpGeom, hairMat, outlineT * 0.78, true, inkHex));

  // Subtle combed-back crown volume sweep ridges (matches visible slicked-back hair flow in 00:06–00:07)
  const sweepSpecs = [
    ['hero_slick_ridge_l', [[-0.06, HEAD_YC + 0.175, 0.105], [-0.08, HEAD_YC + 0.214, -0.015], [-0.07, HEAD_YC + 0.165, -0.155]], 0.026, 0.022],
    ['hero_slick_ridge_r', [[0.06, HEAD_YC + 0.175, 0.105], [0.08, HEAD_YC + 0.214, -0.015], [0.07, HEAD_YC + 0.165, -0.155]], 0.026, 0.022],
  ];
  for (const [key, pts, r0, r1] of sweepSpecs) {
    const g = cachedGeom(key, () => buildWavyLockGeom(pts, r0, r1, 10, 8));
    group.add(makeOutlinedPart(key, g, hairMat, outlineT * 0.55, false, inkHex));
  }

  // TWO curly/wavy bundles falling down on EACH side of the forehead/temples (clears brows & eyes completely!)
  const makeSideTendrils = (sign) => {
    // Inner curly bundle: longer S-wave strand falling from outer forehead past outer eye/cheek down to jaw
    const innerKey = `hero_tendril_in_${sign > 0 ? 'r' : 'l'}`;
    const innerG = cachedGeom(innerKey, () => {
      const p0 = headPoint(THREE.MathUtils.degToRad(sign * 34), THREE.MathUtils.degToRad(48), 0.016);
      const p1 = headPoint(THREE.MathUtils.degToRad(sign * 44), THREE.MathUtils.degToRad(72), 0.024);
      const p2 = headPoint(THREE.MathUtils.degToRad(sign * 38), THREE.MathUtils.degToRad(98), 0.026);
      const p3 = headPoint(THREE.MathUtils.degToRad(sign * 46), THREE.MathUtils.degToRad(122), 0.028);
      return buildWavyLockGeom(
        [[p0.x, p0.y, p0.z], [p1.x, p1.y, p1.z], [p2.x, p2.y, p2.z], [p3.x, p3.y, p3.z]],
        0.019, 0.007, 14, 8,
      );
    });
    group.add(makeOutlinedPart(innerKey, innerG, hairMat, outlineT * 0.56, true, inkHex));

    // Outer companion curly bundle right beside it along the temple
    const outerKey = `hero_tendril_out_${sign > 0 ? 'r' : 'l'}`;
    const outerG = cachedGeom(outerKey, () => {
      const p0 = headPoint(THREE.MathUtils.degToRad(sign * 49), THREE.MathUtils.degToRad(54), 0.017);
      const p1 = headPoint(THREE.MathUtils.degToRad(sign * 58), THREE.MathUtils.degToRad(78), 0.025);
      const p2 = headPoint(THREE.MathUtils.degToRad(sign * 53), THREE.MathUtils.degToRad(100), 0.026);
      const p3 = headPoint(THREE.MathUtils.degToRad(sign * 60), THREE.MathUtils.degToRad(116), 0.028);
      return buildWavyLockGeom(
        [[p0.x, p0.y, p0.z], [p1.x, p1.y, p1.z], [p2.x, p2.y, p2.z], [p3.x, p3.y, p3.z]],
        0.017, 0.007, 12, 8,
      );
    });
    group.add(makeOutlinedPart(outerKey, outerG, hairMat, outlineT * 0.54, true, inkHex));
  };
  makeSideTendrils(-1);
  makeSideTendrils(1);

  // Medium-length tousled nape/back flicks (stops cleanly at mid-neck above hoodie collar, matching 00:00–00:01)
  const napeLocks = [
    ['hero_nape_l2', [[-0.175, HEAD_YC + 0.020, -0.095], [-0.205, HEAD_YC - 0.075, -0.115], [-0.228, HEAD_YC - 0.145, -0.125]], 0.036, 0.013],
    ['hero_nape_l1', [[-0.105, HEAD_YC + 0.015, -0.165], [-0.118, HEAD_YC - 0.085, -0.188], [-0.132, HEAD_YC - 0.155, -0.202]], 0.042, 0.016],
    ['hero_nape_c',  [[0.000,  HEAD_YC + 0.015, -0.192], [0.005,  HEAD_YC - 0.085, -0.208], [0.012,  HEAD_YC - 0.158, -0.220]], 0.046, 0.018],
    ['hero_nape_r1', [[0.105,  HEAD_YC + 0.015, -0.165], [0.118,  HEAD_YC - 0.085, -0.188], [0.132,  HEAD_YC - 0.155, -0.202]], 0.042, 0.016],
    ['hero_nape_r2', [[0.175,  HEAD_YC + 0.020, -0.095], [0.205,  HEAD_YC - 0.075, -0.115], [0.228,  HEAD_YC - 0.145, -0.125]], 0.036, 0.013],
  ];
  for (const [key, pts, r0, r1] of napeLocks) {
    const g = cachedGeom(key, () => buildWavyLockGeom(pts, r0, r1, 10, 8));
    group.add(makeOutlinedPart(key, g, hairMat, outlineT * 0.68, true, inkHex));
  }

  return group;
}

function buildFullBeardGroup(hairMat, outlineT, inkHex = INK_HEX) {
  const group = new THREE.Group();

  const beardGeom = cachedGeom('luckbloxx_full_beard_v3', () => {
    const nu = 28;
    const nv = 10;
    const positions = [];
    const uvs = [];
    const indices = [];
    for (let iv = 0; iv <= nv; iv++) {
      const v = iv / nv;
      for (let iu = 0; iu <= nu; iu++) {
        const u = iu / nu;
        const theta = (u - 0.5) * Math.PI * 1.44;
        const absTh = Math.abs(theta);
        const frontMask = Math.exp(-((absTh / 0.84) ** 2.6));
        const phiTop = THREE.MathUtils.degToRad(84 + 54 * frontMask);
        const phiBot = THREE.MathUtils.degToRad(166);
        const phi = phiTop + (phiBot - phiTop) * v;
        const topTaper = iv === 0 ? 0.0 : Math.min(1.0, v * 3.0);
        const sideTaper = (iu === 0 || iu === nu || iv === nv) ? 0.25 : 1.0;
        const thick = (0.017 + 0.006 * Math.sin(v * Math.PI)) * topTaper * sideTaper;
        const p = headPoint(theta, phi, thick);
        positions.push(p.x, p.y, p.z);
        uvs.push(u * 3.0, v);
      }
    }
    for (let iv = 0; iv < nv; iv++) {
      for (let iu = 0; iu < nu; iu++) {
        const a = iv * (nu + 1) + iu;
        const b = a + 1;
        const c = a + (nu + 1);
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
  });
  group.add(makeOutlinedPart('luckbloxx_full_beard_v3', beardGeom, hairMat, outlineT * 0.70, true, inkHex));

  const stacheG = cachedGeom('luckbloxx_stache_v2', () => {
    const pts = [
      headPoint(THREE.MathUtils.degToRad(-24), THREE.MathUtils.degToRad(113), 0.010),
      headPoint(THREE.MathUtils.degToRad(-12), THREE.MathUtils.degToRad(116.5), 0.012),
      headPoint(THREE.MathUtils.degToRad(0), THREE.MathUtils.degToRad(115.5), 0.013),
      headPoint(THREE.MathUtils.degToRad(12), THREE.MathUtils.degToRad(116.5), 0.012),
      headPoint(THREE.MathUtils.degToRad(24), THREE.MathUtils.degToRad(113), 0.010),
    ];
    return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 18, 0.0145, 8, false);
  });
  group.add(makeOutlinedPart('luckbloxx_stache_v2', stacheG, hairMat, outlineT * 0.42, false, inkHex));

  return group;
}

function buildLuckBloxxSpikyHair(hairMat, outlineT, inkHex = INK_HEX) {
  const group = new THREE.Group();

  const scalpGeom = cachedGeom('hair_luckbloxx_spiky_cap_v2', () =>
    buildFittedScalpGeom((th) => {
      const front = Math.max(0, Math.cos(th));
      const notch = Math.exp(-((th / 0.24) ** 2)) * 12;
      return THREE.MathUtils.degToRad(94 - 38 * (front ** 1.3) - notch + 18 * Math.max(0, -Math.cos(th)));
    }, 0.022)
  );
  group.add(makeOutlinedPart('hair_luckbloxx_spiky_cap_v2', scalpGeom, hairMat, outlineT * 0.80, true, inkHex));

  const tuftSpecs = [
    ['lb_tuft_v3_0', [-0.14, HEAD_YC + 0.13, 0.02], [-0.23, HEAD_YC + 0.17, 0.00], [-0.02, 0.015, 0.00], 0.048],
    ['lb_tuft_v3_1', [-0.08, HEAD_YC + 0.17, 0.03], [-0.12, HEAD_YC + 0.24, 0.01], [-0.015, 0.018, 0.00], 0.052],
    ['lb_tuft_v3_2', [0.00, HEAD_YC + 0.18, 0.02], [0.015, HEAD_YC + 0.245, 0.00], [0.01, 0.018, 0.00], 0.054],
    ['lb_tuft_v3_3', [0.09, HEAD_YC + 0.17, 0.03], [0.13, HEAD_YC + 0.235, 0.01], [0.015, 0.018, 0.00], 0.050],
    ['lb_tuft_v3_4', [0.14, HEAD_YC + 0.13, 0.02], [0.23, HEAD_YC + 0.17, 0.00], [0.02, 0.015, 0.00], 0.048],
    ['lb_tuft_v3_5', [-0.16, HEAD_YC + 0.07, -0.02], [-0.235, HEAD_YC + 0.085, -0.04], [-0.015, 0.01, 0.00], 0.046],
    ['lb_tuft_v3_6', [0.16, HEAD_YC + 0.07, -0.02], [0.235, HEAD_YC + 0.085, -0.04], [0.015, 0.01, 0.00], 0.046],
  ];
  for (const [key, r, t, b, rad] of tuftSpecs) {
    const g = cachedGeom(key, () => buildBezierLockGeom(r, t, b, rad, 8, 5));
    group.add(makeOutlinedPart(key, g, hairMat, outlineT * 0.72, true, inkHex));
  }
  return group;
}

function buildLuckBloxxPartedHair(hairMat, outlineT, inkHex = INK_HEX) {
  const group = new THREE.Group();

  const capGeom = cachedGeom('hair_luckbloxx_parted_cap_v2', () =>
    buildFittedScalpGeom((th) => {
      const front = Math.max(0, Math.cos(th));
      const partNotch = Math.exp(-((th / 0.22) ** 2)) * 18;
      return THREE.MathUtils.degToRad(84 - 28 * (front ** 1.3) - partNotch + 16 * Math.max(0, -Math.cos(th)));
    }, 0.018)
  );
  group.add(makeOutlinedPart('hair_luckbloxx_parted_cap_v2', capGeom, hairMat, outlineT * 0.80, true, inkHex));

  const buildHugBang = (sign) => {
    const p0 = headPoint(THREE.MathUtils.degToRad(sign * 4), THREE.MathUtils.degToRad(40), 0.015);
    const p1 = headPoint(THREE.MathUtils.degToRad(sign * 19), THREE.MathUtils.degToRad(50), 0.018);
    const p2 = headPoint(THREE.MathUtils.degToRad(sign * 34), THREE.MathUtils.degToRad(62), 0.014);
    const bend = p1.clone().sub(p0.clone().add(p2).multiplyScalar(0.5));
    return buildBezierLockGeom([p0.x, p0.y, p0.z], [p2.x, p2.y, p2.z], [bend.x, bend.y, bend.z], 0.032, 8, 6);
  };

  const bangL = cachedGeom('lb_bang_v3_l', () => buildHugBang(-1));
  const bangR = cachedGeom('lb_bang_v3_r', () => buildHugBang(1));
  group.add(makeOutlinedPart('lb_bang_v3_l', bangL, hairMat, outlineT * 0.62, false, inkHex));
  group.add(makeOutlinedPart('lb_bang_v3_r', bangR, hairMat, outlineT * 0.62, false, inkHex));
  return group;
}

function buildCrowdHairGroup(style, hairMat, outlineT, inkHex = INK_HEX) {
  if (style === 'hero_slick_tendrils') return buildSlickBackTendrilHair(hairMat, outlineT, inkHex);
  if (style === 'luckbloxx_spiky') return buildLuckBloxxSpikyHair(hairMat, outlineT, inkHex);
  if (style === 'luckbloxx_parted') return buildLuckBloxxPartedHair(hairMat, outlineT, inkHex);

  const group = new THREE.Group();
  if (style === 'elder_tufts') {
    const puffG = cachedGeom('hair_elder_puff', () => new THREE.SphereGeometry(0.054, 12, 8));
    for (const sx of [-1, 1]) {
      const m1 = makeOutlinedPart('hair_elder_puff', puffG, hairMat, outlineT * 0.78, true, inkHex);
      m1.position.set(sx * (HEAD_RX + 0.003), HEAD_YC + 0.042, -0.015);
      m1.scale.set(0.82, 1.15, 1.10);
      group.add(m1);
    }
    return group;
  }

  const phiMap = {
    side_part_bob: (th) => {
      const front = Math.max(0, Math.cos(th));
      const asym = 0.5 + 0.5 * Math.sin(th + 0.6);
      return THREE.MathUtils.degToRad(84 - 28 * front + 10 * front * asym + 18 * Math.max(0, -Math.cos(th)));
    },
    long_bob: (th) => THREE.MathUtils.degToRad(110 - 54 * (Math.max(0, Math.cos(th)) ** 1.4) + 12 * Math.max(0, -Math.cos(th))),
    twin_buns: (th) => THREE.MathUtils.degToRad(80 - 28 * Math.max(0, Math.cos(th)) + 14 * Math.max(0, -Math.cos(th))),
    high_ponytail: (th) => THREE.MathUtils.degToRad(78 - 26 * Math.max(0, Math.cos(th)) + 14 * Math.max(0, -Math.cos(th))),
    curly_cap: (th) => THREE.MathUtils.degToRad(74 - 24 * Math.max(0, Math.cos(th)) + 14 * Math.max(0, -Math.cos(th))),
    wavy_curtains: (th) => {
      const front = Math.max(0, Math.cos(th));
      return THREE.MathUtils.degToRad(88 - 26 * front - 14 * (front ** 4) + 14 * Math.max(0, -Math.cos(th)));
    },
    top_bun: (th) => THREE.MathUtils.degToRad(76 - 24 * Math.max(0, Math.cos(th)) + 14 * Math.max(0, -Math.cos(th))),
  };

  const fn = phiMap[style] || phiMap.side_part_bob;
  const capGeom = cachedGeom(`hair_cap_v4_${style}`, () => buildFittedScalpGeom(fn, 0.017));
  group.add(makeOutlinedPart(`hair_cap_v4_${style}`, capGeom, hairMat, outlineT * 0.80, true, inkHex));

  if (style === 'twin_buns') {
    const bunG = cachedGeom('hair_bun', () => new THREE.SphereGeometry(0.062, 12, 10));
    for (const sx of [-1, 1]) {
      const b = makeOutlinedPart('hair_bun', bunG, hairMat, outlineT * 0.78, true, inkHex);
      b.position.set(sx * 0.188, HEAD_YC + 0.146, -0.045);
      group.add(b);
    }
  } else if (style === 'top_bun') {
    const bunG = cachedGeom('hair_bun', () => new THREE.SphereGeometry(0.062, 12, 10));
    const b = makeOutlinedPart('hair_bun', bunG, hairMat, outlineT * 0.78, true, inkHex);
    b.position.set(0, HEAD_YC + HEAD_RY + 0.040, -0.045);
    b.scale.set(1.08, 0.92, 1.08);
    group.add(b);
  } else if (style === 'high_ponytail') {
    const ponyG = cachedGeom('hair_ponytail_v3', () =>
      buildBezierLockGeom([0, HEAD_YC + 0.138, -0.162], [0, HEAD_YC - 0.025, -0.292], [0, 0.048, -0.075], 0.050)
    );
    group.add(makeOutlinedPart('hair_ponytail_v3', ponyG, hairMat, outlineT * 0.78, true, inkHex));
  } else if (style === 'curly_cap') {
    const curlG = cachedGeom('hair_curl_puff', () => new THREE.SphereGeometry(0.058, 10, 8));
    const coords = [
      [-0.135, HEAD_YC + 0.148, 0.04],
      [0.0, HEAD_YC + 0.178, 0.07],
      [0.135, HEAD_YC + 0.148, 0.04],
      [-0.125, HEAD_YC + 0.164, -0.07],
      [0.125, HEAD_YC + 0.164, -0.07],
      [0.0, HEAD_YC + 0.202, -0.01],
    ];
    for (const [cx, cy, cz] of coords) {
      const m = makeOutlinedPart('hair_curl_puff', curlG, hairMat, outlineT * 0.70, true, inkHex);
      m.position.set(cx, cy, cz);
      m.scale.set(1.08, 0.92, 1.08);
      group.add(m);
    }
  }
  return group;
}

function buildCartoonHandGroup(sx, skinMat, outlineT, inkHex = INK_HEX) {
  const g = new THREE.Group();
  const palmG = cachedGeom('hand_palm', () => {
    const p = new THREE.SphereGeometry(0.032, 12, 10);
    p.scale(1.08, 1.02, 0.66);
    return p;
  });
  const fingerG = cachedGeom('hand_finger', () => new THREE.CapsuleGeometry(0.0082, 0.024, 4, 8));
  const thumbG = cachedGeom('hand_thumb', () => new THREE.CapsuleGeometry(0.0090, 0.020, 4, 8));

  const palm = makeOutlinedPart('hand_palm', palmG, skinMat, outlineT * 0.56, true, inkHex);
  palm.position.set(0, -0.012, 0);
  g.add(palm);

  const fingerSpecs = [
    [-0.022, -0.044, 0.002, 0.90, -0.14],
    [-0.007, -0.048, 0.005, 1.04, -0.04],
    [0.008, -0.048, 0.005, 1.02, 0.05],
    [0.022, -0.043, 0.001, 0.86, 0.15],
  ];
  for (const [fx, fy, fz, scY, rotZ] of fingerSpecs) {
    const f = makeOutlinedPart('hand_finger', fingerG, skinMat, outlineT * 0.45, true, inkHex);
    f.position.set(fx * sx, fy, fz);
    f.scale.set(1, scY, 1);
    f.rotation.z = rotZ * sx;
    f.rotation.x = 0.12;
    g.add(f);
  }

  const thumb = makeOutlinedPart('hand_thumb', thumbG, skinMat, outlineT * 0.45, true, inkHex);
  thumb.position.set(-0.032 * sx, -0.018, 0.015);
  thumb.rotation.z = -0.78 * sx;
  thumb.rotation.x = 0.35;
  g.add(thumb);

  return g;
}

function buildCartoonSneakerGroup(shoeMat, soleMat, outlineT, inkHex = INK_HEX) {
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
  const sole = makeOutlinedPart('sneaker_sole', soleG, soleMat, outlineT * 0.50, true, inkHex);
  sole.position.set(0, -0.044, 0.032);
  g.add(sole);

  const upperG = cachedGeom('sneaker_upper', () => {
    const u = new THREE.SphereGeometry(0.050, 14, 10);
    u.scale(0.92, 0.68, 1.48);
    return u;
  });
  const upper = makeOutlinedPart('sneaker_upper', upperG, shoeMat, outlineT * 0.68, true, inkHex);
  upper.position.set(0, -0.024, 0.020);
  g.add(upper);

  const toeG = cachedGeom('sneaker_toe', () => {
    const t = new THREE.SphereGeometry(0.044, 14, 10);
    t.scale(0.98, 0.62, 1.05);
    return t;
  });
  const toe = makeOutlinedPart('sneaker_toe', toeG, soleMat, outlineT * 0.55, true, inkHex);
  toe.position.set(0, -0.030, 0.082);
  g.add(toe);

  const laceG = cachedGeom('sneaker_lace', () => new THREE.CapsuleGeometry(0.0045, 0.042, 4, 6));
  for (let i = 0; i < 3; i++) {
    const lace = new THREE.Mesh(laceG, soleMat);
    lace.rotation.z = Math.PI * 0.5;
    lace.position.set(0, 0.004 - i * 0.007, 0.044 + i * 0.015);
    lace.castShadow = false;
    lace.userData.noOutline = true;
    g.add(lace);
  }

  return g;
}

function getFaceMaterial(state) {
  const key = `unified_face_v9_${state}`;
  if (_faceMatCache.has(key)) return _faceMatCache.get(key);

  const S = 512;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, S, S);

  const ink = '#191042';
  const eyeDarkBlue = '#140A54';
  const eyePurple = '#5A28E8';
  const lx = S * 0.29;
  const rx = S * 0.71;
  const ey = S * 0.58;
  const my = S * 0.80;
  const ERX = 56;
  const ERY = 78;

  ctx.strokeStyle = ink;
  ctx.fillStyle = ink;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  const drawPurpleBlueEye = (cx, cy, erx = ERX, ery = ERY, flatTopLid = false) => {
    ctx.save();
    ctx.beginPath();
    if (flatTopLid) {
      const lidY = cy - ery * 0.44;
      ctx.ellipse(cx, cy, erx, ery * 0.86, 0, 0, Math.PI * 2);
      ctx.clip();
      ctx.fillStyle = eyeDarkBlue;
      ctx.fillRect(cx - erx - 4, lidY, erx * 2 + 8, ery * 2);
      ctx.fillStyle = eyePurple;
      ctx.beginPath();
      ctx.ellipse(cx, cy + ery * 0.58, erx * 0.82, ery * 0.46, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath();
      ctx.arc(cx + erx * 0.24, cy - ery * 0.05, erx * 0.23, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      ctx.strokeStyle = ink;
      ctx.lineWidth = 22;
      ctx.beginPath();
      ctx.moveTo(cx - erx * 1.18, cy - ery * 0.44);
      ctx.lineTo(cx + erx * 1.18, cy - ery * 0.44);
      ctx.stroke();
    } else {
      ctx.ellipse(cx, cy, erx, ery, 0, 0, Math.PI * 2);
      ctx.fillStyle = eyeDarkBlue;
      ctx.fill();
      ctx.clip();
      ctx.fillStyle = eyePurple;
      ctx.beginPath();
      ctx.ellipse(cx, cy + ery * 0.58, erx * 0.86, ery * 0.48, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath();
      ctx.ellipse(cx + erx * 0.25, cy - ery * 0.24, erx * 0.32, ery * 0.24, -0.20, 0, Math.PI * 2);
      ctx.fill();
      ctx.beginPath();
      ctx.ellipse(cx - erx * 0.22, cy + ery * 0.36, erx * 0.14, ery * 0.11, 0.25, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  };

  const drawBoldArchBrow = (x1, y1, cx, cy, x2, y2, width = 26) => {
    ctx.strokeStyle = ink;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.quadraticCurveTo(cx, cy, x2, y2);
    ctx.stroke();
  };

  const drawPeachBlush = (alpha = 0.46) => {
    ctx.fillStyle = `rgba(246, 165, 152, ${alpha})`;
    ctx.beginPath();
    ctx.ellipse(lx - 54, ey + 68, 34, 18, -0.06, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.ellipse(rx + 54, ey + 68, 34, 18, 0.06, 0, Math.PI * 2);
    ctx.fill();
  };

  if (state === 'joy') {
    drawPeachBlush(0.50);
    const joyH = 90;
    for (const cx of [lx, rx]) {
      ctx.fillStyle = '#1E1C28';
      ctx.beginPath();
      ctx.ellipse(cx, ey, 56, joyH, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath();
      ctx.ellipse(cx + 56 * 0.26, ey - joyH * 0.27, 56 * 0.34, joyH * 0.26, -0.20, 0, Math.PI * 2);
      ctx.fill();
      ctx.beginPath();
      ctx.ellipse(cx - 56 * 0.22, ey + joyH * 0.36, 56 * 0.14, joyH * 0.11, 0.28, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(S * 0.37, my - 14);
    ctx.quadraticCurveTo(S * 0.50, my - 8, S * 0.63, my - 14);
    ctx.bezierCurveTo(S * 0.63, my + 40, S * 0.37, my + 40, S * 0.37, my - 14);
    ctx.closePath();
    ctx.fillStyle = '#5E1824';
    ctx.fill();
    ctx.clip();
    ctx.fillStyle = '#F06E7E';
    ctx.beginPath();
    ctx.ellipse(S * 0.50, my + 24, 42, 22, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
    ctx.strokeStyle = '#1E1C28';
    ctx.lineWidth = 12;
    ctx.beginPath();
    ctx.moveTo(S * 0.37, my - 14);
    ctx.quadraticCurveTo(S * 0.50, my - 8, S * 0.63, my - 14);
    ctx.bezierCurveTo(S * 0.63, my + 40, S * 0.37, my + 40, S * 0.37, my - 14);
    ctx.closePath();
    ctx.stroke();
  } else if (state === 'shock' || state === 'panic') {
    drawPurpleBlueEye(lx, ey, ERX, ERY + 8, false);
    drawPurpleBlueEye(rx, ey, ERX, ERY + 8, false);
    drawBoldArchBrow(lx - 58, ey - 102, lx, ey - 134, lx + 52, ey - 108, 24);
    drawBoldArchBrow(rx - 52, ey - 108, rx, ey - 134, rx + 58, ey - 102, 24);
    ctx.fillStyle = ink;
    ctx.beginPath();
    ctx.ellipse(S * 0.50, my + 2, 26, 34, 0, 0, Math.PI * 2);
    ctx.fill();
  } else if (state === 'sad' || state === 'sad_bearded') {
    const mY = state === 'sad_bearded' ? S * 0.88 : my;
    drawPurpleBlueEye(lx, ey, ERX, ERY + 2, false);
    drawPurpleBlueEye(rx, ey, ERX, ERY + 2, false);
    drawBoldArchBrow(lx - 58, ey - 94, lx - 2, ey - 114, lx + 52, ey - 122, 24);
    drawBoldArchBrow(rx - 52, ey - 122, rx + 2, ey - 114, rx + 58, ey - 94, 24);
    ctx.strokeStyle = ink;
    ctx.lineWidth = 15;
    ctx.beginPath();
    ctx.moveTo(S * 0.41, mY + 10);
    ctx.quadraticCurveTo(S * 0.50, mY - 12, S * 0.59, mY + 10);
    ctx.stroke();
  } else if (state === 'happy') {
    drawPeachBlush(0.46);
    drawPurpleBlueEye(lx, ey, ERX, ERY + 4, false);
    drawPurpleBlueEye(rx, ey, ERX, ERY + 4, false);
    drawBoldArchBrow(lx - 58, ey - 98, lx, ey - 132, lx + 52, ey - 104, 25);
    drawBoldArchBrow(rx - 52, ey - 104, rx, ey - 132, rx + 58, ey - 98, 25);
    ctx.strokeStyle = ink;
    ctx.lineWidth = 17;
    ctx.beginPath();
    ctx.moveTo(S * 0.39, my - 6);
    ctx.quadraticCurveTo(S * 0.50, my + 26, S * 0.61, my - 6);
    ctx.stroke();
  } else if (state === 'cheer') {
    drawPeachBlush(0.46);
    drawPurpleBlueEye(lx, ey, ERX, ERY + 4, false);
    drawPurpleBlueEye(rx, ey, ERX, ERY + 4, false);
    drawBoldArchBrow(lx - 58, ey - 98, lx, ey - 134, lx + 52, ey - 104, 25);
    drawBoldArchBrow(rx - 52, ey - 104, rx, ey - 134, rx + 58, ey - 98, 25);
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(S * 0.36, my - 16);
    ctx.quadraticCurveTo(S * 0.50, my - 10, S * 0.64, my - 16);
    ctx.bezierCurveTo(S * 0.64, my + 40, S * 0.36, my + 40, S * 0.36, my - 16);
    ctx.closePath();
    ctx.fillStyle = '#5E1824';
    ctx.fill();
    ctx.clip();
    ctx.fillStyle = '#F06E7E';
    ctx.beginPath();
    ctx.ellipse(S * 0.50, my + 26, 44, 22, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
    ctx.strokeStyle = ink;
    ctx.lineWidth = 12;
    ctx.beginPath();
    ctx.moveTo(S * 0.36, my - 16);
    ctx.quadraticCurveTo(S * 0.50, my - 10, S * 0.64, my - 16);
    ctx.bezierCurveTo(S * 0.64, my + 40, S * 0.36, my + 40, S * 0.36, my - 16);
    ctx.closePath();
    ctx.stroke();
  } else if (state === 'awkward') {
    drawPeachBlush(0.42);
    drawPurpleBlueEye(lx, ey + 4, ERX, ERY, true);
    drawPurpleBlueEye(rx, ey + 4, ERX, ERY, true);
    drawBoldArchBrow(lx - 58, ey - 70, lx, ey - 84, lx + 54, ey - 78, 24);
    drawBoldArchBrow(rx - 54, ey - 78, rx, ey - 84, rx + 58, ey - 70, 24);
    ctx.strokeStyle = ink;
    ctx.lineWidth = 15;
    ctx.beginPath();
    ctx.moveTo(S * 0.40, my + 4);
    ctx.quadraticCurveTo(S * 0.46, my - 8, S * 0.52, my + 4);
    ctx.quadraticCurveTo(S * 0.57, my + 12, S * 0.61, my + 2);
    ctx.stroke();
    ctx.fillStyle = '#58C4FF';
    ctx.beginPath();
    ctx.ellipse(S * 0.85, S * 0.30, 12, 22, 0, 0, Math.PI * 2);
    ctx.fill();
  } else {
    drawPurpleBlueEye(lx, ey + 4, ERX, ERY, true);
    drawPurpleBlueEye(rx, ey + 4, ERX, ERY, true);
    drawBoldArchBrow(lx - 60, ey - 72, lx, ey - 94, lx + 56, ey - 74, 26);
    drawBoldArchBrow(rx - 56, ey - 74, rx, ey - 94, rx + 60, ey - 72, 26);
    ctx.strokeStyle = ink;
    ctx.lineWidth = 17;
    ctx.beginPath();
    ctx.moveTo(S * 0.41, my - 4);
    ctx.quadraticCurveTo(S * 0.50, my + 20, S * 0.59, my - 6);
    ctx.stroke();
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
  _faceMatCache.set(key, mat);
  return mat;
}

function buildGlassesGroup(square = false) {
  const g = new THREE.Group();
  const mat = getOutlineMaterial(INK_HEX);
  const gz = HEAD_RZ + 0.010;
  const gy = HEAD_YC - 0.022;
  const rimG = cachedGeom(square ? 'glass_rim_sq_v2' : 'glass_rim_rd_v2', () =>
    new THREE.TorusGeometry(square ? 0.064 : 0.058, 0.0062, 8, square ? 4 : 20)
  );
  for (const sx of [-1, 1]) {
    const rim = new THREE.Mesh(rimG, mat);
    rim.position.set(sx * 0.078, gy, gz);
    if (square) rim.rotation.z = Math.PI * 0.25;
    rim.castShadow = false;
    rim.userData.noOutline = true;
    g.add(rim);
  }
  const brG = cachedGeom('glass_bridge', () => new THREE.BoxGeometry(0.044, 0.0085, 0.0085));
  const br = new THREE.Mesh(brG, mat);
  br.position.set(0, gy, gz);
  br.castShadow = false;
  br.userData.noOutline = true;
  g.add(br);
  return g;
}

export function createCharacter(opts = {}) {
  const {
    height = 1.74, // Real-life adult/teen human scale (meters)
    shirtHex = '#565E6C',
    pantsHex = '#324B74',
    hairHex = '#181620',
    skinHex = '#FFF6EE', // Lighter bright fair skin for Hero & entire crowd
    shoeHex = '#2D3440',
    hairStyle = 'hero_slick_tendrils',
    expression = 'confident',
    hasHoodie = true,
    hasFullBeard = false,
    hasRedBracelet = false,
    hasGlasses = false,
    squareGlasses = false,
    logoMat = null,
    levelText = '',
    hairVar = 0,
    inkHex = INK_HEX,
  } = opts;

  const s = height / 1.25;
  const outlineT = 0.0078;

  // Bright warm-fair skin with subtle 0.10 shadow lift so backlit faces stay fair (never murky grey or washed out)
  const skinMat = makeToonMat(skinHex, { emissiveHex: '#FFF2E6', emissiveIntensity: 0.10 });
  const shirtMat = makeToonMat(shirtHex);
  const pocketColor = new THREE.Color(shirtHex).multiplyScalar(0.84).getStyle();
  const pocketMat = makeToonMat(pocketColor);
  const pantsMat = makeToonMat(pantsHex);
  // Textured combed hair-strand material across Hero AND every crowd character
  const hairMat = makeHairToonMat(hairHex);
  const shoeMat = makeToonMat(shoeHex);
  const soleMat = makeToonMat('#F8FAFC');
  const stringMat = makeToonMat('#E2E8F0');

  const root = new THREE.Group();
  root.scale.setScalar(s);

  const hip = new THREE.Group();
  hip.position.set(0, 0.49, 0);
  root.add(hip);

  const torsoGeom = cachedGeom('char_torso', buildTorsoGeom);
  hip.add(makeOutlinedPart('char_torso', torsoGeom, shirtMat, outlineT, true, inkHex));

  if (hasHoodie) {
    const hemGeom = cachedGeom('char_hem', () => {
      const g = new THREE.TorusGeometry(0.122, 0.017, 10, 22);
      g.rotateX(Math.PI * 0.5);
      g.scale(1.16, 1.0, 0.74);
      return g;
    });
    const hem = makeOutlinedPart('char_hem', hemGeom, pocketMat, outlineT * 0.65, true, inkHex);
    hem.position.set(0, 0.015, 0);
    hip.add(hem);

    const pocketGeom = cachedGeom('char_pocket', () => new THREE.BoxGeometry(0.175, 0.095, 0.032));
    const pocket = makeOutlinedPart('char_pocket', pocketGeom, pocketMat, outlineT * 0.6, true, inkHex);
    pocket.position.set(0, 0.086, 0.082);
    hip.add(pocket);

    const hoodGeom = cachedGeom('char_hood', () => {
      const g = new THREE.SphereGeometry(0.115, 16, 12);
      g.scale(1.02, 0.52, 0.58);
      return g;
    });
    const hood = makeOutlinedPart('char_hood', hoodGeom, shirtMat, outlineT * 0.78, true, inkHex);
    hood.position.set(0, 0.348, -0.078);
    hood.rotation.x = THREE.MathUtils.degToRad(16);
    hip.add(hood);

    const collarGeom = cachedGeom('char_collar', () => {
      const g = new THREE.TorusGeometry(0.082, 0.024, 10, 20);
      g.rotateX(Math.PI * 0.5);
      return g;
    });
    const collar = makeOutlinedPart('char_collar', collarGeom, shirtMat, outlineT * 0.65, true, inkHex);
    collar.position.set(0, 0.382, -0.008);
    collar.rotation.x = THREE.MathUtils.degToRad(-10);
    hip.add(collar);

    const strGeom = cachedGeom('char_string', () => new THREE.CapsuleGeometry(0.0044, 0.060, 4, 8));
    for (const sx of [-1, 1]) {
      const st = makeOutlinedPart('char_string', strGeom, stringMat, 0.0020, true, inkHex);
      st.position.set(sx * 0.025, 0.332, 0.091);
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
    frontLogo.userData.noOutline = true;
    hip.add(frontLogo);

    const backLogoGeom = cachedGeom('char_back_logo', () =>
      buildCurvedHoodieLogoGeom(0.228, 0.0, 0.178, true, 0.0048)
    );
    const backLogo = new THREE.Mesh(backLogoGeom, logoMat);
    backLogo.castShadow = false;
    backLogo.receiveShadow = true;
    backLogo.userData.noOutline = true;
    hip.add(backLogo);
  }

  const headPivot = new THREE.Group();
  headPivot.position.set(0, 0.388, 0);
  hip.add(headPivot);

  const headGeom = cachedGeom('char_head_v2', buildMarshmallowHeadGeom);
  const headMesh = makeOutlinedPart('char_head_v2', headGeom, skinMat, outlineT, true, inkHex);
  headPivot.add(headMesh);

  const resolvedExpr = hasFullBeard ? 'sad_bearded' : expression;
  const faceGeom = cachedGeom('char_face_patch_v4', buildCurvedFacePatchGeom);
  const faceMesh = new THREE.Mesh(faceGeom, getFaceMaterial(resolvedExpr));
  faceMesh.castShadow = false;
  faceMesh.receiveShadow = false;
  faceMesh.userData.noOutline = true;
  headPivot.add(faceMesh);

  if (hairStyle === 'hero_slick_tendrils') {
    headPivot.add(buildSlickBackTendrilHair(hairMat, outlineT, inkHex));
  } else if (hairStyle && hairStyle !== 'none') {
    const hairGroup = buildCrowdHairGroup(hairStyle, hairMat, outlineT, inkHex);
    hairGroup.scale.set(1 + 0.025 * hairVar, 1 + 0.025 * Math.abs(hairVar), 1);
    hairGroup.rotation.y = THREE.MathUtils.degToRad(5 * hairVar);
    headPivot.add(hairGroup);
  }

  if (hasFullBeard) {
    headPivot.add(buildFullBeardGroup(hairMat, outlineT, inkHex));
  }

  if (hasGlasses) {
    headPivot.add(buildGlassesGroup(squareGlasses));
  }

  const arms = {};
  const ARM_L1 = 0.155;
  const ARM_L2 = 0.148;
  const braceG = cachedGeom('char_brace', () => new THREE.CylinderGeometry(0.039, 0.039, 0.026, 14));

  for (const [side, sx] of [['l', 1], ['r', -1]]) {
    const limb = createRubberHoseLimb({
      radiusTop: 0.038,
      radiusBot: 0.033,
      mat: shirtMat,
      outlineT: outlineT * 0.76,
      inkHex,
    });
    limb.group.position.set(sx * 0.154, 0.330, 0);
    hip.add(limb.group);

    const handGrp = buildCartoonHandGroup(sx, skinMat, outlineT, inkHex);
    handGrp.position.set(0, -0.010, 0);
    limb.endMount.add(handGrp);

    if (hasRedBracelet && side === 'r') {
      const br = makeOutlinedPart('char_brace', braceG, makeToonMat('#EF4444'), outlineT * 0.42, true, inkHex);
      br.position.set(0, 0.014, 0);
      limb.endMount.add(br);
    }
    arms[side] = { limb, sx };
  }

  const legs = {};
  const LEG_L1 = 0.220;
  const LEG_L2 = 0.215;

  for (const [side, sx] of [['l', 1], ['r', -1]]) {
    const limb = createRubberHoseLimb({
      radiusTop: 0.044,
      radiusBot: 0.038,
      mat: pantsMat,
      outlineT: outlineT * 0.78,
      inkHex,
    });
    limb.group.position.set(sx * 0.066, 0.015, 0);
    hip.add(limb.group);

    const sneaker = buildCartoonSneakerGroup(shoeMat, soleMat, outlineT, inkHex);
    limb.endMount.add(sneaker);
    legs[side] = { limb, sx };
  }

  const _p0 = new THREE.Vector3(0, 0, 0);
  const _p1 = new THREE.Vector3();
  const _p2 = new THREE.Vector3();
  const _v2 = new THREE.Vector3();
  const _eul = new THREE.Euler();
  const _bendQ = new THREE.Quaternion();
  const _axis = new THREE.Vector3();

  function setArmPose(side, { swingX = 0, swingZ = 0, bend = 0.45, bendOut = 0.0 } = {}) {
    const rec = arms[side];
    if (!rec) return;
    _eul.set(swingX, 0, swingZ, 'XYZ');
    _p1.set(0, -ARM_L1, 0).applyEuler(_eul);
    _v2.copy(_p1).normalize().multiplyScalar(ARM_L2);
    _axis.set(1, 0, bendOut * rec.sx).normalize();
    _bendQ.setFromAxisAngle(_axis, -bend);
    _v2.applyQuaternion(_bendQ);
    _p2.copy(_p1).add(_v2);
    rec.limb.updateCurve(_p0, _p1, _p2, true);
  }

  function setLegPose(side, { swingX = 0, swingZ = 0, bend = 0.12 } = {}) {
    const rec = legs[side];
    if (!rec) return;
    _eul.set(swingX, 0, swingZ, 'XYZ');
    _p1.set(0, -LEG_L1, 0).applyEuler(_eul);
    _v2.copy(_p1).normalize().multiplyScalar(LEG_L2);
    _axis.set(1, 0, 0);
    _bendQ.setFromAxisAngle(_axis, bend);
    _v2.applyQuaternion(_bendQ);
    _p2.copy(_p1).add(_v2);
    rec.limb.updateCurve(_p0, _p1, _p2, false);
    rec.limb.endMount.rotation.set(Math.max(-0.25, Math.min(0.45, swingX * 0.35 + bend * 0.35)), 0, 0);
  }

  setArmPose('l', { swingX: 0.06, swingZ: 0.16, bend: 0.35 });
  setArmPose('r', { swingX: 0.06, swingZ: -0.16, bend: 0.35 });
  setLegPose('l', { swingX: 0, bend: 0.06 });
  setLegPose('r', { swingX: 0, bend: 0.06 });

  let levelBadge = null;
  if (levelText) {
    levelBadge = createLevelBadge(levelText, 0.28);
    levelBadge.position.set(0, 0.54, 0);
    headPivot.add(levelBadge);
  }

  return {
    root,
    pivots: { root, hip, head: headPivot },
    setArmPose,
    setLegPose,
    headMesh,
    faceMesh,
    levelBadge,
  };
}
