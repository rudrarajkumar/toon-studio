import * as THREE from 'three';

export const LOCKED_INK = '#2B164A';

const hairMatCache = new Map();
let sunglassLensTexCache = null;

function adjustHex(hex, factor) {
  const c = new THREE.Color(hex);
  c.r = THREE.MathUtils.clamp(c.r * factor, 0, 1);
  c.g = THREE.MathUtils.clamp(c.g * factor, 0, 1);
  c.b = THREE.MathUtils.clamp(c.b * factor, 0, 1);
  return `#${c.getHexString()}`;
}

// Procedural 512x512 illustrated toon hair texture (strands, curl crevices, buzz hatching, glossy sheen)
export function createHairTexture(hex = '#4B2E22', pattern = 'strands') {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = hex;
  ctx.fillRect(0, 0, 512, 512);

  const darkStroke = adjustHex(hex, 0.62);
  const deepStroke = adjustHex(hex, 0.48);
  const lightBand = adjustHex(hex, 1.32);

  if (pattern === 'curls') {
    // Rich scalloped curl rings & inner crease shadows (cafeteria-kid afro look)
    ctx.strokeStyle = deepStroke;
    ctx.lineWidth = 6;
    ctx.lineCap = 'round';
    for (let row = 0; row < 8; row++) {
      for (let col = 0; col < 8; col++) {
        const cx = col * 64 + (row % 2 ? 32 : 0);
        const cy = row * 64 + 32;
        ctx.beginPath();
        ctx.arc(cx, cy, 24, 0.18 * Math.PI, 0.88 * Math.PI);
        ctx.stroke();

        ctx.strokeStyle = lightBand;
        ctx.lineWidth = 4;
        ctx.beginPath();
        ctx.arc(cx - 4, cy - 5, 16, 1.15 * Math.PI, 1.72 * Math.PI);
        ctx.stroke();
        ctx.strokeStyle = deepStroke;
        ctx.lineWidth = 6;
      }
    }
  } else if (pattern === 'buzz') {
    // Clean cropped buzz-cut cross-hatching + highlight band (bodyguard look)
    ctx.strokeStyle = darkStroke;
    ctx.lineWidth = 4;
    ctx.lineCap = 'round';
    for (let y = 16; y < 512; y += 22) {
      for (let x = 10; x < 512; x += 26) {
        const jitter = ((x * 13 + y * 7) % 9) - 4;
        ctx.beginPath();
        ctx.moveTo(x + jitter, y);
        ctx.lineTo(x + jitter + 5, y + 11);
        ctx.stroke();
      }
    }
    ctx.fillStyle = 'rgba(255, 255, 255, 0.18)';
    ctx.fillRect(0, 118, 512, 46);
  } else if (pattern === 'elder') {
    // Soft wispy hair ridges for grandpa/elder tufts
    ctx.strokeStyle = darkStroke;
    ctx.lineWidth = 5;
    ctx.lineCap = 'round';
    for (let x = 18; x < 512; x += 36) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.quadraticCurveTo(x + 12, 256, x - 6, 512);
      ctx.stroke();
    }
    ctx.fillStyle = 'rgba(255, 255, 255, 0.22)';
    ctx.fillRect(0, 130, 512, 54);
  } else {
    // 'strands': crisp hand-drawn vertical flow lines + classic anime/toon crown sheen band
    ctx.strokeStyle = darkStroke;
    ctx.lineWidth = 5;
    ctx.lineCap = 'round';
    for (let i = 0; i < 24; i++) {
      const x = (i / 24) * 512 + 8;
      const sway = (i % 2 === 0 ? 10 : -10);
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.bezierCurveTo(x + sway, 170, x - sway, 340, x, 512);
      ctx.stroke();
    }

    // Soft scalloped glossy sheen ribbon across upper crown
    ctx.fillStyle = 'rgba(255, 255, 255, 0.20)';
    ctx.beginPath();
    ctx.moveTo(0, 155);
    for (let x = 0; x <= 512; x += 64) {
      ctx.quadraticCurveTo(x + 32, 136, x + 64, 155);
    }
    ctx.lineTo(512, 212);
    for (let x = 512; x >= 0; x -= 64) {
      ctx.quadraticCurveTo(x - 32, 194, x - 64, 212);
    }
    ctx.closePath();
    ctx.fill();
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 4;
  return tex;
}

