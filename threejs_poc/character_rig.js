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

/**
 * True Rubber-Hose Continuous Limb Builder (zero stick-kinks, zero elbow/knee outline seams).
 * Sweeps a single seamless tube + hemispherical end-caps along a Quadratic Bezier curve (P0 -> P1 -> P2)
 * using twist-free parallel transport frames, updating both the cel-shaded mesh and its single outline hull.
 */
const LIMB_BODY_RINGS = 14;
const LIMB_RADIAL = 12;
const LIMB_CAP_RINGS = 2; // per end

function createRubberHoseLimb({ radiusTop, radiusBot, mat, outlineT, inkHex = INK_HEX }) {
  const totalRings = LIMB_CAP_RINGS + LIMB_BODY_RINGS + LIMB_CAP_RINGS; // 18 rings
  const ringVerts = LIMB_RADIAL + 1;
  const vertCount = totalRings * ringVerts + 2; // +2 poles

  const mainPos = new Float32Array(vertCount * 3);
  const outPos = new Float32Array(vertCount * 3);
  const indices = [];

  for (let r = 0; r < totalRings - 1; r++) {
    for (let i = 0; i < LIMB_RADIAL; i++) {
      const a = r * ringVerts + i;
      const b = a + 1;
      const c = a + ringVerts;
      const d = c + 1;
      // Verified outward CCW winding for N x B = T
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
    group.add(outMesh);
  }

  const endMount = new THREE.Group();
  group.add(endMount);

  // Reusable scratch vectors (zero per-frame GC churn)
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

    // Start pole & start hemisphere cap rings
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

    // Main rubber-hose body rings along Bezier curve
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

    // End hemisphere cap rings & end pole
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

/**
 * Sculpted Hoodie Hood-UP Cowl wrapping snugly over the baseball cap crown and framing both cheeks
 * down to the hoodie collar (matches reference photo), with a dark charcoal inner lining.
 */
function buildHoodUpGroup(outerMat, innerMat, outlineT, inkHex) {
  const group = new THREE.Group();

  const buildShell = (isInner) => {
    const nu = 16;
    const nv = 28;
    const positions = [];
    const indices = [];

    const zBack = -HEAD_RZ - (isInner ? 0.048 : 0.072);
    const zFrontTop = isInner ? 0.118 : 0.132;
    const zFrontSide = isInner ? 0.088 : 0.100;
    const zFrontBot = isInner ? 0.082 : 0.094;
    const thick = isInner ? 0.0 : 0.018;

    for (let iu = 0; iu <= nu; iu++) {
      const u = iu / nu; // 0 = back apex of hood, 1 = front face-framing rim
      // Smooth dome profile from back apex forward to face opening
      const domeProfile = Math.sin(Math.min(1, u * 1.15) * Math.PI * 0.5);
      const frontTuck = u > 0.72 ? 1.0 - 0.07 * ((u - 0.72) / 0.28) : 1.0;

      for (let iv = 0; iv <= nv; iv++) {
        const ang = (iv / nv) * Math.PI * 2; // 0 = top (+Y), PI/2 = left (+X), PI = bottom collar (-Y)
        const ca = Math.cos(ang);
        const sa = Math.sin(ang);

        const topW = Math.max(0, ca);
        const botW = Math.max(0, -ca);
        const sideW = Math.abs(sa);

        // Front Z varies around the opening: furthest forward over the cap top, curves along cheeks to V-collar
        const zFront = topW * zFrontTop + sideW * zFrontSide + botW * zFrontBot;
        const z = zBack + (zFront - zBack) * (u ** 0.85);

        // Extra vertical headroom on top to clear the baseball cap crown cleanly; tapers neatly into hoodie collar at bottom
        const rx = (HEAD_RX + 0.040 + thick) * domeProfile * frontTuck * (1.0 - 0.34 * botW * (0.4 + 0.6 * u));
        const ryTop = (HEAD_RY + 0.056 + thick) * domeProfile * frontTuck;
        const ryBot = (HEAD_RY + 0.030 + thick * 0.5) * (0.42 + 0.58 * domeProfile);

        const x = rx * sa;
        const yCenter = HEAD_YC + 0.010;
        const y = ca >= 0
          ? yCenter + ryTop * ca
          : Math.max(-0.022, yCenter + ryBot * ca);

        positions.push(x, y, z);
      }
    }

    for (let iu = 0; iu < nu; iu++) {
      for (let iv = 0; iv < nv; iv++) {
        const a = iu * (nv + 1) + iv;
        const b = a + 1;
        const c = a + (nv + 1);
        const d = c + 1;
        if (!isInner) {
          indices.push(a, c, b, b, c, d);
        } else {
          indices.push(a, b, c, b, d, c);
        }
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    g.setIndex(indices);
    g.computeVertexNormals();
    return g;
  };

  const outerG = cachedGeom('hood_up_outer_v1', () => buildShell(false));
  const innerG = cachedGeom('hood_up_inner_v1', () => buildShell(true));

  group.add(makeOutlinedPart('hood_up_outer_v1', outerG, outerMat, outlineT * 0.85, true, inkHex));
  const innerMesh = new THREE.Mesh(innerG, innerMat);
  innerMesh.castShadow = false;
  innerMesh.receiveShadow = true;
  group.add(innerMesh);

  // Rolled front lip cuff connecting outer & inner hood smoothly around face opening
  const lipG = cachedGeom('hood_up_lip_v1', () => {
    const pts = [];
    const segs = 28;
    for (let i = 0; i < segs; i++) {
      const ang = (i / segs) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      const topW = Math.max(0, ca);
      const botW = Math.max(0, -ca);
      const sideW = Math.abs(sa);
      const z = topW * 0.126 + sideW * 0.094 + botW * 0.088;
      const rx = (HEAD_RX + 0.048) * 0.93 * (1.0 - 0.34 * botW);
      const x = rx * sa;
      const yCenter = HEAD_YC + 0.010;
      const y = ca >= 0 ? yCenter + (HEAD_RY + 0.064) * 0.93 * ca : Math.max(-0.020, yCenter + (HEAD_RY + 0.032) * ca);
      pts.push(new THREE.Vector3(x, y, z));
    }
    const curve = new THREE.CatmullRomCurve3(pts, true);
    return new THREE.TubeGeometry(curve, 36, 0.013, 8, true);
  });
  group.add(makeOutlinedPart('hood_up_lip_v1', lipG, outerMat, outlineT * 0.55, false, inkHex));

  return group;
}

/**
 * Subtle LuckBloxx-style soft tufted bangs peeking cleanly under the front edge of the baseball cap
 * without clipping through the cap or hood.
 */
function buildCapUnderBangs(hairMat, outlineT, inkHex) {
  const g = new THREE.Group();
  const tuftG = cachedGeom('cap_bang_tuft', () => {
    const s = new THREE.SphereGeometry(0.034, 10, 8);
    s.scale(1.15, 0.72, 0.65);
    return s;
  });
  const coords = [
    [-0.082, HEAD_YC + 0.106, HEAD_RZ - 0.022, 0.25],
    [-0.028, HEAD_YC + 0.114, HEAD_RZ - 0.008, 0.08],
    [0.032, HEAD_YC + 0.112, HEAD_RZ - 0.008, -0.10],
    [0.084, HEAD_YC + 0.104, HEAD_RZ - 0.022, -0.26],
  ];
  for (const [x, y, z, rz] of coords) {
    const m = makeOutlinedPart('cap_bang_tuft', tuftG, hairMat, outlineT * 0.50, false, inkHex);
    m.position.set(x, y, z);
    m.rotation.z = rz;
    g.add(m);
  }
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

function buildCrowdHairGroup(style, hairMat, outlineT, inkHex = INK_HEX) {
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
  group.add(makeOutlinedPart(`hair_cap_v2_${style}`, capGeom, hairMat, outlineT * 0.80, true, inkHex));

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
    const ponyG = cachedGeom('hair_ponytail_v2', () =>
      buildBezierLockGeom([0, HEAD_YC + 0.138, -0.162], [0, HEAD_YC - 0.025, -0.292], [0, 0.048, -0.075], 0.050)
    );
    group.add(makeOutlinedPart('hair_ponytail_v2', ponyG, hairMat, outlineT * 0.78, true, inkHex));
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
      const m = makeOutlinedPart('hair_curl_puff', curlG, hairMat, outlineT * 0.70, true, inkHex);
      m.position.set(cx, cy, cz);
      m.scale.set(1.05, 0.88, 1.05);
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
    g.add(lace);
  }

  return g;
}

/**
 * Face decal generator supporting BOTH:
 * - 'luckbloxx': exact LuckBloxx look (large tall purple-indigo #5B42B0 oval eyes with dual white highlights,
 *   smooth pill-rounded purple-indigo curved brows, clean solid purple-indigo expressive mouths)
 * - 'standard': crowd comic faces (glossy black eyes, tapered brush brows, expression-driven peach blush)
 */
function getFaceMaterial(state, faceStyle = 'standard') {
  const key = `${faceStyle}_${state}`;
  if (_faceMatCache.has(key)) return _faceMatCache.get(key);

  const S = 512;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, S, S);

  if (faceStyle === 'luckbloxx') {
    const ink = '#5A42B2'; // Signature LuckBloxx rich purple-indigo eyes/brows/mouth
    const lx = S * 0.30;
    const rx = S * 0.70;
    const ey = S * 0.54;
    const my = S * 0.77;

    ctx.strokeStyle = ink;
    ctx.fillStyle = ink;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    const drawLuckBloxxEye = (cx, cy, erx = 46, ery = 70) => {
      ctx.fillStyle = ink;
      ctx.beginPath();
      ctx.ellipse(cx, cy, erx, ery, 0, 0, Math.PI * 2);
      ctx.fill();
      // Large crisp upper-right white specular oval
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath();
      ctx.ellipse(cx + erx * 0.24, cy - ery * 0.28, erx * 0.32, ery * 0.24, -0.22, 0, Math.PI * 2);
      ctx.fill();
      // Small crisp lower-left white catchlight dot
      ctx.beginPath();
      ctx.ellipse(cx - erx * 0.26, cy + ery * 0.34, erx * 0.14, ery * 0.11, 0.2, 0, Math.PI * 2);
      ctx.fill();
    };

    const drawRoundedBrow = (x1, y1, cx, cy, x2, y2, width = 16) => {
      ctx.strokeStyle = ink;
      ctx.lineWidth = width;
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.quadraticCurveTo(cx, cy, x2, y2);
      ctx.stroke();
    };

    if (state === 'shock' || state === 'panic') {
      // Exact LuckBloxx surprised "o" mouth & wide eyes
      drawLuckBloxxEye(lx, ey, 46, 72);
      drawLuckBloxxEye(rx, ey, 46, 72);
      drawRoundedBrow(lx - 44, ey - 94, lx + 4, ey - 116, lx + 44, ey - 96, 15);
      drawRoundedBrow(rx - 44, ey - 96, rx - 4, ey - 116, rx + 44, ey - 94, 15);
      ctx.fillStyle = ink;
      ctx.beginPath();
      ctx.ellipse(S * 0.50, my, 24, 34, 0, 0, Math.PI * 2);
      ctx.fill();
    } else if (state === 'happy' || state === 'cheer') {
      drawLuckBloxxEye(lx, ey, 45, 66);
      drawLuckBloxxEye(rx, ey, 45, 66);
      drawRoundedBrow(lx - 42, ey - 92, lx, ey - 112, lx + 42, ey - 92, 15);
      drawRoundedBrow(rx - 42, ey - 92, rx, ey - 112, rx + 42, ey - 92, 15);
      // Clean warm rounded open smile
      ctx.fillStyle = ink;
      ctx.beginPath();
      ctx.moveTo(S * 0.39, my - 14);
      ctx.quadraticCurveTo(S * 0.50, my - 8, S * 0.61, my - 14);
      ctx.bezierCurveTo(S * 0.61, my + 34, S * 0.39, my + 34, S * 0.39, my - 14);
      ctx.closePath();
      ctx.fill();
    } else {
      // Default 'confident' / 'neutral': big glossy LuckBloxx purple eyes, smooth arched brows, clean expressive smile
      drawLuckBloxxEye(lx, ey, 46, 68);
      drawLuckBloxxEye(rx, ey, 46, 68);
      drawRoundedBrow(lx - 44, ey - 92, lx + 6, ey - 112, lx + 44, ey - 86, 15.5);
      drawRoundedBrow(rx - 44, ey - 86, rx - 6, ey - 112, rx + 44, ey - 92, 15.5);
      ctx.strokeStyle = ink;
      ctx.lineWidth = 14;
      ctx.beginPath();
      ctx.moveTo(S * 0.42, my - 8);
      ctx.quadraticCurveTo(S * 0.51, my + 20, S * 0.60, my - 12);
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

  // Standard crowd faces (with expression-driven peach blush)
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
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.ellipse(cx - erx * 0.28, cy - ery * 0.28, erx * 0.26, ery * 0.22, -0.25, 0, Math.PI * 2);
    ctx.fill();
  };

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
    ctx.beginPath(); ctx.moveTo(S * 0.44, my - 4); ctx.quadraticCurveTo(S * 0.50, my + 14, S * 0.56, my - 4); ctx.stroke();
  } else if (state === 'confident') {
    drawGlossyEye(lx, ey, 38, 50);
    drawGlossyEye(rx, ey, 38, 50);
    drawBrushBrow(lx + 36, ey - 70, lx - 42, ey - 84, -12, 11.5, 4.5);
    drawBrushBrow(rx - 36, ey - 70, rx + 42, ey - 84, -12, 11.5, 4.5);
    ctx.lineWidth = 10.5;
    ctx.beginPath(); ctx.moveTo(S * 0.42, my - 6); ctx.quadraticCurveTo(S * 0.51, my + 20, S * 0.60, my - 14); ctx.stroke();
  } else if (state === 'happy') {
    drawPeachBlush(0.55);
    ctx.lineWidth = 14;
    ctx.beginPath(); ctx.arc(lx, ey + 14, 34, Math.PI * 1.14, Math.PI * 1.86); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey + 14, 34, Math.PI * 1.14, Math.PI * 1.86); ctx.stroke();
    drawBrushBrow(lx + 32, ey - 66, lx - 38, ey - 62, -14, 10.0, 4.0);
    drawBrushBrow(rx - 32, ey - 66, rx + 38, ey - 62, -14, 10.0, 4.0);
    ctx.lineWidth = 11.5;
    ctx.beginPath(); ctx.moveTo(S * 0.40, my - 10); ctx.quadraticCurveTo(S * 0.50, my + 26, S * 0.60, my - 10); ctx.stroke();
  } else if (state === 'cheer') {
    drawPeachBlush(0.50);
    ctx.lineWidth = 14;
    ctx.beginPath(); ctx.arc(lx, ey + 10, 33, Math.PI * 1.14, Math.PI * 1.86); ctx.stroke();
    ctx.beginPath(); ctx.arc(rx, ey + 10, 33, Math.PI * 1.14, Math.PI * 1.86); ctx.stroke();
    drawBrushBrow(lx + 32, ey - 72, lx - 38, ey - 60, -10, 10.5, 4.0);
    drawBrushBrow(rx - 32, ey - 72, rx + 38, ey - 60, -10, 10.5, 4.0);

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
  _faceMatCache.set(key, mat);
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
 * Normalize & auto-orient an uploaded Sketchfab `baseball_cap.glb` so its curved brim/visor
 * ALWAYS points strictly +Z (forward over the forehead), cel-shaded charcoal with clean ink outline.
 */
export function prepareBaseballCapTemplate(gltfScene, capHex = '#2E3440', inkHex = '#322B4E') {
  const root = gltfScene.clone(true);
  root.updateMatrixWorld(true);

  const box = new THREE.Box3().setFromObject(root);
  const size = new THREE.Vector3();
  box.getSize(size);

  // Align longest horizontal axis to Z (front-to-back)
  if (size.x > size.z * 1.04) {
    root.rotation.y = Math.PI * 0.5;
    root.updateMatrixWorld(true);
  }

  // Detect visor direction: lower 45% vertices protrude farther along front axis than upper crown
  const box2 = new THREE.Box3().setFromObject(root);
  const size2 = new THREE.Vector3();
  const center2 = new THREE.Vector3();
  box2.getSize(size2);
  box2.getCenter(center2);

  let lowMaxZ = -Infinity, lowMinZ = Infinity;
  let highMaxZ = -Infinity, highMinZ = Infinity;
  const v = new THREE.Vector3();
  const ySplit = box2.min.y + size2.y * 0.45;
  root.traverse((n) => {
    if (!n.isMesh || !n.geometry?.attributes?.position) return;
    const pos = n.geometry.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(n.matrixWorld);
      if (v.y <= ySplit) {
        if (v.z > lowMaxZ) lowMaxZ = v.z;
        if (v.z < lowMinZ) lowMinZ = v.z;
      } else {
        if (v.z > highMaxZ) highMaxZ = v.z;
        if (v.z < highMinZ) highMinZ = v.z;
      }
    }
  });
  const frontProtrude = lowMaxZ - highMaxZ;
  const backProtrude = highMinZ - lowMinZ;
  if (backProtrude > frontProtrude) {
    root.rotation.y += Math.PI;
    root.updateMatrixWorld(true);
  }

  // Re-measure after orientation fix and normalize width to fit snug on HEAD_RX
  const box3 = new THREE.Box3().setFromObject(root);
  const size3 = new THREE.Vector3();
  const center3 = new THREE.Vector3();
  box3.getSize(size3);
  box3.getCenter(center3);

  const targetWidth = HEAD_RX * 2.08;
  const scale = size3.x > 1e-4 ? targetWidth / size3.x : 1.0;

  const anchor = new THREE.Group();
  root.scale.setScalar(scale);
  root.position.set(
    -center3.x * scale,
    -box3.min.y * scale,
    -(box3.min.z + size3.z * 0.36) * scale, // place crown center over head, visor extends forward (+Z)
  );

  // Convert to crisp dark charcoal cel-shading + subtle outline
  const capMat = makeToonMat(capHex);
  const capOutMat = getOutlineMaterial(inkHex);
  const meshes = [];
  root.traverse((n) => {
    if (n.isMesh && n.geometry) meshes.push(n);
  });
  for (const m of meshes) {
    m.material = capMat;
    m.castShadow = true;
    m.receiveShadow = true;
    const outG = makeOutlineGeometry(m.geometry, 0.0045 / Math.max(scale, 1e-4));
    const outM = new THREE.Mesh(outG, capOutMat);
    outM.castShadow = false;
    outM.receiveShadow = false;
    m.add(outM);
  }

  anchor.add(root);
  return anchor;
}

export function createCharacter(opts = {}) {
  const {
    height = 1.25,
    shirtHex = '#565E6C',
    pantsHex = '#324B74',
    hairHex = '#2A1D1B',
    skinHex = '#FFFFFF',
    shoeHex = '#2D3440',
    hairStyle = 'short_crop',
    faceStyle = 'standard',
    expression = 'confident',
    hasHoodie = true,
    hoodUp = false,
    capTemplate = null,
    hasRedBracelet = false,
    hasGlasses = false,
    squareGlasses = false,
    hasMustache = false,
    logoMat = null,
    levelText = '',
    hairVar = 0,
    inkHex = INK_HEX,
  } = opts;

  const s = height / 1.25;
  const outlineT = 0.0078;

  const skinMat = makeToonMat(skinHex);
  const shirtMat = makeToonMat(shirtHex);
  const pocketColor = new THREE.Color(shirtHex).multiplyScalar(0.84).getStyle();
  const pocketMat = makeToonMat(pocketColor);
  const innerHoodColor = new THREE.Color(shirtHex).multiplyScalar(0.46).getStyle();
  const innerHoodMat = makeToonMat(innerHoodColor);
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

    if (!hoodUp) {
      const hoodGeom = cachedGeom('char_hood', () => {
        const g = new THREE.SphereGeometry(0.115, 16, 12);
        g.scale(1.02, 0.52, 0.58);
        return g;
      });
      const hood = makeOutlinedPart('char_hood', hoodGeom, shirtMat, outlineT * 0.78, true, inkHex);
      hood.position.set(0, 0.348, -0.078);
      hood.rotation.x = THREE.MathUtils.degToRad(16);
      hip.add(hood);
    }

    const collarGeom = cachedGeom('char_collar', () => {
      const g = new THREE.TorusGeometry(0.082, 0.024, 10, 20);
      g.rotateX(Math.PI * 0.5);
      return g;
    });
    const collar = makeOutlinedPart('char_collar', collarGeom, shirtMat, outlineT * 0.65, true, inkHex);
    collar.position.set(0, 0.382, -0.008);
    collar.rotation.x = THREE.MathUtils.degToRad(-10);
    hip.add(collar);

    const strGeom = cachedGeom('char_string', () => new THREE.CapsuleGeometry(0.0044, 0.068, 4, 8));
    for (const sx of [-1, 1]) {
      const st = makeOutlinedPart('char_string', strGeom, stringMat, 0.0020, true, inkHex);
      st.position.set(sx * 0.026, 0.326, 0.094);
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
  const headMesh = makeOutlinedPart('char_head_v2', headGeom, skinMat, outlineT, true, inkHex);
  headPivot.add(headMesh);

  const faceGeom = cachedGeom('char_face_patch_v3', buildCurvedFacePatchGeom);
  const faceMesh = new THREE.Mesh(faceGeom, getFaceMaterial(expression, faceStyle));
  faceMesh.castShadow = false;
  faceMesh.receiveShadow = false;
  headPivot.add(faceMesh);

  // Headwear & hair: Cap + Hood-Up for Hero, diverse crowd hair for everyone else
  if (capTemplate) {
    const cap = capTemplate.clone(true);
    cap.position.set(0, HEAD_YC + 0.056, 0.004);
    cap.rotation.x = THREE.MathUtils.degToRad(-7); // visor tilted slightly up so LuckBloxx eyes & brows read clearly
    headPivot.add(cap);
    headPivot.add(buildCapUnderBangs(hairMat, outlineT, inkHex));
  } else if (hairStyle && hairStyle !== 'none') {
    const hairGroup = buildCrowdHairGroup(hairStyle, hairMat, outlineT, inkHex);
    hairGroup.scale.set(1 + 0.025 * hairVar, 1 + 0.025 * Math.abs(hairVar), 1);
    hairGroup.rotation.y = THREE.MathUtils.degToRad(5 * hairVar);
    headPivot.add(hairGroup);
  }

  if (hoodUp) {
    headPivot.add(buildHoodUpGroup(shirtMat, innerHoodMat, outlineT, inkHex));
  }

  if (hasGlasses) {
    headPivot.add(buildGlassesGroup(squareGlasses));
  }
  if (hasMustache) {
    const stG = cachedGeom('char_stache', () => new THREE.SphereGeometry(0.021, 10, 8));
    for (const sx of [-1, 1]) {
      const m = makeOutlinedPart('char_stache', stG, hairMat, outlineT * 0.42, false, inkHex);
      m.position.set(sx * 0.030, HEAD_YC - 0.044, HEAD_RZ + 0.008);
      m.scale.set(1.80, 0.70, 0.65);
      headPivot.add(m);
    }
  }

  // Rubber-hose continuous arms (Hero + entire crowd)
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

  // Rubber-hose continuous legs (Hero + entire crowd)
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

  // Clean rubber-hose pose API (computes smooth Bezier curve P0 -> P1 -> P2 with zero stick kinks)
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
    // Natural forward elbow bend (around local -X) + optional outward/inward curve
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
    // Natural backward knee bend (around local +X)
    _axis.set(1, 0, 0);
    _bendQ.setFromAxisAngle(_axis, bend);
    _v2.applyQuaternion(_bendQ);
    _p2.copy(_p1).add(_v2);
    rec.limb.updateCurve(_p0, _p1, _p2, false);
    // Subtle natural foot tilt matching stride without twisting
    rec.limb.endMount.rotation.set(Math.max(-0.25, Math.min(0.45, swingX * 0.35 + bend * 0.35)), 0, 0);
  }

  // Initialize relaxed rubber-hose neutral pose
  setArmPose('l', { swingX: 0.06, swingZ: 0.16, bend: 0.35 });
  setArmPose('r', { swingX: 0.06, swingZ: -0.16, bend: 0.35 });
  setLegPose('l', { swingX: 0, bend: 0.06 });
  setLegPose('r', { swingX: 0, bend: 0.06 });

  let levelBadge = null;
  if (levelText) {
    levelBadge = createLevelBadge(levelText, 0.30);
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
