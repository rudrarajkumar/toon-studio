import * as THREE from 'three';
import {
  INK_HEX,
  getOutlineMaterial,
  makeHairToonMat,
  makeOutlineGeometry,
  makeToonMat,
  makeWhiteSkinMat,
  createLevelBadge,
} from './toon_materials.js';
import { FACE_CALIBRATION, createFaceController12FPS } from './face_engine_12fps.js';
import {
  createOutfitToonMaterial,
  createTorsoFrontArtShell,
  buildDetailedShoeV2,
  buildWristCuffV2,
} from './outfit_engine_v2.js';

export const EXPRESSION_STATES = ['neutral', 'confident', 'happy', 'cheer', 'joy', 'sad', 'sad_bearded', 'shock', 'panic', 'awkward'];
export const CROWD_HAIR_STYLES = [
  'toi_dome_parted',
  'toi_curly_afro',
  'toi_wavy_fringe',
  'toi_swept_bun',
  'toi_slick_cap',
  'toi_bald',
];

const HEAD_RX = 0.214;
const HEAD_RY = 0.200;
const HEAD_RZ = 0.204;
export const HEAD_YC = 0.202;
export const HEAD_R = HEAD_RY;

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
let _glassesMat = null;

function getGlassesMaterial() {
  if (!_glassesMat) {
    _glassesMat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(INK_HEX),
      side: THREE.FrontSide,
    });
  }
  return _glassesMat;
}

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

const _rawOutlineMatCache = new Map();
function getRawOutlineMaterial(inkHex) {
  if (!_rawOutlineMatCache.has(inkHex)) {
    _rawOutlineMatCache.set(
      inkHex,
      new THREE.MeshBasicMaterial({
        color: new THREE.Color(inkHex),
        side: THREE.BackSide,
        toneMapped: false,
      })
    );
  }
  return _rawOutlineMatCache.get(inkHex);
}

// 1. Uniform, razor-sharp vertex-normal extruded outline (never washed out by tone mapping)
export function createNormalOutlineMesh(sourceGeometry, thickness, inkHex = '#2B164A') {
  const geom = sourceGeometry.clone();
  geom.computeVertexNormals();
  const pos = geom.attributes.position;
  const norm = geom.attributes.normal;
  for (let i = 0; i < pos.count; i++) {
    pos.setXYZ(
      i,
      pos.getX(i) + norm.getX(i) * thickness,
      pos.getY(i) + norm.getY(i) * thickness,
      pos.getZ(i) + norm.getZ(i) * thickness
    );
  }
  pos.needsUpdate = true;
  const mat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(inkHex),
    side: THREE.BackSide,
    toneMapped: false,
  });
  const hull = new THREE.Mesh(geom, mat);
  hull.castShadow = false;
  hull.receiveShadow = false;
  hull.userData.noOutline = true;
  return hull;
}