// 3-tone illustrated hair material (key fill + cool shadow + crisp studio rim catchlight)
export function createHairToonMaterial(hex = '#4B2E22', pattern = 'strands') {
  const key = `${hex}_${pattern}`;
  if (hairMatCache.has(key)) return hairMatCache.get(key);

  const tex = createHairTexture(hex, pattern);
  const mat = new THREE.MeshToonMaterial({
    color: new THREE.Color('#FFFFFF'),
    map: tex,
  });

  mat.onBeforeCompile = (shader) => {
    const marker = '#include <opaque_fragment>';
    if (!shader.fragmentShader.includes(marker)) return;
    shader.fragmentShader = shader.fragmentShader.replace(
      marker,
      `${marker}
      vec3 hN = normalize(normal);
      vec3 hKey = normalize(vec3(-0.45, 0.72, 0.52));
      float hNdl = dot(hN, hKey);
      float hLit = smoothstep(0.02, 0.11, hNdl);
      vec3 baseTex = diffuseColor.rgb;
      vec3 hShadow = baseTex * vec3(0.60, 0.56, 0.72);
      vec3 hCol = mix(hShadow, baseTex * 1.04, hLit);
      float hFresnel = 1.0 - max(0.0, dot(hN, normalize(vViewPosition)));
      float hRim = smoothstep(0.56, 0.68, hFresnel) * smoothstep(-0.10, 0.45, hN.y + 0.30);
      hCol = mix(hCol, min(vec3(1.0), baseTex * 1.42 + vec3(0.18, 0.18, 0.24)), hRim * 0.52);
      gl_FragColor.rgb = hCol;
      `
    );
  };
  mat.customProgramCacheKey = () => `hair_toon_v2_${pattern}`;
  hairMatCache.set(key, mat);
  return mat;
}

// Sculpted, thick-beveled hairline dome — NEVER cuts straight across eyebrows!
function createHairlineDomeGeometry(headR, opts = {}) {
  const {
    frontTheta = 0.84,   // High front hairline (y = +0.66*headR -> well above all eyebrows!)
    sideTheta = 1.46,    // Sweeps neatly down along ears/temples
    backTheta = 1.82,    // Wraps securely around lower back of skull
    waveAmp = 0.045,     // Organic front scallop/wave
    waveFreq = 5.0,
    partAngle = 0.28,    // Slight natural side-part lift
    partDepth = 0.12,
    thickness = 1.068,
    segsA = 44,
    segsR = 16,
  } = opts;

  const positions = [];
  const uvs = [];
  const indices = [];

  for (let i = 0; i <= segsR; i++) {
    const v = i / segsR;
    // Bevel rim cleanly inward on final 2 rings so hairline has a crisp outlined edge
    let rScale = thickness;
    if (v > 0.88) {
      const b = (v - 0.88) / 0.12;
      rScale = THREE.MathUtils.lerp(thickness, 1.008, b * b);
    } else if (v > 0.55) {
      rScale = thickness + 0.014 * Math.sin(((v - 0.55) / 0.33) * Math.PI);
    }

    for (let j = 0; j <= segsA; j++) {
      const u = j / segsA;
      const alpha = -Math.PI + u * Math.PI * 2; // 0 = front (+Z)

      const cosA = Math.cos(alpha);
      const frontW = Math.max(0, cosA);
      const backW = Math.max(0, -cosA);
      const sideW = Math.pow(Math.abs(Math.sin(alpha)), 1.3);

      const sumW = frontW + sideW + backW + 1e-5;
      let thetaMax = (frontTheta * frontW + sideTheta * sideW + backTheta * backW) / sumW;

      // Apply scalloped wave + side-part notch ONLY across the front hairline
      if (frontW > 0.01) {
        const fw = Math.pow(frontW, 1.6);
        thetaMax += fw * waveAmp * Math.cos(alpha * waveFreq);
        const distPart = Math.abs(alpha - partAngle);
        if (distPart < 0.45 && partDepth > 0) {
          const p = Math.cos((distPart / 0.45) * (Math.PI * 0.5));
          thetaMax -= fw * partDepth * p * p;
        }
      }

      const theta = 0.02 + v * (thetaMax - 0.02);
      const r = headR * rScale;
      const sinT = Math.sin(theta);
      const cosT = Math.cos(theta);

      positions.push(
        r * sinT * Math.sin(alpha),
        r * cosT,
        r * sinT * Math.cos(alpha)
      );
      uvs.push(u * 2.0, 1.0 - v);
    }
  }

  const stride = segsA + 1;
  for (let i = 0; i < segsR; i++) {
    for (let j = 0; j < segsA; j++) {
      const i0 = i * stride + j;
      const i1 = i0 + 1;
      const i2 = i0 + stride;
      const i3 = i2 + 1;
      // Verified outward-facing CCW winding
      indices.push(i0, i2, i1, i2, i3, i1);
    }
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geom.setIndex(indices);
  geom.computeVertexNormals();
  return geom;
}

// Plump rounded swept lock/tuft geometry for bangs, elder side-tufts, and spikes
function createSweptLockGeometry(length, maxRad, bendX, bendY, bendZ, segsLen = 14, segsRad = 12) {
  const positions = [];
  const uvs = [];
  const indices = [];
  const ref = new THREE.Vector3(0, 0, 1);

  for (let i = 0; i <= segsLen; i++) {
    const u = i / segsLen;
    const c = u * u;
    const cx = bendX * c;
    const cy = length * u + bendY * c;
    const cz = bendZ * c;

    const uNext = Math.min(1, u + 0.02);
    const cNext = uNext * uNext;
    const T = new THREE.Vector3(
      bendX * (cNext - c),
      length * (uNext - u) + bendY * (cNext - c),
      bendZ * (cNext - c)
    ).normalize();
    let N = new THREE.Vector3().crossVectors(ref, T);
    if (N.lengthSq() < 1e-4) N.set(1, 0, 0);
    N.normalize();
    const B = new THREE.Vector3().crossVectors(T, N).normalize();

    const tip = u > 0.82 ? Math.cos(((u - 0.82) / 0.18) * (Math.PI * 0.5)) : 1.0;
    const root = u < 0.12 ? Math.sin((u / 0.12) * (Math.PI * 0.5)) : 1.0;
    const profile = (0.45 + 0.65 * Math.sin(u * Math.PI)) * (1.05 - 0.35 * u) * tip * root;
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
      uvs.push(j / segsRad, u);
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
  geom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geom.setIndex(indices);
  geom.computeVertexNormals();
  return geom;
}

function addOutlined(parent, geom, mat, outlineT, createNormalOutlineMesh, pos = null, rot = null, scale = null) {
  const g = new THREE.Group();
  const mesh = new THREE.Mesh(geom, mat);
  const hull = createNormalOutlineMesh(geom, outlineT, LOCKED_INK);
  g.add(mesh, hull);
  if (pos) g.position.set(pos[0], pos[1], pos[2]);
  if (rot) g.rotation.set(rot[0], rot[1], rot[2]);
  if (scale) g.scale.set(scale[0], scale[1], scale[2]);
  parent.add(g);
  return g;
}

// Upgraded Sculpted Hair Builder (Hero's signature white cowlick is STRICTLY PROTECTED & NEVER TOUCHED)
export function buildSculptedHairV2(hairSpec, headR, createNormalOutlineMesh) {
  const g = new THREE.Group();
  if (!hairSpec || hairSpec.style === 'bald' || hairSpec.style === 'hero_white_cowlick') {
    return g;
  }

  const style = hairSpec.style;
  g.name = `sculpted_hair_v2_${style}`;
  const color = hairSpec.color || '#4B2E22';
  const outlineT = headR * 0.032;

  const pattern =
    style === 'curly_afro' ? 'curls' :
    style === 'buzz_cut' ? 'buzz' :
    style === 'elder_side_tufts' ? 'elder' : 'strands';
  const mat = createHairToonMaterial(color, pattern);

  if (style === 'long_wavy' || style === 'long_straight') {
    // High side-parted sculpted crown clearing eyebrows completely
    const dome = createHairlineDomeGeometry(headR, {
      frontTheta: 0.80, sideTheta: 1.50, backTheta: 1.92,
      waveAmp: 0.055, waveFreq: 4.0, partAngle: 0.34, partDepth: 0.16, thickness: 1.075,
    });
    addOutlined(g, dome, mat, outlineT, createNormalOutlineMesh);

    // Sweeping side-parted front locks framing temples (zero overlap with brows/eyes)
    const lockL = createSweptLockGeometry(headR * 0.72, headR * 0.18, -headR * 0.28, -headR * 0.10, headR * 0.16);
    const lockR = createSweptLockGeometry(headR * 0.82, headR * 0.20,  headR * 0.34, -headR * 0.12, headR * 0.14);
    addOutlined(g, lockL, mat, outlineT, createNormalOutlineMesh, [-headR * 0.34, headR * 0.78, headR * 0.56], [0.22, 0.25, 2.38]);
    addOutlined(g, lockR, mat, outlineT, createNormalOutlineMesh, [ headR * 0.24, headR * 0.82, headR * 0.58], [0.20, -0.22, -2.28]);

    // Flowing back hair curtain (-Z only so chin/collar stay 100% clear)
    const backLen = headR * 2.05;
    const backCurtain = new THREE.CylinderGeometry(headR * 0.94, headR * 1.18, backLen, 22, 4, false, Math.PI * 0.62, Math.PI * 0.76);
    addOutlined(g, backCurtain, mat, outlineT, createNormalOutlineMesh, [0, -headR * 0.84, -headR * 0.16]);

    // Side framing cascades
    const sideLock = new THREE.CapsuleGeometry(headR * 0.22, headR * 1.15, 10, 14);
    addOutlined(g, sideLock, mat, outlineT, createNormalOutlineMesh, [-headR * 0.92, -headR * 0.34, headR * 0.12], [0, 0, -0.09]);
    addOutlined(g, sideLock, mat, outlineT, createNormalOutlineMesh, [ headR * 0.92, -headR * 0.34, headR * 0.12], [0, 0,  0.09]);

    if (style === 'long_wavy') {
      const curl = new THREE.SphereGeometry(headR * 0.34, 16, 12);
      addOutlined(g, curl, mat, outlineT, createNormalOutlineMesh, [-headR * 0.96, -headR * 1.06, headR * 0.04], null, [1.0, 1.18, 0.85]);
      addOutlined(g, curl, mat, outlineT, createNormalOutlineMesh, [ headR * 0.96, -headR * 1.06, headR * 0.04], null, [1.0, 1.18, 0.85]);
      addOutlined(g, curl, mat, outlineT, createNormalOutlineMesh, [-headR * 0.52, -headR * 1.56, -headR * 0.36], null, [1.15, 0.95, 0.90]);
      addOutlined(g, curl, mat, outlineT, createNormalOutlineMesh, [ headR * 0.52, -headR * 1.56, -headR * 0.36], null, [1.15, 0.95, 0.90]);
    }
  } else if (style === 'curly_afro') {
    // Rich 14-puff sculpted cloud-curl afro matching the cafeteria-kid reference (brows 100% clear!)
    const dome = createHairlineDomeGeometry(headR, {
      frontTheta: 0.78, sideTheta: 1.24, backTheta: 1.66,
      waveAmp: 0.08, waveFreq: 6.0, partDepth: 0.0, thickness: 1.08,
    });
    addOutlined(g, dome, mat, outlineT, createNormalOutlineMesh);

    const puffs = [
      // Top crown volume
      [ 0.00,  1.16,  0.02, 0.48],
      [-0.46,  1.06,  0.14, 0.42],
      [ 0.46,  1.06,  0.14, 0.42],
      // Scalloped front hairline curls sitting cleanly ABOVE eyebrows
      [-0.68,  0.76,  0.42, 0.34],
      [-0.28,  0.86,  0.56, 0.33],
      [ 0.24,  0.88,  0.56, 0.35],
      [ 0.68,  0.76,  0.42, 0.34],
      // Wide fluffy sides
      [-0.98,  0.44,  0.06, 0.38],
      [ 0.98,  0.44,  0.06, 0.38],
      [-0.86,  0.78, -0.24, 0.40],
      [ 0.86,  0.78, -0.24, 0.40],
      // Full back volume
      [ 0.00,  0.94, -0.62, 0.48],
      [-0.56,  0.56, -0.70, 0.42],
      [ 0.56,  0.56, -0.70, 0.42],
    ];
    for (const [px, py, pz, pr] of puffs) {
      const puff = new THREE.SphereGeometry(headR * pr, 16, 12);
      addOutlined(g, puff, mat, outlineT, createNormalOutlineMesh, [headR * px, headR * py, headR * pz]);
    }
  } else if (style === 'elder_side_tufts') {
    // Classic grandpa fluffy side-ear tufts (matching references 1000326809 & 1000326807)
    const tuftSpecs = [
      // Left 3-petal fluffy wing
      { side: -1, y: 0.22, z: -0.04, len: 0.52, rad: 0.16, rz:  1.15 },
      { side: -1, y: 0.06, z: -0.08, len: 0.48, rad: 0.15, rz:  1.52 },
      { side: -1, y: -0.10, z: -0.06, len: 0.38, rad: 0.13, rz: 1.88 },
      // Right 3-petal fluffy wing
      { side:  1, y: 0.22, z: -0.04, len: 0.52, rad: 0.16, rz: -1.15 },
      { side:  1, y: 0.06, z: -0.08, len: 0.48, rad: 0.15, rz: -1.52 },
      { side:  1, y: -0.10, z: -0.06, len: 0.38, rad: 0.13, rz: -1.88 },
    ];
    for (const s of tuftSpecs) {
      const geom = createSweptLockGeometry(headR * s.len, headR * s.rad, s.side * headR * 0.06, headR * 0.06, -headR * 0.04);
      addOutlined(g, geom, mat, outlineT, createNormalOutlineMesh, [s.side * headR * 0.88, headR * s.y, headR * s.z], [0, 0, s.rz]);
    }
    // Soft back horseshoe rim wrapping behind head
    const backRim = new THREE.TorusGeometry(headR * 0.92, headR * 0.15, 10, 22, Math.PI * 0.96);
    addOutlined(g, backRim, mat, outlineT, createNormalOutlineMesh, [0, headR * 0.02, -headR * 0.14], [Math.PI * 0.48, 0, Math.PI * 0.02]);
  } else if (style === 'buzz_cut') {
    // Tightly cropped textured hairline cap (bodyguard reference)
    const dome = createHairlineDomeGeometry(headR, {
      frontTheta: 0.72, sideTheta: 1.18, backTheta: 1.56,
      waveAmp: 0.015, waveFreq: 3.0, partDepth: 0.0, thickness: 1.032,
    });
    addOutlined(g, dome, mat, outlineT * 0.85, createNormalOutlineMesh);
  } else if (style === 'slick_mayor') {
    // Sleek receding executive hairline swept cleanly back (mayor reference)
    const dome = createHairlineDomeGeometry(headR, {
      frontTheta: 0.68, sideTheta: 1.38, backTheta: 1.78,
      waveAmp: 0.025, waveFreq: 2.0, partAngle: -0.45, partDepth: 0.14, thickness: 1.055,
    });
    addOutlined(g, dome, mat, outlineT, createNormalOutlineMesh);
  } else if (style === 'swept_bun') {
    const dome = createHairlineDomeGeometry(headR, {
      frontTheta: 0.78, sideTheta: 1.38, backTheta: 1.76,
      waveAmp: 0.04, waveFreq: 4.0, partAngle: 0.0, partDepth: 0.08, thickness: 1.062,
    });
    addOutlined(g, dome, mat, outlineT, createNormalOutlineMesh);
    const bun = new THREE.SphereGeometry(headR * 0.44, 18, 14);
    addOutlined(g, bun, mat, outlineT, createNormalOutlineMesh, [0, headR * 1.06, -headR * 0.34]);
    const tie = new THREE.TorusGeometry(headR * 0.28, headR * 0.065, 10, 20);
    const tieMat = createHairToonMaterial(hairSpec.accessoryColor || '#2C8C8C', 'strands');
    addOutlined(g, tie, tieMat, outlineT * 0.75, createNormalOutlineMesh, [0, headR * 0.96, -headR * 0.24], [Math.PI * 0.38, 0, 0]);
  } else if (style === 'bob_cut') {
    const dome = createHairlineDomeGeometry(headR, {
      frontTheta: 0.80, sideTheta: 1.54, backTheta: 1.88,
      waveAmp: 0.05, waveFreq: 5.0, partAngle: 0.26, partDepth: 0.12, thickness: 1.072,
    });
    addOutlined(g, dome, mat, outlineT, createNormalOutlineMesh);
    const curtain = new THREE.CylinderGeometry(headR * 1.02, headR * 1.14, headR * 1.12, 22, 1, false, Math.PI * 0.56, Math.PI * 0.88);
    addOutlined(g, curtain, mat, outlineT, createNormalOutlineMesh, [0, -headR * 0.22, -headR * 0.08]);
  } else if (style === 'ponytail') {
    const dome = createHairlineDomeGeometry(headR, {
      frontTheta: 0.78, sideTheta: 1.42, backTheta: 1.80,
      waveAmp: 0.04, waveFreq: 4.0, partAngle: 0.30, partDepth: 0.14, thickness: 1.068,
    });
    addOutlined(g, dome, mat, outlineT, createNormalOutlineMesh);
    const tie = new THREE.TorusGeometry(headR * 0.22, headR * 0.07, 10, 18);
    addOutlined(g, tie, createHairToonMaterial(hairSpec.accessoryColor || '#E85B7A', 'strands'), outlineT * 0.75, createNormalOutlineMesh, [0, headR * 0.52, -headR * 1.02], [0.4, 0, 0]);
    const tail = createSweptLockGeometry(headR * 1.35, headR * 0.28, 0, -headR * 0.20, -headR * 0.34);
    addOutlined(g, tail, mat, outlineT, createNormalOutlineMesh, [0, headR * 0.44, -headR * 1.06], [2.45, 0, 0]);
  } else if (style === 'spiky_short') {
    const dome = createHairlineDomeGeometry(headR, {
      frontTheta: 0.80, sideTheta: 1.34, backTheta: 1.72,
      waveAmp: 0.06, waveFreq: 6.0, partDepth: 0.0, thickness: 1.065,
    });
    addOutlined(g, dome, mat, outlineT, createNormalOutlineMesh);
    const spikes = [
      [-0.42, 0.90, 0.30,  0.42, 0.50, 0.16],
      [-0.14, 1.00, 0.34,  0.12, 0.58, 0.18],
      [ 0.18, 0.98, 0.32, -0.18, 0.56, 0.17],
      [ 0.48, 0.88, 0.24, -0.48, 0.48, 0.15],
      [ 0.00, 0.96, -0.16, 0.05, 0.52, 0.17],
    ];
    for (const [sx, sy, sz, rz, len, rad] of spikes) {
      const tuft = createSweptLockGeometry(headR * len, headR * rad, -rz * headR * 0.18, 0, headR * 0.06);
      addOutlined(g, tuft, mat, outlineT, createNormalOutlineMesh, [headR * sx, headR * sy, headR * sz], [0.16, 0, rz]);
    }
  } else {
    // 'parted_dome' clean sculpted male hair (high brow-safe wave)
    const dome = createHairlineDomeGeometry(headR, {
      frontTheta: 0.78, sideTheta: 1.38, backTheta: 1.76,
      waveAmp: 0.045, waveFreq: 3.0, partAngle: 0.32, partDepth: 0.15, thickness: 1.068,
    });
    addOutlined(g, dome, mat, outlineT, createNormalOutlineMesh);
    const swoop = createSweptLockGeometry(headR * 0.54, headR * 0.16, headR * 0.26, -headR * 0.05, headR * 0.12);
    addOutlined(g, swoop, mat, outlineT, createNormalOutlineMesh, [-headR * 0.22, headR * 0.94, headR * 0.44], [0.30, 0, -1.78]);
  }

  // Optional hair accessory (sculpted bow or headband)
  if (hairSpec.accessory === 'headband') {
    const band = new THREE.TorusGeometry(headR * 1.085, headR * 0.065, 10, 28, Math.PI);
    addOutlined(g, band, createHairToonMaterial(hairSpec.accessoryColor || '#E85B7A', 'strands'), outlineT * 0.65, createNormalOutlineMesh, [0, headR * 0.16, headR * 0.14], [-0.28, 0, 0]);
  } else if (hairSpec.accessory === 'bow') {
    const bowMat = createHairToonMaterial(hairSpec.accessoryColor || '#F5C451', 'strands');
    const wing = new THREE.SphereGeometry(headR * 0.18, 14, 10);
    const knot = new THREE.SphereGeometry(headR * 0.10, 12, 10);
    addOutlined(g, wing, bowMat, outlineT * 0.7, createNormalOutlineMesh, [headR * 0.44, headR * 0.96, headR * 0.34], [0, 0, 0.35], [1.25, 0.75, 0.65]);
    addOutlined(g, wing, bowMat, outlineT * 0.7, createNormalOutlineMesh, [headR * 0.72, headR * 0.86, headR * 0.34], [0, 0, -0.45], [1.25, 0.75, 0.65]);
    addOutlined(g, knot, bowMat, outlineT * 0.65, createNormalOutlineMesh, [headR * 0.58, headR * 0.91, headR * 0.39]);
  }

  return g;
}

// Diagonal comic glare texture for bodyguard sunglasses (matches 1000326811.png)
function getSunglassLensTexture() {
  if (sunglassLensTexCache) return sunglassLensTexCache;
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 256;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#251F33';
  ctx.fillRect(0, 0, 256, 256);

  ctx.strokeStyle = 'rgba(220, 232, 255, 0.42)';
  ctx.lineWidth = 28;
  ctx.beginPath();
  ctx.moveTo(42, 256);
  ctx.lineTo(192, 0);
  ctx.stroke();

  ctx.lineWidth = 14;
  ctx.beginPath();
  ctx.moveTo(116, 256);
  ctx.lineTo(246, 28);
  ctx.stroke();

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  sunglassLensTexCache = tex;
  return tex;
}

// Build hollow rounded-rectangle 3D tube loop (fixes the old solid BoxGeometry bug!)
function createRoundedRectFrameGeometry(halfW, halfH, cornerR, tubeR) {
  const pts = [];
  const segsPerCorner = 5;
  const corners = [
    [ halfW - cornerR,  halfH - cornerR, 0, Math.PI * 0.5],
    [-halfW + cornerR,  halfH - cornerR, Math.PI * 0.5, Math.PI],
    [-halfW + cornerR, -halfH + cornerR, Math.PI, Math.PI * 1.5],
    [ halfW - cornerR, -halfH + cornerR, Math.PI * 1.5, Math.PI * 2],
  ];
  for (const [cx, cy, a0, a1] of corners) {
    for (let k = 0; k <= segsPerCorner; k++) {
      const a = THREE.MathUtils.lerp(a0, a1, k / segsPerCorner);
      pts.push(new THREE.Vector3(cx + Math.cos(a) * cornerR, cy + Math.sin(a) * cornerR, 0));
    }
  }
  const curve = new THREE.CatmullRomCurve3(pts, true);
  return new THREE.TubeGeometry(curve, 40, tubeR, 10, true);
}

// Fitted Glasses & Sunglasses aligned mathematically to FACE_CALIBRATION eye centers + temple arms
export function buildFittedGlassesV2(type, headR, createNormalOutlineMesh, frameHex = null) {
  const g = new THREE.Group();
  g.name = `fitted_glasses_v2_${type}`;
  if (!type) return g;

  const isSun = type === 'sunglasses';
  const isSquare = type === 'square';
  const rimCol = frameHex || (type === 'round' ? '#5A3A28' : LOCKED_INK);
  const rimMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(rimCol), toneMapped: false });
  const inkMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(LOCKED_INK), toneMapped: false });

  const eyeX = headR * 0.415;
  const eyeY = -headR * 0.015;
  const eyeZ = headR * 1.045;
  const tubeR = headR * (isSun ? 0.044 : 0.036);
  const lensR = headR * 0.30; // Generously clears scale-1.32 glossy eyes with breathing room

  for (const side of [-1, 1]) {
    const lensGroup = new THREE.Group();
    lensGroup.position.set(side * eyeX, eyeY, eyeZ);
    lensGroup.rotation.y = side * 0.14;

    if (isSquare || isSun) {
      const hw = headR * (isSun ? 0.31 : 0.29);
      const hh = headR * (isSun ? 0.23 : 0.22);
      const cr = headR * (isSun ? 0.095 : 0.065);
      const frameGeom = createRoundedRectFrameGeometry(hw, hh, cr, tubeR);
      lensGroup.add(new THREE.Mesh(frameGeom, rimMat));
      if (rimCol !== LOCKED_INK && createNormalOutlineMesh) {
        lensGroup.add(createNormalOutlineMesh(frameGeom, headR * 0.012, LOCKED_INK));
      }

      if (isSun) {
        const shape = new THREE.Shape();
        shape.moveTo(-hw + cr, -hh);
        shape.lineTo(hw - cr, -hh);
        shape.quadraticCurveTo(hw, -hh, hw, -hh + cr);
        shape.lineTo(hw, hh - cr);
        shape.quadraticCurveTo(hw, hh, hw - cr, hh);
        shape.lineTo(-hw + cr, hh);
        shape.quadraticCurveTo(-hw, hh, -hw, hh - cr);
        shape.lineTo(-hw, -hh + cr);
        shape.quadraticCurveTo(-hw, -hh, -hw + cr, -hh);
        const lensGeom = new THREE.ShapeGeometry(shape);
        // Normalize UVs 0..1 across lens
        const pos = lensGeom.attributes.position;
        const uvs = [];
        for (let i = 0; i < pos.count; i++) {
          uvs.push((pos.getX(i) + hw) / (2 * hw), (pos.getY(i) + hh) / (2 * hh));
        }
        lensGeom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
        const sunMat = new THREE.MeshBasicMaterial({ map: getSunglassLensTexture(), toneMapped: false });
        const lensMesh = new THREE.Mesh(lensGeom, sunMat);
        lensMesh.position.z = -headR * 0.005;
        lensGroup.add(lensMesh);
      } else {
        const clearGeom = new THREE.PlaneGeometry(hw * 1.9, hh * 1.9);
        const clearMat = new THREE.MeshBasicMaterial({
          color: '#E6F5FF', transparent: true, opacity: 0.14, depthWrite: false, toneMapped: false,
        });
        lensGroup.add(new THREE.Mesh(clearGeom, clearMat));
      }
    } else {
      // Classic bold round spectacles (Grandpa reference style — 100% clear eyes!)
      const rimGeom = new THREE.TorusGeometry(lensR, tubeR, 12, 32);
      lensGroup.add(new THREE.Mesh(rimGeom, rimMat));
      if (rimCol !== LOCKED_INK && createNormalOutlineMesh) {
        lensGroup.add(createNormalOutlineMesh(rimGeom, headR * 0.014, LOCKED_INK));
      }
      const clearGeom = new THREE.CircleGeometry(lensR * 0.94, 24);
      const clearMat = new THREE.MeshBasicMaterial({
        color: '#EAF6FF', transparent: true, opacity: 0.11, depthWrite: false, toneMapped: false,
      });
      lensGroup.add(new THREE.Mesh(clearGeom, clearMat));
    }

    g.add(lensGroup);

    // Sleek temple arm hugging the side of the head cleanly
    const outerX = side * (eyeX + (isSquare || isSun ? headR * 0.29 : lensR) * 0.98);
    const armCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(outerX, eyeY + headR * 0.03, eyeZ - headR * 0.04),
      new THREE.Vector3(side * headR * 1.055, eyeY + headR * 0.05, headR * 0.44),
      new THREE.Vector3(side * headR * 1.035, eyeY + headR * 0.02, -headR * 0.12),
    ]);
    const armGeom = new THREE.TubeGeometry(armCurve, 16, headR * 0.024, 8, false);
    g.add(new THREE.Mesh(armGeom, inkMat));
  }

  // Curved nose bridge cleanly spanning the gap between lenses
  const bridgeCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-headR * 0.125, eyeY + headR * 0.02, eyeZ + headR * 0.02),
    new THREE.Vector3(0, eyeY + headR * 0.065, eyeZ + headR * 0.05),
    new THREE.Vector3( headR * 0.125, eyeY + headR * 0.02, eyeZ + headR * 0.02),
  ]);
  const bridgeGeom = new THREE.TubeGeometry(bridgeCurve, 12, tubeR * 0.85, 8, false);
  g.add(new THREE.Mesh(bridgeGeom, rimMat));

  return g;
}