function makeOutlinedPart(geomKey, geom, mat, outlineThickness = 0.0078, castShadow = true, inkHex = INK_HEX) {
  const mesh = new THREE.Mesh(geom, mat);
  mesh.castShadow = castShadow;
  mesh.receiveShadow = true;
  if (outlineThickness > 0) {
    if (String(inkHex).toUpperCase() === '#2B164A') {
      const hull = createNormalOutlineMesh(geom, outlineThickness, '#2B164A');
      mesh.add(hull);
    } else {
      const outGeom = cachedOutlineGeom(geomKey, geom, outlineThickness);
      const outMesh = new THREE.Mesh(outGeom, getOutlineMaterial(inkHex));
      outMesh.castShadow = false;
      outMesh.receiveShadow = false;
      outMesh.userData.noOutline = true;
      mesh.add(outMesh);
    }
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
      uvs.push(i / segs, t);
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
 * Watertight tapered S-Wave strand (used for Hero's thin temple tendrils).
 * Outward CCW winding verified for right-handed Frenet frames (B x T = +N).
 */
function buildWavyLockGeom(controlPts, baseR, tipR = 0.0035, tubularSegs = 14, radialSegs = 8) {
  const curve = new THREE.CatmullRomCurve3(controlPts.map((p) => new THREE.Vector3(...p)));
  const frames = curve.computeFrenetFrames(tubularSegs, false);
  const positions = [];
  const indices = [];
  const ringVerts = radialSegs + 1;

  for (let k = 0; k <= tubularSegs; k++) {
    const t = k / tubularSegs;
    const pos = curve.getPointAt(t);
    const N = frames.normals[k];
    const B = frames.binormals[k];
    const r = baseR * (1 - t * 0.78) + tipR * (t * 0.78);
    for (let i = 0; i <= radialSegs; i++) {
      const ang = (i / radialSegs) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      const v = pos.clone()
        .addScaledVector(N, r * 1.08 * ca)
        .addScaledVector(B, r * 0.84 * sa);
      positions.push(v.x, v.y, v.z);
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

  const startPos = curve.getPointAt(0).clone().addScaledVector(frames.tangents[0], -baseR * 0.5);
  const endPos = curve.getPointAt(1).clone().addScaledVector(frames.tangents[tubularSegs], tipR * 0.8);
  const startPoleIdx = positions.length / 3;
  positions.push(startPos.x, startPos.y, startPos.z);
  const endPoleIdx = positions.length / 3;
  positions.push(endPos.x, endPos.y, endPos.z);
  const lastRingBase = tubularSegs * ringVerts;

  for (let i = 0; i < radialSegs; i++) {
    indices.push(startPoleIdx, i + 1, i);
    indices.push(endPoleIdx, lastRingBase + i, lastRingBase + i + 1);
  }

  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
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
      uvs.push(s / segs, frac);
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

const HEAD_CENTER = new THREE.Vector3(0, HEAD_YC, 0);

/**
 * Global default wind vector (world-space m/s-equivalent force) used when updateHairPhysics
 * is called without an explicit per-character wind override.
 */
const _globalWind = new THREE.Vector3(0, 0, 0);
export function setGlobalWind(x = 0, y = 0, z = 0) {
  _globalWind.set(x, y, z);
}
export function getGlobalWind() {
  return _globalWind.clone();
}

function projectOutsideHeadEllipsoid(p, pad = 0.010) {
  const rx = HEAD_RX + pad;
  const ry = HEAD_RY + pad;
  const rz = HEAD_RZ + pad;
  const dx = p.x;
  const dy = p.y - HEAD_YC;
  const dz = p.z;
  const k = (dx / rx) ** 2 + (dy / ry) ** 2 + (dz / rz) ** 2;
  if (k < 1.0 && k > 1e-8) {
    const s = 1.0 / Math.sqrt(k);
    p.x = dx * s;
    p.y = HEAD_YC + dy * s;
    p.z = dz * s;
  }
}

function smoothStep(t) {
  const c = Math.max(0, Math.min(1, t));
  return c * c * (3 - 2 * c);
}

/**
 * Eval quadratic or Catmull-Rom point & tangent from dynamic physics nodes.
 */
function sampleSpine(nodes, t, outP, outT) {
  const n = nodes.length;
  if (n === 2) {
    outP.lerpVectors(nodes[0], nodes[1], t);
    outT.subVectors(nodes[1], nodes[0]).normalize();
    return;
  }
  const f = Math.max(0, Math.min(0.999999, t)) * (n - 1);
  const idx = Math.floor(f);
  const u = f - idx;
  const p0 = nodes[Math.max(0, idx - 1)];
  const p1 = nodes[idx];
  const p2 = nodes[Math.min(n - 1, idx + 1)];
  const p3 = nodes[Math.min(n - 1, idx + 2)];
  const u2 = u * u;
  const u3 = u2 * u;

  outP.x = 0.5 * ((2 * p1.x) + (-p0.x + p2.x) * u + (2 * p0.x - 5 * p1.x + 4 * p2.x - p3.x) * u2 + (-p0.x + 3 * p1.x - 3 * p2.x + p3.x) * u3);
  outP.y = 0.5 * ((2 * p1.y) + (-p0.y + p2.y) * u + (2 * p0.y - 5 * p1.y + 4 * p2.y - p3.y) * u2 + (-p0.y + 3 * p1.y - 3 * p2.y + p3.y) * u3);
  outP.z = 0.5 * ((2 * p1.z) + (-p0.z + p2.z) * u + (2 * p0.z - 5 * p1.z + 4 * p2.z - p3.z) * u2 + (-p0.z + 3 * p1.z - 3 * p2.z + p3.z) * u3);

  outT.x = 0.5 * ((-p0.x + p2.x) + 2 * (2 * p0.x - 5 * p1.x + 4 * p2.x - p3.x) * u + 3 * (-p0.x + 3 * p1.x - 3 * p2.x + p3.x) * u2);
  outT.y = 0.5 * ((-p0.y + p2.y) + 2 * (2 * p0.y - 5 * p1.y + 4 * p2.y - p3.y) * u + 3 * (-p0.y + 3 * p1.y - 3 * p2.y + p3.y) * u2);
  outT.z = 0.5 * ((-p0.z + p2.z) + 2 * (2 * p0.z - 5 * p1.z + 4 * p2.z - p3.z) * u + 3 * (-p0.z + 3 * p1.z - 3 * p2.z + p3.z) * u2);
  if (outT.lengthSq() < 1e-8) outT.subVectors(p2, p1);
  outT.normalize();
}

/**
 * Dynamic Fluted Sculpted Hair Lock (ribbon-ridge cross-section matching ZBrush/Blender clay hair):
 * - Outward scalp-oriented frame prevents ribbon twisting on S-curves so carved flutes ALWAYS face light
 * - Root-pinned Verlet spine drives real inertia lag, rotational whip, gravity, & directional wind
 */
function createDynamicSculptedLock(spec, hairMat) {
  const {
    controlPts,
    wRoot = 0.028,
    wMid = 0.044,
    wTip = 0.004,
    tRoot = 0.012,
    tMid = 0.022,
    tTip = 0.003,
    flutes = 3,
    rings = 14,
    radialSegs = 12,
    stiffness = 0.28,
    mobility = 0.72,
    phase = 0,
    collidePad = 0.010,
  } = spec;

  const restNodes = controlPts.map((p) => (p.isVector3 ? p.clone() : new THREE.Vector3(...p)));
  const nodes = restNodes.map((p) => p.clone());
  const prevNodes = restNodes.map((p) => p.clone());
  const segLens = [];
  for (let i = 0; i < restNodes.length - 1; i++) {
    segLens.push(Math.max(1e-4, restNodes[i].distanceTo(restNodes[i + 1])));
  }

  const ringVerts = radialSegs + 1;
  const totalVerts = (rings + 1) * ringVerts + 2;
  const posArr = new Float32Array(totalVerts * 3);
  const uvArr = new Float32Array(totalVerts * 2);
  const indices = [];

  for (let k = 0; k < rings; k++) {
    for (let i = 0; i < radialSegs; i++) {
      const a = k * ringVerts + i;
      const b = a + 1;
      const c = a + ringVerts;
      const d = c + 1;
      // Verified outward CCW winding for right-handed (B, N, T) frame
      indices.push(a, c, b, b, c, d);
    }
  }
  const startPoleIdx = (rings + 1) * ringVerts;
  const endPoleIdx = startPoleIdx + 1;
  const lastBase = rings * ringVerts;
  for (let i = 0; i < radialSegs; i++) {
    indices.push(startPoleIdx, i, i + 1);
    indices.push(endPoleIdx, lastBase + i + 1, lastBase + i);
  }

  // Precompute UVs once (u across sculpted ribbon width, v root -> tip)
  for (let k = 0; k <= rings; k++) {
    const v = k / rings;
    for (let i = 0; i <= radialSegs; i++) {
      const ang = (i / radialSegs) * Math.PI * 2;
      const u = 0.5 - 0.5 * Math.cos(ang);
      const vi = (k * ringVerts + i) * 2;
      uvArr[vi] = u;
      uvArr[vi + 1] = v;
    }
  }
  uvArr[startPoleIdx * 2] = 0.5;
  uvArr[startPoleIdx * 2 + 1] = 0.0;
  uvArr[endPoleIdx * 2] = 0.5;
  uvArr[endPoleIdx * 2 + 1] = 1.0;

  // Precompute cross-section normalized profile (plump smooth sculpted clay ribbon with gentle beveled valleys)
  const profX = new Float32Array(ringVerts);
  const profY = new Float32Array(ringVerts);
  for (let i = 0; i <= radialSegs; i++) {
    const ang = (i / radialSegs) * Math.PI * 2;
    const ca = Math.cos(ang);
    const sa = Math.sin(ang);
    if (sa >= 0) {
      const uTop = 0.5 - 0.5 * ca;
      const arch = Math.pow(Math.max(0, Math.sin(uTop * Math.PI)), 0.50);
      const fluteWave = flutes > 1
        ? 0.90 + 0.10 * Math.pow(Math.abs(Math.sin(uTop * flutes * Math.PI)), 0.65)
        : 1.0;
      profX[i] = ca;
      profY[i] = arch * fluteWave;
    } else {
      profX[i] = ca * 0.96;
      profY[i] = sa * 0.24;
    }
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.BufferAttribute(posArr, 3));
  geom.setAttribute('uv', new THREE.BufferAttribute(uvArr, 2));
  geom.setIndex(indices);

  const mesh = new THREE.Mesh(geom, hairMat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;

  const _cP = new THREE.Vector3();
  const _cT = new THREE.Vector3();
  const _cR = new THREE.Vector3();
  const _cN = new THREE.Vector3();
  const _cB = new THREE.Vector3();
  const _prevN = new THREE.Vector3();
  const _tmp = new THREE.Vector3();

  function rebuildVertices() {
    for (let k = 0; k <= rings; k++) {
      const t = k / rings;
      sampleSpine(nodes, t, _cP, _cT);

      // Outward scalp-normal frame prevents flipping/twisting on curved locks
      _cR.subVectors(_cP, HEAD_CENTER);
      if (_cR.lengthSq() < 1e-6) _cR.set(0, 1, 0);
      else _cR.normalize();

      _cN.copy(_cR).addScaledVector(_cT, -_cR.dot(_cT));
      if (_cN.lengthSq() < 1e-4) {
        if (k > 0) _cN.copy(_prevN).addScaledVector(_cT, -_prevN.dot(_cT));
        else _cN.set(0, 1, 0).addScaledVector(_cT, -_cT.y);
      }
      if (_cN.lengthSq() < 1e-6) _cN.set(Math.abs(_cT.x) < 0.8 ? 1 : 0, 0, Math.abs(_cT.x) < 0.8 ? 0 : 1);
      _cN.normalize();
      _prevN.copy(_cN);

      // Right-handed side axis: T x N = +B (verifies outward CCW winding!)
      _cB.crossVectors(_cT, _cN).normalize();

      let halfW, thick;
      if (t < 0.24) {
        const s = smoothStep(t / 0.24);
        halfW = (wRoot + (wMid - wRoot) * s) * 0.5;
        thick = tRoot + (tMid - tRoot) * s;
      } else {
        const s = Math.pow((t - 0.24) / 0.76, 1.32);
        halfW = (wMid + (wTip - wMid) * s) * 0.5;
        thick = tMid + (tTip - tMid) * s;
      }

      // Sink root edge slightly downward into base cap so zero floating root step
      const base = k * ringVerts;
      for (let i = 0; i <= radialSegs; i++) {
        const lx = profX[i] * halfW;
        const ly = profY[i] * thick;
        const vi = (base + i) * 3;
        posArr[vi] = _cP.x + _cB.x * lx + _cN.x * ly;
        posArr[vi + 1] = _cP.y + _cB.y * lx + _cN.y * ly;
        posArr[vi + 2] = _cP.z + _cB.z * lx + _cN.z * ly;
      }

      if (k === 0) {
        posArr[startPoleIdx * 3] = _cP.x - _cT.x * (tRoot * 0.6);
        posArr[startPoleIdx * 3 + 1] = _cP.y - _cT.y * (tRoot * 0.6);
        posArr[startPoleIdx * 3 + 2] = _cP.z - _cT.z * (tRoot * 0.6);
      } else if (k === rings) {
        posArr[endPoleIdx * 3] = _cP.x + _cT.x * (tTip * 1.4 + 0.004);
        posArr[endPoleIdx * 3 + 1] = _cP.y + _cT.y * (tTip * 1.4 + 0.004);
        posArr[endPoleIdx * 3 + 2] = _cP.z + _cT.z * (tTip * 1.4 + 0.004);
      }
    }
    geom.attributes.position.needsUpdate = true;
    geom.computeVertexNormals();
  }

  rebuildVertices();

  function reset() {
    for (let i = 0; i < nodes.length; i++) {
      nodes[i].copy(restNodes[i]);
      prevNodes[i].copy(restNodes[i]);
    }
    rebuildVertices();
  }

  function stepPhysics(dt, windLocal, accelLocal, omegaLocal, timeSec, gravLocal) {
    if (mobility <= 0.001) return false;
    const dtClamped = Math.min(0.05, Math.max(0.001, dt));
    const dt2 = dtClamped * dtClamped;
    const damping = 0.84;
    const windSpeed = windLocal.length();
    const gust = 1.0 + 0.30 * Math.sin(timeSec * 5.2 + phase) + 0.16 * Math.sin(timeSec * 11.4 + phase * 1.9);
    const flutterAmp = Math.min(1.0, windSpeed * 0.10) * 1.8;

    let maxDisp = 0;
    for (let i = 1; i < nodes.length; i++) {
      const wFrac = i / (nodes.length - 1);
      const w = mobility * Math.pow(wFrac, 1.55);

      const vx = (nodes[i].x - prevNodes[i].x) * damping;
      const vy = (nodes[i].y - prevNodes[i].y) * damping;
      const vz = (nodes[i].z - prevNodes[i].z) * damping;
      prevNodes[i].copy(nodes[i]);

      // Rest shape spring (stronger near root, flexible at feather tips)
      const kSpring = stiffness * (1.0 - 0.55 * wFrac) * 95.0;
      let fx = (restNodes[i].x - nodes[i].x) * kSpring;
      let fy = (restNodes[i].y - nodes[i].y) * kSpring;
      let fz = (restNodes[i].z - nodes[i].z) * kSpring;

      // Gravity pulling tips softly downward in head-local space
      fx += gravLocal.x * w * 0.9;
      fy += gravLocal.y * w * 0.9;
      fz += gravLocal.z * w * 0.9;

      // Linear motion inertia & aero drag opposite head movement
      fx -= accelLocal.x * w * 0.42;
      fy -= accelLocal.y * w * 0.42;
      fz -= accelLocal.z * w * 0.42;

      // Rotational whip when character turns head
      _tmp.subVectors(nodes[i], HEAD_CENTER);
      fx -= (omegaLocal.y * _tmp.z - omegaLocal.z * _tmp.y) * w * 0.85;
      fy -= (omegaLocal.z * _tmp.x - omegaLocal.x * _tmp.z) * w * 0.85;
      fz -= (omegaLocal.x * _tmp.y - omegaLocal.y * _tmp.x) * w * 0.85;

      // Directional wind force + organic flutter perpendicular to wind
      if (windSpeed > 0.01) {
        fx += windLocal.x * gust * w * 1.45;
        fy += windLocal.y * gust * w * 1.45;
        fz += windLocal.z * gust * w * 1.45;
        const fl = Math.sin(timeSec * 14.0 + phase + i * 1.3) * flutterAmp * w;
        fy += fl * 0.45;
        fz += fl * (Math.abs(windLocal.x) > Math.abs(windLocal.z) ? 0.55 : 0.15);
        fx += fl * (Math.abs(windLocal.z) >= Math.abs(windLocal.x) ? 0.55 : 0.15);
      }

      nodes[i].x += vx + fx * dt2;
      nodes[i].y += vy + fy * dt2;
      nodes[i].z += vz + fz * dt2;
    }

    // Distance constraints + head ellipsoid collision (2 relaxation iterations)
    for (let it = 0; it < 2; it++) {
      nodes[0].copy(restNodes[0]);
      for (let i = 0; i < nodes.length - 1; i++) {
        _tmp.subVectors(nodes[i + 1], nodes[i]);
        const dist = _tmp.length();
        if (dist > 1e-6) {
          const diff = (dist - segLens[i]) / dist;
          if (i === 0) {
            nodes[i + 1].addScaledVector(_tmp, -diff);
          } else {
            nodes[i].addScaledVector(_tmp, diff * 0.25);
            nodes[i + 1].addScaledVector(_tmp, -diff * 0.75);
          }
        }
      }
      for (let i = 1; i < nodes.length; i++) {
        projectOutsideHeadEllipsoid(nodes[i], collidePad);
      }
    }

    for (let i = 1; i < nodes.length; i++) {
      const d = nodes[i].distanceTo(restNodes[i]);
      if (d > maxDisp) maxDisp = d;
    }
    rebuildVertices();
    return maxDisp > 0.0002;
  }

  function getTipOffset() {
    const last = nodes.length - 1;
    return [
      Number((nodes[last].x - restNodes[last].x).toFixed(4)),
      Number((nodes[last].y - restNodes[last].y).toFixed(4)),
      Number((nodes[last].z - restNodes[last].z).toFixed(4)),
    ];
  }

  return { mesh, reset, stepPhysics, getTipOffset };
}

/**
 * Helper to create a hair-local sculpted lock physics controller attached to headPivot.
 */
function createHairPhysicsController(headPivot, locks) {
  const prevHeadPos = new THREE.Vector3();
  const prevHeadVel = new THREE.Vector3();
  const prevHeadQuat = new THREE.Quaternion();
  const curPos = new THREE.Vector3();
  const curVel = new THREE.Vector3();
  const accelWorld = new THREE.Vector3();
  const accelLocal = new THREE.Vector3();
  const windLocal = new THREE.Vector3();
  const gravLocal = new THREE.Vector3();
  const curQuat = new THREE.Quaternion();
  const invQuat = new THREE.Quaternion();
  const deltaQuat = new THREE.Quaternion();
  const omegaWorld = new THREE.Vector3();
  const omegaLocal = new THREE.Vector3();
  const _down = new THREE.Vector3(0, -1.6, 0);
  let initialized = false;
  let simTime = 0;

  function reset() {
    initialized = false;
    simTime = 0;
    prevHeadVel.set(0, 0, 0);
    for (const l of locks) l.reset();
  }

  function update(dt = 1 / 30, windVec = null) {
    const dtSafe = Math.min(0.05, Math.max(0.001, dt));
    simTime += dtSafe;
    headPivot.updateWorldMatrix(true, false);
    headPivot.getWorldPosition(curPos);
    headPivot.getWorldQuaternion(curQuat);
    invQuat.copy(curQuat).invert();

    if (!initialized) {
      prevHeadPos.copy(curPos);
      prevHeadQuat.copy(curQuat);
      prevHeadVel.set(0, 0, 0);
      initialized = true;
    }

    // Linear head velocity & inertia acceleration (+ aerodynamic drag opposite velocity)
    curVel.subVectors(curPos, prevHeadPos).divideScalar(dtSafe);
    accelWorld.subVectors(curVel, prevHeadVel).divideScalar(dtSafe);
    // Clamp spikes on teleport/shot cuts
    if (curVel.lengthSq() > 400) { curVel.set(0, 0, 0); accelWorld.set(0, 0, 0); }
    accelWorld.clampLength(0, 38);
    // Blend linear velocity drag so constant-speed running continuously streams hair backward!
    accelLocal.copy(accelWorld).addScaledVector(curVel, 3.2).applyQuaternion(invQuat);

    // Angular velocity from head quaternion delta
    deltaQuat.copy(curQuat).multiply(prevHeadQuat.clone().invert());
    if (deltaQuat.w < 0) deltaQuat.set(-deltaQuat.x, -deltaQuat.y, -deltaQuat.z, -deltaQuat.w);
    const angle = 2 * Math.acos(Math.min(1, deltaQuat.w));
    const sinHalf = Math.sqrt(Math.max(0, 1 - deltaQuat.w * deltaQuat.w));
    if (sinHalf > 1e-4) {
      omegaWorld.set(deltaQuat.x / sinHalf, deltaQuat.y / sinHalf, deltaQuat.z / sinHalf).multiplyScalar(angle / dtSafe);
      omegaWorld.clampLength(0, 18);
    } else {
      omegaWorld.set(0, 0, 0);
    }
    omegaLocal.copy(omegaWorld).applyQuaternion(invQuat);

    const wVec = windVec || _globalWind;
    windLocal.copy(wVec).applyQuaternion(invQuat);
    gravLocal.copy(_down).applyQuaternion(invQuat);

    for (const l of locks) {
      l.stepPhysics(dtSafe, windLocal, accelLocal, omegaLocal, simTime, gravLocal);
    }

    prevHeadPos.copy(curPos);
    prevHeadVel.copy(curVel);
    prevHeadQuat.copy(curQuat);
  }

  function getState() {
    const offsets = locks.map((l) => l.getTipOffset());
    let avgX = 0, avgY = 0, avgZ = 0, maxMag = 0;
    for (const [x, y, z] of offsets) {
      avgX += x; avgY += y; avgZ += z;
      const m = Math.hypot(x, y, z);
      if (m > maxMag) maxMag = m;
    }
    const cnt = Math.max(1, offsets.length);
    return {
      lockCount: locks.length,
      avgTipOffset: [Number((avgX / cnt).toFixed(4)), Number((avgY / cnt).toFixed(4)), Number((avgZ / cnt).toFixed(4))],
      maxTipDisp: Number(maxMag.toFixed(4)),
    };
  }

  return { update, reset, getState };
}

function buildLockFromSpherical(spec) {
  const pts = spec.angles.map(([thDeg, phiDeg, lift]) =>
    headPoint(THREE.MathUtils.degToRad(thDeg), THREE.MathUtils.degToRad(phiDeg), lift)
  );
  if (spec.extraOffset) {
    pts.forEach((p, idx) => {
      const o = spec.extraOffset[idx];
      if (o) { p.x += o[0]; p.y += o[1]; p.z += o[2]; }
    });
  }
  return { ...spec, controlPts: pts };
}

/**
 * Projects a direction (dx, dy, dz) cleanly onto the head ellipsoid at radial offset `lift`
 * — eliminates spherical pole pinching so locks flow seamlessly over the top crown!
 */
function ellipsoidAtDir(dx, dy, dz, lift = 0.012) {
  const len = Math.hypot(dx, dy, dz) || 1.0;
  const nx = dx / len;
  const ny = dy / len;
  const nz = dz / len;
  const phi = Math.acos(Math.max(-1, Math.min(1, ny)));
  const th = Math.atan2(nx, nz);
  return headPoint(th, phi, lift);
}

/**
 * Generates smooth pole-free swept-back lock points across an ellipsoid latitude arc from `alpha0` (front) to `alpha1` (back).
 * `xRatio` in [-0.95..+0.95] selects parallel ribbon lanes cleanly across the head width.
 */
function buildSweptCrownArc({ xRatio, alpha0Deg, alpha1Deg, swayFn, liftFn, numPts = 6 }) {
  const pts = [];
  const a0 = THREE.MathUtils.degToRad(alpha0Deg);
  const a1 = THREE.MathUtils.degToRad(alpha1Deg);
  for (let i = 0; i < numPts; i++) {
    const t = i / (numPts - 1);
    const alpha = a0 + (a1 - a0) * t; // 0 = front equator (+Z), PI/2 = top (+Y), PI = back equator (-Z)
    const sway = swayFn ? swayFn(t) : 0;
    const xBase = Math.max(-0.96, Math.min(0.96, xRatio + sway));
    const rYZ = Math.sqrt(Math.max(0.02, 1.0 - xBase * xBase));
    const ny = Math.sin(alpha) * rYZ;
    const nz = Math.cos(alpha) * rYZ;
    const lift = liftFn ? liftFn(t) : 0.014;
    pts.push(ellipsoidAtDir(xBase, ny, nz, lift));
  }
  return pts;
}

/**
 * Hero Slick-Back Wavy Sculpted Hair (Iteration 3 — Pole-free seamless ZBrush Row 2 #4 + wispy side sweep):
 * - ZERO pole pinch or bald back crown! Every lock follows exact Cartesian ellipsoid arcs front -> crown -> nape!
 * - Clean single-layer forehead hairline sloping gracefully around temples with ZERO criss-cross Z-fighting
 * - Smooth plump sculpted clay ribbons (flutes=1 on geo + crisp silky normalMap grooves!)
 * - Side sweeps curve organically DOWN behind ears right into tapered nape feather tips
 * - Full root-pinned Verlet physics (inertia lag, head-turn whip, directional wind + gusts)
 */
function buildSlickBackTendrilHair(hairMat, outlineT, inkHex = INK_HEX) {
  const group = new THREE.Group();
  const locks = [];

  // 1. Snug sculpted inner base cap (subtle hairline, fuller nape so zero pale skin peeks between tips)
  const baseCapGeom = cachedGeom('hero_base_cap_v7', () =>
    buildFittedScalpGeom((th) => {
      const front = Math.max(0, Math.cos(th));
      const back = Math.max(0, -Math.cos(th));
      const hairline = 70 - 18 * (front ** 1.15) + 62 * (back ** 1.25);
      return THREE.MathUtils.degToRad(hairline);
    }, 0.008, 48, 12)
  );
  group.add(makeOutlinedPart('hero_base_cap_v7', baseCapGeom, hairMat, outlineT * 0.22, true, inkHex));

  const addLockPts = (controlPts, opts) => {
    const built = createDynamicSculptedLock({ controlPts, ...opts }, hairMat);
    group.add(built.mesh);
    locks.push(built);
  };

  // 2. Seamless Full-Crown Swept-Back Ribbons (13 parallel pole-free arcs with organic width/wave variation!)
  const crownLanes = [-0.84, -0.70, -0.56, -0.42, -0.28, -0.14, 0.0, 0.14, 0.28, 0.42, 0.56, 0.70, 0.84];
  crownLanes.forEach((xr, i) => {
    const u = Math.abs(xr);
    const dome = Math.max(0, 1.0 - u * u);
    const frontAlpha = 41 - u * 16;   // higher arched center forehead -> wraps cleanly down to temples
    const backAlpha = 202 + dome * 14 + (i % 3 === 0 ? 5 : -3);
    // Natural hand-sculpted asymmetric S-wave flow (eliminates mechanical ruler lines on back view!)
    const swayDir = -0.095 * dome + (i % 2 === 0 ? 0.032 : -0.022);
    const wVar = ((i * 37) % 5 - 2) * 0.004;
    const pts = buildSweptCrownArc({
      xRatio: xr,
      alpha0Deg: frontAlpha,
      alpha1Deg: backAlpha,
      numPts: 7,
      swayFn: (t) => Math.sin(t * Math.PI * 1.25 + (i % 2) * 0.35) * swayDir,
      liftFn: (t) => {
        const rootRamp = smoothStep(t / 0.12);
        const pomp = Math.exp(-(((t - 0.18) / 0.22) ** 2)) * (0.015 + 0.017 * dome);
        const base = 0.010 + 0.009 * dome * Math.sin(t * Math.PI) + (i % 2 === 0 ? 0.0025 : 0);
        return (0.003 + (base + pomp) * rootRamp);
      },
    });
    const last = pts[pts.length - 1];
    last.y -= 0.014 + dome * 0.012;
    last.z -= 0.006;

    addLockPts(pts, {
      wRoot: 0.050 + dome * 0.010 + wVar,
      wMid: 0.070 + dome * 0.012 + wVar,
      wTip: 0.011 + (1 - dome) * 0.004,
      tRoot: 0.012,
      tMid: 0.020 + dome * 0.007,
      tTip: 0.004,
      flutes: 1,
      rings: 20,
      radialSegs: 12,
      stiffness: 0.50,
      mobility: 0.52 + (1 - u) * 0.16,
      phase: i * 0.42,
      collidePad: 0.009,
    });
  });

  // 3. Sleek Side-Temple Layered Wave Ribbons (Left & Right — 4 curving locks blending smoothly into nape!)
  for (const sign of [-1, 1]) {
    for (let row = 0; row < 4; row++) {
      const f = row / 3;
      const pts = [
        headPoint(THREE.MathUtils.degToRad(sign * (52 + f * 18)), THREE.MathUtils.degToRad(54 + f * 28), 0.004),
        headPoint(THREE.MathUtils.degToRad(sign * (78 + f * 10)), THREE.MathUtils.degToRad(59 + f * 30), 0.013),
        headPoint(THREE.MathUtils.degToRad(sign * 108), THREE.MathUtils.degToRad(72 + f * 27), 0.014),
        headPoint(THREE.MathUtils.degToRad(sign * 138), THREE.MathUtils.degToRad(94 + f * 22), 0.012),
        headPoint(THREE.MathUtils.degToRad(sign * (162 - f * 8)), THREE.MathUtils.degToRad(118 + f * 13), 0.009),
      ];
      pts[4].y -= 0.012 + f * 0.006;
      addLockPts(pts, {
        wRoot: 0.046,
        wMid: 0.058,
        wTip: 0.009,
        tRoot: 0.008,
        tMid: 0.014,
        tTip: 0.004,
        flutes: 1,
        rings: 14,
        radialSegs: 12,
        stiffness: 0.54,
        mobility: 0.48 + f * 0.14,
        phase: (sign > 0 ? 0.4 : 1.8) + row * 0.55,
        collidePad: 0.008,
      });
    }
  }

  // 4. Lower Back Tapered Nape Feather Tips (9 lush overlapping wisps filling neckline 100%)
  [-52, -39, -26, -13, 0, 13, 26, 39, 52].forEach((offset, i) => {
    const thBase = 180 + offset;
    const centerBias = 1.0 - Math.abs(offset) / 60;
    const pts = [
      headPoint(THREE.MathUtils.degToRad(thBase), THREE.MathUtils.degToRad(84), 0.009),
      headPoint(THREE.MathUtils.degToRad(thBase + (i % 2 === 0 ? 3 : -3)), THREE.MathUtils.degToRad(108), 0.014),
      headPoint(THREE.MathUtils.degToRad(thBase - offset * 0.14), THREE.MathUtils.degToRad(128 + centerBias * 7), 0.011),
    ];
    pts[2].y -= 0.015 + centerBias * 0.009;
    pts[2].z -= 0.004;
    addLockPts(pts, {
      wRoot: 0.074,
      wMid: 0.080,
      wTip: 0.018,
      tRoot: 0.010,
      tMid: 0.016,
      tTip: 0.005,
      flutes: 1,
      rings: 10,
      radialSegs: 10,
      stiffness: 0.42,
      mobility: 0.72,
      phase: 2.9 + i * 0.36,
      collidePad: 0.008,
    });
  });

  // 5. Soft Swept Temple Tendrils (cohesive curve hugging temples — zero horizontal needle poking in wind!)
  for (const sign of [-1, 1]) {
    const pts = [
      headPoint(THREE.MathUtils.degToRad(sign * 46), THREE.MathUtils.degToRad(50), 0.008),
      headPoint(THREE.MathUtils.degToRad(sign * 56), THREE.MathUtils.degToRad(62), 0.013),
      headPoint(THREE.MathUtils.degToRad(sign * 66), THREE.MathUtils.degToRad(77), 0.012),
      headPoint(THREE.MathUtils.degToRad(sign * 76), THREE.MathUtils.degToRad(92), 0.009),
    ];
    addLockPts(pts, {
      wRoot: 0.032,
      wMid: 0.036,
      wTip: 0.006,
      tRoot: 0.007,
      tMid: 0.011,
      tTip: 0.003,
      flutes: 1,
      rings: 12,
      radialSegs: 10,
      stiffness: 0.62,
      mobility: 0.46,
      phase: sign > 0 ? 0.6 : 2.2,
      collidePad: 0.009,
    });
  }

  group.userData.hairLocks = locks;
  return group;
}

function buildFullBeardGroup(hairMat, outlineT, inkHex = INK_HEX) {
  const group = new THREE.Group();

  const beardGeom = cachedGeom('luckbloxx_full_beard_v4', () => {
    const nu = 28;
    const nv = 10;
    const positions = [];
    const indices = [];
    for (let iv = 0; iv <= nv; iv++) {
      const v = iv / nv;
      for (let iu = 0; iu <= nu; iu++) {
        const u = iu / nu;
        const theta = (u - 0.5) * Math.PI * 1.44;
        const absTh = Math.abs(theta);
        const frontMask = Math.exp(-((absTh / 0.84) ** 2.6));
        const phiTop = THREE.MathUtils.degToRad(84 + 58 * frontMask); // 142 deg lower margin clears sad_bearded mouth cleanly
        const phiBot = THREE.MathUtils.degToRad(166);
        const phi = phiTop + (phiBot - phiTop) * v;
        const topTaper = iv === 0 ? 0.0 : Math.min(1.0, v * 3.0);
        const sideTaper = (iu === 0 || iu === nu || iv === nv) ? 0.25 : 1.0;
        const thick = (0.017 + 0.006 * Math.sin(v * Math.PI)) * topTaper * sideTaper;
        const p = headPoint(theta, phi, thick);
        positions.push(p.x, p.y, p.z);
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
    g.setIndex(indices);
    g.computeVertexNormals();
    return g;
  });
  group.add(makeOutlinedPart('luckbloxx_full_beard_v4', beardGeom, hairMat, outlineT * 0.70, true, inkHex));

  const stacheG = cachedGeom('luckbloxx_stache_v3', () => {
    const pts = [
      headPoint(THREE.MathUtils.degToRad(-23), THREE.MathUtils.degToRad(113), 0.010),
      headPoint(THREE.MathUtils.degToRad(-11), THREE.MathUtils.degToRad(116), 0.011),
      headPoint(THREE.MathUtils.degToRad(0), THREE.MathUtils.degToRad(115), 0.012),
      headPoint(THREE.MathUtils.degToRad(11), THREE.MathUtils.degToRad(116), 0.011),
      headPoint(THREE.MathUtils.degToRad(23), THREE.MathUtils.degToRad(113), 0.010),
    ];
    return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 18, 0.0115, 8, false);
  });
  group.add(makeOutlinedPart('luckbloxx_stache_v3', stacheG, hairMat, outlineT * 0.38, false, inkHex));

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

function addBaseCap(group, key, hairlineFn, hairMat, outlineT, inkHex) {
  const capGeom = cachedGeom(key, () => buildFittedScalpGeom(hairlineFn, 0.008, 40, 10));
  group.add(makeOutlinedPart(key, capGeom, hairMat, outlineT * 0.22, true, inkHex));
}

function addBackShingles(addLockPts, count, phiTop, phiBot, dropY, lift, opts = {}) {
  for (let i = 0; i < count; i++) {
    const f = count === 1 ? 0 : (i / (count - 1)) * 2 - 1; // -1..+1
    const thBase = 180 + f * (opts.spreadDeg || 68);
    const centerBias = 1.0 - Math.abs(f);
    const pts = [
      headPoint(THREE.MathUtils.degToRad(thBase), THREE.MathUtils.degToRad(phiTop), 0.006),
      headPoint(THREE.MathUtils.degToRad(thBase + (i % 2 === 0 ? 3 : -3)), THREE.MathUtils.degToRad((phiTop + phiBot) * 0.5), lift + 0.004 * centerBias),
      headPoint(THREE.MathUtils.degToRad(thBase - f * 4), THREE.MathUtils.degToRad(phiBot + centerBias * 5), lift * 0.85),
    ];
    if (dropY) {
      pts[2].y -= dropY + centerBias * (opts.dropExtra || 0.008);
      pts[2].z -= opts.flareBack || 0.004;
    }
    addLockPts(pts, {
      wRoot: opts.wRoot || 0.068,
      wMid: opts.wMid || 0.076,
      wTip: opts.wTip || 0.010,
      tRoot: opts.tRoot || 0.010,
      tMid: opts.tMid || 0.017,
      tTip: opts.tTip || 0.004,
      flutes: 1,
      rings: 10,
      radialSegs: 10,
      stiffness: opts.stiffness ?? 0.42,
      mobility: opts.mobility ?? 0.72,
      phase: 2.0 + i * 0.45,
      collidePad: 0.008,
    });
  }
}

/**
 * Hero Hair — TOI-style mostly bald white head with a compact dark-charcoal (#1D1E26)
 * crown patch dipping into a sharp V-peak at the front forehead + 4 bold spiky crest ridges.
 */
function buildHeroCrownTuftHair(hairMat, outlineT, inkHex = INK_HEX) {
  const group = new THREE.Group();

  // 1. Compact crown patch: phi ~34° on sides/back (leaving sides, temples, and full back bald!),
  // dipping smoothly to a sharp triangular V-peak (~52°) centered at front forehead (th = 0).
  const patchGeom = cachedGeom('hero_crown_patch_v1', () =>
    buildFittedScalpGeom((th) => {
      const a = Math.abs(Math.atan2(Math.sin(th), Math.cos(th))); // 0..PI
      const vPeak = Math.max(0, 1.0 - a / THREE.MathUtils.degToRad(34));
      const deg = 34 + (vPeak ** 1.15) * 18;
      return THREE.MathUtils.degToRad(deg);
    }, 0.014, 48, 12)
  );
  group.add(makeOutlinedPart('hero_crown_patch_v1', patchGeom, hairMat, outlineT * 0.72, true, inkHex));

  // 2. 4 bold spiky crest ridges perched directly on top of crown patch sweeping upward & backward (y > 0.18)
  const spikeSpecs = [
    { key: 'hero_tuft_s0', r: 0.044, h: 0.135, pos: [0.000, HEAD_YC + 0.192, 0.056], rot: [-0.42, 0.00, 0.00], sx: 0.72, sz: 1.08 },
    { key: 'hero_tuft_s1', r: 0.048, h: 0.155, pos: [-0.030, HEAD_YC + 0.205, 0.008], rot: [-0.62, 0.06, 0.22], sx: 0.70, sz: 1.12 },
    { key: 'hero_tuft_s2', r: 0.046, h: 0.145, pos: [0.034, HEAD_YC + 0.200, 0.002], rot: [-0.66, -0.06, -0.24], sx: 0.70, sz: 1.10 },
    { key: 'hero_tuft_s3', r: 0.038, h: 0.118, pos: [0.004, HEAD_YC + 0.188, -0.052], rot: [-0.95, 0.00, 0.04], sx: 0.72, sz: 1.05 },
  ];
  for (const sp of spikeSpecs) {
    const geom = cachedGeom(sp.key, () => {
      const g = new THREE.ConeGeometry(sp.r, sp.h, 12, 1);
      g.scale(sp.sx, 1.0, sp.sz);
      g.translate(0, sp.h * 0.34, 0);
      return g;
    });
    const m = makeOutlinedPart(sp.key, geom, hairMat, outlineT * 0.72, true, inkHex);
    m.position.set(sp.pos[0], sp.pos[1], sp.pos[2]);
    m.rotation.set(sp.rot[0], sp.rot[1], sp.rot[2]);
    group.add(m);
  }

  group.userData.hairLocks = [];
  return group;
}

// 2. Dedicated white-hair cel material (white lit top-left + cool silver-grey lower-right shadow so hair separates cleanly from the head)
export function makeWhiteHairMat() {
  const mat = new THREE.MeshToonMaterial({ color: new THREE.Color('#FFFFFF') });
  mat.onBeforeCompile = (shader) => {
    const marker = '#include <opaque_fragment>';
    if (!shader.fragmentShader.includes(marker)) {
      throw new Error('makeWhiteHairMat: missing #include <opaque_fragment>');
    }
    shader.fragmentShader = shader.fragmentShader.replace(
      marker,
      `${marker}
      vec3 hairKeyDir = normalize(vec3(-0.55, 0.70, 0.46));
      float hairNdotL = dot(normalize(normal), hairKeyDir);
      float hairLit = smoothstep(0.06, 0.14, hairNdotL);
      vec3 hairShadowCol = vec3(0.46, 0.48, 0.58);
      vec3 hairLitCol = vec3(0.96, 0.99, 1.08);
      gl_FragColor.rgb = mix(hairShadowCol, hairLitCol, hairLit);
      `
    );
  };
  mat.customProgramCacheKey = () => 'toi_white_cowlick_hair_v2';
  return mat;
}

// 3. Smooth, plump, rounded comma-petal tuft geometry (NOT sharp needle spikes!)
function createPlumpCowlickTuftGeometry(length, maxRad, bendX, bendZ, segsLen = 18, segsRad = 16) {
  const positions = [];
  const indices = [];
  const ref = new THREE.Vector3(0, 0, 1);

  for (let i = 0; i <= segsLen; i++) {
    const u = i / segsLen;
    // Cubic ease sweep so tuft curves smoothly sideways like a soft paintbrush stroke
    const curve = u * u * (1.25 - 0.25 * u);
    const cx = bendX * curve;
    const cy = length * Math.pow(u, 0.92);
    const cz = bendZ * curve;

    const uNext = Math.min(1, u + 0.01);
    const cNext = uNext * uNext * (1.25 - 0.25 * uNext);
    const T = new THREE.Vector3(
      bendX * (cNext - curve),
      length * (Math.pow(uNext, 0.92) - Math.pow(u, 0.92)),
      bendZ * (cNext - curve)
    ).normalize();
    const N = new THREE.Vector3().crossVectors(ref, T).normalize();
    const B = new THREE.Vector3().crossVectors(T, N).normalize();

    // Plump belly in lower-mid section, soft rounded tip (zero razor-spike pinch)
    let profile;
    if (u <= 0.0) {
      profile = 0.02;
    } else if (u >= 1.0) {
      profile = 0.02;
    } else {
      const tipCap = u > 0.85 ? Math.cos(((u - 0.85) / 0.15) * (Math.PI * 0.5)) : 1.0;
      const baseCap = u < 0.10 ? Math.sin((u / 0.10) * (Math.PI * 0.5)) : 1.0;
      profile = (0.48 + 0.62 * Math.sin(u * Math.PI)) * (1.06 - 0.34 * u) * tipCap * baseCap;
    }
    const rx = Math.max(0.002, maxRad * profile);
    const rz = rx * 0.72;

    for (let j = 0; j <= segsRad; j++) {
      const a = (j / segsRad) * Math.PI * 2;
      const ca = Math.cos(a) * rx;
      const sa = Math.sin(a) * rz;
      positions.push(
        cx + N.x * ca + B.x * sa,
        cy + N.y * ca + B.y * sa,
        cz + N.z * ca + B.z * sa
      );
    }
  }

  const stride = segsRad + 1;
  for (let i = 0; i < segsLen; i++) {
    for (let j = 0; j < segsRad; j++) {
      const i0 = i * stride + j;
      const i1 = i0 + 1;
      const i2 = i0 + stride;
      const i3 = i2 + 1;
      indices.push(i0, i1, i2, i1, i3, i2);
    }
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geom.setIndex(indices);
  geom.computeVertexNormals();
  return geom;
}

// 4. Exact 3-tuft rightward-sweeping cowlick + crisp base-separation contour
export function buildHeroWhiteCowlickHair(headR, inkHex = '#2B164A') {
  const g = new THREE.Group();
  g.name = 'hero_white_cowlick_hair';
  g.position.y = HEAD_YC;
  const hairMat = makeWhiteHairMat();
  const hairContourHex = '#5B5672'; // Sleek cool grey-indigo contour matching reference hair
  const hairOutlineT = headR * 0.026;

  const specs = [
    // Left smaller petal curving smoothly up-left
    { len: headR * 0.36, rad: headR * 0.135, bx: -headR * 0.21, bz: -headR * 0.03, pos: [-headR * 0.07, headR * 0.90, headR * 0.04], rz:  0.34 },
    // Center dominant plump petal sweeping boldly up & right
    { len: headR * 0.50, rad: headR * 0.175, bx:  headR * 0.33, bz: -headR * 0.04, pos: [-headR * 0.01, headR * 0.92, headR * 0.07], rz: -0.08 },
    // Right secondary petal sweeping cleanly right
    { len: headR * 0.38, rad: headR * 0.130, bx:  headR * 0.30, bz: -headR * 0.05, pos: [ headR * 0.11, headR * 0.87, headR * 0.02], rz: -0.56 },
  ];

  for (const s of specs) {
    const geom = createPlumpCowlickTuftGeometry(s.len, s.rad, s.bx, s.bz);
    const part = new THREE.Group();
    const mesh = new THREE.Mesh(geom, hairMat);
    const hull = createNormalOutlineMesh(geom, hairOutlineT, hairContourHex);
    part.add(mesh, hull);
    part.position.set(s.pos[0], s.pos[1], s.pos[2]);
    part.rotation.z = s.rz;
    g.add(part);
  }

  // Subtle curved root seam crease right under the tuft cluster so hair NEVER melts into the white skull
  const rootCreaseGeom = new THREE.TorusGeometry(headR * 0.21, headR * 0.014, 8, 20, Math.PI * 0.72);
  const rootCreaseMat = new THREE.MeshBasicMaterial({ color: new THREE.Color('#7C7A94'), toneMapped: false });
  const rootCrease = new THREE.Mesh(rootCreaseGeom, rootCreaseMat);
  rootCrease.position.set(headR * 0.02, headR * 0.935, headR * 0.18);
  rootCrease.rotation.set(Math.PI * 0.42, 0, Math.PI * 0.14);
  g.add(rootCrease);

  g.userData.hairLocks = [];
  return g;
}

// 5. Full-coverage front spherical cap face overlay (1:1 mathematical match with FACE_CALIBRATION)
export function createFullFaceOverlayMesh(headR, texture) {
  const phiLength = 1.80;   // ±51.6 deg horizontally (~78.3% of head diameter)
  const thetaLength = 1.70; // ±48.7 deg vertically (~75.1% of head diameter)
  const geom = new THREE.SphereGeometry(
    headR * 1.018,
    36,
    28,
    Math.PI * 0.5 - phiLength * 0.5,
    phiLength,
    Math.PI * 0.5 - thetaLength * 0.5,
    thetaLength
  );
  const mat = new THREE.MeshBasicMaterial({
    map: texture,
    transparent: true,
    depthWrite: false,
    toneMapped: false,
  });
  const mesh = new THREE.Mesh(geom, mat);
  mesh.name = 'hero_face_overlay_12fps';
  mesh.position.y = HEAD_YC;
  mesh.scale.set((HEAD_RX / HEAD_RY) * 1.028, 1.028, (HEAD_RZ / HEAD_RY) * 1.028);
  mesh.renderOrder = 2;
  mesh.userData.noOutline = true;
  return mesh;
}

/**
 * Clean geometric TOI-style toon crowd hair library (6 bold matte designs).
 */
function buildCrowdHairGroup(style, hairMat, outlineT, inkHex = INK_HEX, whiteMat = hairMat) {
  const aliases = {
    hero_slick_tendrils: 'hero_white_cowlick',
    hero_crown_tuft: 'hero_white_cowlick',
    luckbloxx_spiky: 'toi_wavy_fringe',
    luckbloxx_parted: 'toi_dome_parted',
    side_part_bob: 'toi_dome_parted',
    classic_side_part: 'toi_dome_parted',
    layered_fringe: 'toi_wavy_fringe',
    bowl_layers: 'toi_wavy_fringe',
    midpart_wave: 'toi_dome_parted',
    swept_side_wave: 'toi_swept_bun',
    textured_crop: 'toi_slick_cap',
    curtain_middle: 'toi_dome_parted',
    spiky_quiff: 'toi_wavy_fringe',
    pompadour_part: 'toi_slick_cap',
    flowing_long_wave: 'toi_swept_bun',
    long_bob: 'toi_swept_bun',
    wavy_curtains: 'toi_dome_parted',
    curly_cap: 'toi_curly_afro',
    curly_afro: 'toi_curly_afro',
    twin_buns: 'toi_swept_bun',
    high_ponytail: 'toi_swept_bun',
    top_bun: 'toi_swept_bun',
    elder_tufts: 'toi_swept_bun',
    elder_waves: 'toi_swept_bun',
  };
  const resolved = aliases[style] || style;
  if (resolved === 'hero_white_cowlick') return buildHeroWhiteCowlickHair(HEAD_RY, inkHex);

  const group = new THREE.Group();
  group.userData.hairLocks = [];

  if (resolved === 'toi_bald' || resolved === 'bald' || resolved === 'none') {
    return group;
  }

  if (resolved === 'toi_dome_parted') {
    // Smooth snug cap over top & back (phi up to 108° at back, 46° at forehead with gentle M/V-arch dip at th = 0)
    const capGeom = cachedGeom('toi_dome_parted_cap_v1', () =>
      buildFittedScalpGeom((th) => {
        const front = Math.max(0, Math.cos(th));
        const back = Math.max(0, -Math.cos(th));
        const a = Math.abs(Math.atan2(Math.sin(th), Math.cos(th)));
        const archDip = Math.exp(-(((a - THREE.MathUtils.degToRad(26)) / THREE.MathUtils.degToRad(18)) ** 2)) * 8;
        const centerV = Math.exp(-((a / THREE.MathUtils.degToRad(10)) ** 2)) * 5;
        const deg = 76 - 30 * (front ** 1.15) - archDip + centerV + 32 * (back ** 1.15);
        return THREE.MathUtils.degToRad(deg);
      }, 0.015, 48, 12)
    );
    group.add(makeOutlinedPart('toi_dome_parted_cap_v1', capGeom, hairMat, outlineT * 0.72, true, inkHex));
    return group;
  }

  if (resolved === 'toi_curly_afro') {
    // Clean base cap (phi up to 102° at back, 48° at front) + 26 big chunky overlapping spherical puffs
    const capGeom = cachedGeom('toi_afro_cap_v1', () =>
      buildFittedScalpGeom((th) => {
        const front = Math.max(0, Math.cos(th));
        const back = Math.max(0, -Math.cos(th));
        const deg = 74 - 26 * (front ** 1.15) + 28 * (back ** 1.15);
        return THREE.MathUtils.degToRad(deg);
      }, 0.014, 40, 10)
    );
    group.add(makeOutlinedPart('toi_afro_cap_v1', capGeom, hairMat, outlineT * 0.65, true, inkHex));

    const puffSpecs = [
      // Crown (4)
      [0, 14, 0.076], [90, 22, 0.072], [210, 22, 0.072], [330, 22, 0.072],
      // Upper ring (8)
      [0, 44, 0.068], [45, 46, 0.068], [90, 48, 0.074], [135, 48, 0.074],
      [180, 46, 0.076], [225, 48, 0.074], [270, 48, 0.074], [315, 46, 0.068],
      // Mid sides & back (8 — face front clear)
      [68, 72, 0.072], [102, 74, 0.074], [138, 74, 0.076], [180, 72, 0.078],
      [222, 74, 0.076], [258, 74, 0.074], [292, 72, 0.072], [160, 88, 0.066],
      // Lower back & temples (6)
      [88, 96, 0.066], [122, 98, 0.070], [156, 100, 0.070],
      [204, 100, 0.070], [238, 98, 0.070], [272, 96, 0.066],
    ];
    puffSpecs.forEach(([thDeg, phiDeg, rad], idx) => {
      const key = `toi_afro_puff_${idx}`;
      const g = cachedGeom(key, () => new THREE.SphereGeometry(rad, 14, 12));
      const p = headPoint(THREE.MathUtils.degToRad(thDeg), THREE.MathUtils.degToRad(phiDeg), 0.022);
      const m = makeOutlinedPart(key, g, hairMat, outlineT * 0.62, true, inkHex);
      m.position.copy(p);
      group.add(m);
    });
    return group;
  }

  if (resolved === 'toi_wavy_fringe') {
    // Snug back cap (phi up to 106° at back) + 5 chunky rounded pillow-lobe bangs across forehead
    const capGeom = cachedGeom('toi_wavy_cap_v1', () =>
      buildFittedScalpGeom((th) => {
        const front = Math.max(0, Math.cos(th));
        const back = Math.max(0, -Math.cos(th));
        const deg = 76 - 28 * (front ** 1.15) + 30 * (back ** 1.15);
        return THREE.MathUtils.degToRad(deg);
      }, 0.015, 44, 12)
    );
    group.add(makeOutlinedPart('toi_wavy_cap_v1', capGeom, hairMat, outlineT * 0.72, true, inkHex));

    const bangThetas = [-56, -28, 0, 28, 56];
    const bangPhis = [50, 52, 53, 52, 50];
    bangThetas.forEach((thDeg, idx) => {
      const key = `toi_wavy_lobe_${idx}`;
      const g = cachedGeom(key, () => {
        const s = new THREE.SphereGeometry(0.056, 14, 12);
        s.scale(0.86, 1.08, 0.76);
        return s;
      });
      const p = headPoint(THREE.MathUtils.degToRad(thDeg), THREE.MathUtils.degToRad(bangPhis[idx]), 0.016);
      const m = makeOutlinedPart(key, g, hairMat, outlineT * 0.66, true, inkHex);
      m.position.copy(p);
      m.rotation.set(THREE.MathUtils.degToRad(-24), THREE.MathUtils.degToRad(thDeg * 0.75), 0);
      group.add(m);
    });
    return group;
  }

  if (resolved === 'toi_swept_bun') {
    // Smooth cap (phi up to 102°) + 2 thick smooth sweeping curtain bangs parted slightly off-center + large rounded bun at back crown
    const capGeom = cachedGeom('toi_bun_cap_v1', () =>
      buildFittedScalpGeom((th) => {
        const front = Math.max(0, Math.cos(th));
        const back = Math.max(0, -Math.cos(th));
        const deg = 74 - 28 * (front ** 1.15) + 28 * (back ** 1.15);
        return THREE.MathUtils.degToRad(deg);
      }, 0.014, 44, 12)
    );
    group.add(makeOutlinedPart('toi_bun_cap_v1', capGeom, hairMat, outlineT * 0.70, true, inkHex));

    // Left & right off-center sweeping curtain bangs
    const bangDefs = [
      { key: 'toi_bun_bang_l', th: -34, phi: 48, rz: -0.48, sx: 1.48, sy: 0.72, sz: 0.72 },
      { key: 'toi_bun_bang_r', th: 24, phi: 49, rz: 0.42, sx: 1.62, sy: 0.74, sz: 0.72 },
    ];
    for (const bd of bangDefs) {
      const g = cachedGeom(bd.key, () => {
        const s = new THREE.SphereGeometry(0.068, 16, 12);
        s.scale(bd.sx, bd.sy, bd.sz);
        return s;
      });
      const p = headPoint(THREE.MathUtils.degToRad(bd.th), THREE.MathUtils.degToRad(bd.phi), 0.018);
      const m = makeOutlinedPart(bd.key, g, hairMat, outlineT * 0.66, true, inkHex);
      m.position.copy(p);
      m.rotation.set(THREE.MathUtils.degToRad(-28), THREE.MathUtils.degToRad(bd.th * 0.65), bd.rz);
      group.add(m);
    }

    // Large rounded bun sphere perched neatly on upper back crown (th = PI, phi ~54°)
    const bunGeom = cachedGeom('toi_bun_sphere_v1', () => new THREE.SphereGeometry(0.092, 18, 14));
    const bunPos = headPoint(Math.PI, THREE.MathUtils.degToRad(54), 0.064);
    const bun = makeOutlinedPart('toi_bun_sphere_v1', bunGeom, hairMat, outlineT * 0.72, true, inkHex);
    bun.position.copy(bunPos);
    group.add(bun);
    return group;
  }

  // Default / 'toi_slick_cap': super clean smooth rounded cap over top half of head (86° back, 42° forehead)
  const capGeom = cachedGeom('toi_slick_cap_v1', () =>
    buildFittedScalpGeom((th) => {
      const front = Math.max(0, Math.cos(th));
      const back = Math.max(0, -Math.cos(th));
      const deg = 64 - 22 * (front ** 1.15) + 22 * (back ** 1.15);
      return THREE.MathUtils.degToRad(deg);
    }, 0.016, 48, 12)
  );
  group.add(makeOutlinedPart('toi_slick_cap_v1', capGeom, hairMat, outlineT * 0.72, true, inkHex));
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
  const key = `unified_face_v10_${state}`;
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
    const mY = state === 'sad_bearded' ? S * 0.90 : my;
    drawPurpleBlueEye(lx, ey, ERX, ERY + 2, false);
    drawPurpleBlueEye(rx, ey, ERX, ERY + 2, false);
    drawBoldArchBrow(lx - 58, ey - 94, lx - 2, ey - 114, lx + 52, ey - 122, 24);
    drawBoldArchBrow(rx - 52, ey - 122, rx + 2, ey - 114, rx + 58, ey - 94, 24);
    ctx.strokeStyle = ink;
    ctx.lineWidth = state === 'sad_bearded' ? 17 : 15;
    ctx.beginPath();
    ctx.moveTo(S * 0.40, mY + 10);
    ctx.quadraticCurveTo(S * 0.50, mY - 14, S * 0.60, mY + 10);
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
  const mat = getGlassesMaterial(); // FrontSide material (fixes inside-out BackSide rims!)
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
    height = 1.74,
    shirtHex = '#565E6C',
    pantsHex = '#324B74',
    hairHex = '#1D1E26',
    skinHex = '#FFFFFF',
    shoeHex = '#2D3440',
    hairStyle = 'hero_white_cowlick',
    expression = 'confident',
    hasHoodie = true,
    hasFullBeard = false,
    hasRedBracelet = false,
    hasGlasses = false,
    squareGlasses = false,
    logoMat = null,
    levelText = '',
    hairVar = 0,
    inkHex: inkHexOpt = undefined,
    clayMode = false,
    gender = 'male',
    faceSize = 1024,
  } = opts;

  const s = height / 1.25;
  const isHeroStyle =
    hairStyle === 'hero_white_cowlick' ||
    hairStyle === 'hero_crown_tuft' ||
    hairStyle === 'hero_slick_tendrils';
  const isWhiteSkin = String(skinHex).trim().toUpperCase() === '#FFFFFF';
  const inkHex = inkHexOpt !== undefined ? inkHexOpt : '#2B164A';
  const outlineT = HEAD_RY * 0.030;
  const headOutlineT = HEAD_RY * 0.044;

  const skinMat = clayMode
    ? new THREE.MeshPhysicalMaterial({ color: new THREE.Color(skinHex), roughness: 0.56, metalness: 0.0, sheen: 0.25, sheenRoughness: 0.65 })
    : isWhiteSkin
      ? makeWhiteSkinMat()
      : makeToonMat(skinHex, { emissiveHex: '#FFF2E6', emissiveIntensity: 0.12 });
  const shirtMat = clayMode
    ? skinMat
    : isHeroStyle
      ? createOutfitToonMaterial('#2D313C', 'hoodie_fleece', '#E54B4B')
      : makeToonMat(shirtHex);
  const pocketColor = new THREE.Color(shirtHex).multiplyScalar(0.84).getStyle();
  const pocketMat = clayMode
    ? skinMat
    : isHeroStyle
      ? createOutfitToonMaterial('#242732', 'solid_seamed')
      : makeToonMat(pocketColor);
  const pantsMat = clayMode
    ? skinMat
    : isHeroStyle
      ? createOutfitToonMaterial('#1F2330', 'solid_seamed')
      : makeToonMat(pantsHex);
  const hairMat = makeHairToonMat(hairHex);
  const shoeMat = clayMode ? skinMat : makeToonMat(shoeHex);
  const soleMat = makeToonMat('#F8FAFC');
  const stringMat = makeToonMat('#E2E8F0');

  const root = new THREE.Group();
  root.scale.setScalar(s);

  const hip = new THREE.Group();
  hip.position.set(0, 0.49, 0);
  root.add(hip);

  const torsoGeom = cachedGeom('char_torso', buildTorsoGeom);
  const torsoMesh = makeOutlinedPart('char_torso', torsoGeom, shirtMat, outlineT, true, inkHex);
  hip.add(torsoMesh);

  if (isHeroStyle && !clayMode) {
    const heroArt = createTorsoFrontArtShell(0.105, 0.110, 0.335, {
      type: 'hoodie_hero',
      primaryColor: '#2D313C',
      accentColor: '#E54B4B',
    });
    heroArt.position.set(0, 0.195, 0);
    heroArt.scale.set(1.44, 1.0, 0.90);
    heroArt.userData.noOutline = true;
    hip.add(heroArt);
  }

  const hoodieDetails = new THREE.Group();
  hoodieDetails.name = 'hoodie_details';
  hip.add(hoodieDetails);

  if (hasHoodie) {
    const hemGeom = cachedGeom('char_hem', () => {
      const g = new THREE.TorusGeometry(0.122, 0.017, 10, 22);
      g.rotateX(Math.PI * 0.5);
      g.scale(1.16, 1.0, 0.74);
      return g;
    });
    const hem = makeOutlinedPart('char_hem', hemGeom, pocketMat, outlineT * 0.65, true, inkHex);
    hem.position.set(0, 0.015, 0);
    if (!isHeroStyle) hoodieDetails.add(hem);

    const pocketGeom = cachedGeom('char_pocket', () => new THREE.BoxGeometry(0.175, 0.095, 0.032));
    const pocket = makeOutlinedPart('char_pocket', pocketGeom, pocketMat, outlineT * 0.6, true, inkHex);
    pocket.position.set(0, 0.086, 0.082);
    if (!isHeroStyle) hoodieDetails.add(pocket);

    const hoodGeom = cachedGeom('char_hood', () => {
      const g = new THREE.SphereGeometry(0.115, 16, 12);
      g.scale(1.02, 0.52, 0.58);
      return g;
    });
    const hood = makeOutlinedPart('char_hood', hoodGeom, shirtMat, outlineT * 0.78, true, inkHex);
    hood.position.set(0, 0.348, -0.078);
    hood.rotation.x = THREE.MathUtils.degToRad(16);
    hoodieDetails.add(hood);

    const collarGeom = cachedGeom('char_collar', () => {
      const g = new THREE.TorusGeometry(0.082, 0.024, 10, 20);
      g.rotateX(Math.PI * 0.5);
      return g;
    });
    const collar = makeOutlinedPart('char_collar', collarGeom, shirtMat, outlineT * 0.65, true, inkHex);
    collar.position.set(0, 0.382, -0.008);
    collar.rotation.x = THREE.MathUtils.degToRad(-10);
    hoodieDetails.add(collar);

    const strGeom = cachedGeom('char_string', () => new THREE.CapsuleGeometry(0.0044, 0.060, 4, 8));
    for (const sx of [-1, 1]) {
      const st = makeOutlinedPart('char_string', strGeom, stringMat, 0.0020, true, inkHex);
      st.position.set(sx * 0.025, 0.332, 0.091);
      hoodieDetails.add(st);
    }
  }

  if (logoMat && !isHeroStyle) {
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
  const headMesh = makeOutlinedPart('char_head_v2', headGeom, skinMat, headOutlineT, true, inkHex);
  headPivot.add(headMesh);

  const resolvedExpr = hasFullBeard ? 'sad_bearded' : expression;
  const legacyToFace12Preset = {
    neutral: 'neutral',
    confident: 'smug',
    smug: 'smug',
    happy: 'sparkle_joy',
    cheer: 'laugh',
    joy: 'sparkle_joy',
    laugh: 'laugh',
    sad: 'sad_quiet',
    sad_bearded: 'sad_quiet',
    sad_quiet: 'sad_quiet',
    shock: 'shock',
    panic: 'wide_panic',
    wide_panic: 'wide_panic',
    awkward: 'cringe',
    cringe: 'cringe',
    skeptical: 'skeptical',
    relieved: 'relieved',
  };
  const face12Preset = legacyToFace12Preset[resolvedExpr] || 'neutral';
  const faceCtrl = createFaceController12FPS(faceSize, FACE_CALIBRATION, gender);
  faceCtrl.update(face12Preset, { gender });
  const faceOverlayMesh = createFullFaceOverlayMesh(HEAD_RY, faceCtrl.texture);
  headPivot.add(faceOverlayMesh);

  const faceGeom = cachedGeom('char_face_patch_v4', buildCurvedFacePatchGeom);
  const faceMesh = new THREE.Mesh(faceGeom, getFaceMaterial(resolvedExpr));
  faceMesh.castShadow = false;
  faceMesh.receiveShadow = false;
  faceMesh.userData.noOutline = true;
  faceMesh.visible = false;
  headPivot.add(faceMesh);

  let hairGroup = null;
  if (isHeroStyle) {
    hairGroup = buildHeroWhiteCowlickHair(HEAD_RY, inkHex);
    headPivot.add(hairGroup);
  } else if (hairStyle && hairStyle !== 'none') {
    hairGroup = buildCrowdHairGroup(hairStyle, hairMat, clayMode ? 0 : outlineT, inkHex, skinMat);
    hairGroup.scale.set(1 + 0.025 * hairVar, 1 + 0.025 * Math.abs(hairVar), 1);
    hairGroup.rotation.y = THREE.MathUtils.degToRad(5 * hairVar);
    headPivot.add(hairGroup);
  }
  const hairLocks = hairGroup?.userData?.hairLocks || [];
  const hairPhysics = hairLocks.length ? createHairPhysicsController(headPivot, hairLocks) : null;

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

  const armMounts = [];
  const legMounts = [];
  const defaultShoes = [];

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

    if (isHeroStyle && !clayMode) {
      const cuff = buildWristCuffV2('#252833', '#E54B4B', 0.034, createNormalOutlineMesh);
      cuff.position.set(0, 0.014, 0);
      limb.endMount.add(cuff);
    } else if (hasRedBracelet && side === 'r') {
      const br = makeOutlinedPart('char_brace', braceG, makeToonMat('#EF4444'), outlineT * 0.42, true, inkHex);
      br.position.set(0, 0.014, 0);
      limb.endMount.add(br);
    }
    armMounts.push(limb.endMount);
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

    let shoeObj;
    if (isHeroStyle && !clayMode) {
      shoeObj = buildDetailedShoeV2('sneaker', '#D93B48', 0.85, createNormalOutlineMesh);
      shoeObj.position.set(0, -0.048, 0);
    } else {
      shoeObj = buildCartoonSneakerGroup(shoeMat, soleMat, outlineT, inkHex);
    }
    limb.endMount.add(shoeObj);
    defaultShoes.push(shoeObj);
    legMounts.push(limb.endMount);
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
    levelBadge.position.set(0, 0.66, 0); // clears tall spiky hair cleanly
    headPivot.add(levelBadge);
  }

  const armMeshes = Object.values(arms)
    .map((r) => r.limb.group.children.find((ch) => ch.isMesh && !ch.userData.noOutline))
    .filter(Boolean);
  const legMeshes = Object.values(legs)
    .map((r) => r.limb.group.children.find((ch) => ch.isMesh && !ch.userData.noOutline))
    .filter(Boolean);

  return {
    root,
    group: root,
    pivots: { root, hip, head: headPivot },
    parts: {
      headGroup: headPivot,
      torsoGroup: hip,
      torsoMesh,
      armMeshes,
      legMeshes,
      armMounts,
      legMounts,
      defaultShoes,
      hoodieDetails,
      faceOverlay: faceOverlayMesh,
    },
    setArmPose,
    setLegPose,
    updateHairPhysics: (dt, windVec) => { if (hairPhysics) hairPhysics.update(dt, windVec); },
    resetHairPhysics: () => { if (hairPhysics) hairPhysics.reset(); },
    getHairPhysicsState: () => (hairPhysics ? hairPhysics.getState() : { lockCount: 0, avgTipOffset: [0, 0, 0], maxTipDisp: 0 }),
    headMesh,
    faceMesh,
    faceOverlayMesh,
    faceCtrl,
    levelBadge,
  };
}