// 3D Sculpted Facial Props (Plump Handlebar Mustache, Chunky Elder Bushy Brows, Security Earpiece)
export function buildFacialPropsV2(faceDetails, headR, hairColor, createNormalOutlineMesh) {
  const g = new THREE.Group();
  g.name = 'facial_props_v2';
  if (!faceDetails) return g;

  const propColor = faceDetails.propColor || hairColor || '#D5D8E2';
  const mat = createHairToonMaterial(propColor, 'elder');
  const outlineT = headR * 0.026;

  if (faceDetails.mustache3D || faceDetails.facialHair === 'handlebar') {
    // Plump sweeping Mayor handlebar mustache (matching 1000326811.png)
    for (const side of [-1, 1]) {
      const wing = createSweptLockGeometry(
        headR * 0.44, headR * 0.14,
        side * headR * 0.06, headR * 0.18, -headR * 0.12
      );
      addOutlined(
        g, wing, mat, outlineT, createNormalOutlineMesh,
        [side * headR * 0.04, -headR * 0.30, headR * 0.99],
        [0.08, side * 0.24, -side * 1.48]
      );
    }
  }

  if (faceDetails.bushyBrows) {
    // Chunky outlined grandpa eyebrows (matching 1000326809.png & 1000326807.png)
    for (const side of [-1, 1]) {
      const brow = createSweptLockGeometry(
        headR * 0.42, headR * 0.135,
        -side * headR * 0.04, headR * 0.06, -headR * 0.10
      );
      addOutlined(
        g, brow, mat, outlineT, createNormalOutlineMesh,
        [side * headR * 0.18, headR * 0.44, headR * 0.93],
        [-0.22, side * 0.28, -side * 1.24]
      );
    }
  }

  if (faceDetails.earpiece) {
    // Bodyguard security earpiece bud + coiled wire
    const budMat = new THREE.MeshBasicMaterial({ color: LOCKED_INK, toneMapped: false });
    const bud = new THREE.SphereGeometry(headR * 0.075, 12, 10);
    const budMesh = new THREE.Mesh(bud, budMat);
    budMesh.position.set(headR * 1.01, -headR * 0.08, -headR * 0.06);
    g.add(budMesh);

    const wire = new THREE.CatmullRomCurve3([
      new THREE.Vector3(headR * 1.01, -headR * 0.08, -headR * 0.06),
      new THREE.Vector3(headR * 0.92, -headR * 0.48, -headR * 0.14),
      new THREE.Vector3(headR * 0.62, -headR * 0.94, -headR * 0.10),
    ]);
    g.add(new THREE.Mesh(new THREE.TubeGeometry(wire, 16, headR * 0.018, 6, false), budMat));
  }

  return g;
}
