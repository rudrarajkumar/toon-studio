import * as THREE from 'three';

const _matCache = new Map();
let _toonGradientMap = null;
let _outlineMat = null;
let _contactShadowMat = null;
let _logoMatPromise = null;
const _flareTexCache = {};

export const INK_HEX = '#1B1530';

export function getToonGradientMap() {
  if (_toonGradientMap) return _toonGradientMap;
  const data = new Uint8Array([0, 0, 0, 0, 0, 255, 255, 255]);
  const tex = new THREE.DataTexture(data, 8, 1, THREE.RedFormat, THREE.UnsignedByteType);
  tex.minFilter = THREE.NearestFilter;
  tex.magFilter = THREE.NearestFilter;
  tex.generateMipmaps = false;
  tex.unpackAlignment = 1;
  tex.needsUpdate = true;
  _toonGradientMap = tex;
  return tex;
}

export function getOutlineMaterial(colorHex = INK_HEX) {
  if (colorHex === INK_HEX && _outlineMat) return _outlineMat;
  const mat = new THREE.MeshBasicMaterial({
    color: new THREE.Color(colorHex),
    side: THREE.BackSide,
  });
  if (colorHex === INK_HEX) _outlineMat = mat;
  return mat;
}

export function makeToonMat(colorHex, opts = {}) {
  const { side = THREE.FrontSide, emissiveHex = null, emissiveIntensity = 0.0, keySuffix = '' } = opts;
  const key = `toon_${colorHex}_${side}_${emissiveHex || ''}_${emissiveIntensity}_${keySuffix}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const cfg = {
    color: new THREE.Color(colorHex),
    gradientMap: getToonGradientMap(),
    side,
  };
  if (emissiveHex && emissiveIntensity > 0) {
    cfg.emissive = new THREE.Color(emissiveHex);
    cfg.emissiveIntensity = emissiveIntensity;
  }
  const mat = new THREE.MeshToonMaterial(cfg);
  _matCache.set(key, mat);
  return mat;
}

/**
 * Procedural 3D Sculpted-Clay Strand Hair Material (512x512):
 * Matches ZBrush/Blender sculpted clay locks: crisp V-grooves between plump rounded ridges,
 * fine longitudinal combed micro-strands, cavity AO darkening inside valleys, root occlusion,
 * and silky anisotropic-like sheen (MeshPhysicalMaterial) so dark obsidian hair shows every wave.
 */
export function makeHairToonMat(colorHex = '#1F1D26') {
  const key = `hair_clay_v2_${colorHex}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const W = 512;
  const H = 512;
  const heights = new Float32Array(W * H);
  const aoMap = new Float32Array(W * H);

  for (let y = 0; y < H; y++) {
    const v = y / (H - 1); // 0 = root -> 1 = tip
    // Gentle organic S-wave bundling along lock length
    const drift = Math.sin(v * Math.PI * 1.6 + 0.3) * 0.08 + Math.sin(v * Math.PI * 3.2 - 0.6) * 0.025;
    const tipSoft = 1.0 - 0.18 * (v ** 3.0);
    const rootAO = 0.78 + 0.22 * Math.min(1.0, v / 0.16);

    for (let x = 0; x < W; x++) {
      const u = x / W;
      // One plump sculpted rounded clay lock per ribbon + soft combed fine strand grooves (matches ZBrush reference!)
      const lockBody = Math.pow(Math.sin(Math.min(1.0, Math.max(0.0, u)) * Math.PI), 0.34);
      const sub1 = Math.pow(Math.abs(Math.sin((u * 3.0 + drift * 0.25) * Math.PI)), 0.56);
      const sub2 = Math.pow(Math.abs(Math.sin((u * 7.0 - drift * 0.18 + 0.22) * Math.PI)), 0.68);
      const micro = 0.5 + 0.5 * Math.sin((u * 16.0 + drift * 0.4) * Math.PI * 2.0);

      const h = lockBody * (0.48 + 0.30 * sub1 + 0.15 * sub2 + 0.07 * micro) * tipSoft;
      heights[y * W + x] = h;

      // Crisp dark separation right at the lock's outer beveled edge + gentle valleys between sub-strands
      const innerGroove = 0.72 + 0.28 * (sub1 * 0.6 + sub2 * 0.4);
      const edgeAO = 0.56 + 0.44 * Math.pow(Math.sin(Math.min(1.0, Math.max(0.0, u)) * Math.PI), 0.28);
      aoMap[y * W + x] = Math.min(1.0, innerGroove * edgeAO * rootAO);
    }
  }

  // Pack smooth velvety tangent-space normalMap
  const nCanvas = document.createElement('canvas');
  nCanvas.width = W;
  nCanvas.height = H;
  const nCtx = nCanvas.getContext('2d');
  const nImg = nCtx.createImageData(W, H);
  const strength = 3.2;

  for (let y = 0; y < H; y++) {
    const yU = Math.max(0, y - 1);
    const yD = Math.min(H - 1, y + 1);
    for (let x = 0; x < W; x++) {
      const xL = Math.max(0, x - 1);
      const xR = Math.min(W - 1, x + 1);
      const dx = (heights[y * W + xR] - heights[y * W + xL]) * strength;
      const dy = (heights[yD * W + x] - heights[yU * W + x]) * strength * 0.35;
      const nx = -dx;
      const ny = dy;
      const nz = 1.0;
      const len = Math.hypot(nx, ny, nz) || 1.0;
      const i = (y * W + x) * 4;
      nImg.data[i] = Math.round(((nx / len) * 0.5 + 0.5) * 255);
      nImg.data[i + 1] = Math.round(((ny / len) * 0.5 + 0.5) * 255);
      nImg.data[i + 2] = Math.round(((nz / len) * 0.5 + 0.5) * 255);
      nImg.data[i + 3] = 255;
    }
  }
  nCtx.putImageData(nImg, 0, 0);
  const normalTex = new THREE.CanvasTexture(nCanvas);
  normalTex.wrapS = THREE.ClampToEdgeWrapping;
  normalTex.wrapT = THREE.ClampToEdgeWrapping;
  normalTex.anisotropy = 4;

  // Baked cavity-AO + sheen-lifted albedo (keeps very dark hair sculpted instead of crushed pure black)
  const baseCol = new THREE.Color(colorHex);
  const srgb = { r: 0, g: 0, b: 0 };
  baseCol.getRGB(srgb, THREE.SRGBColorSpace);
  const lum = 0.2126 * srgb.r + 0.7152 * srgb.g + 0.0722 * srgb.b;
  const darkBoost = Math.max(0, Math.min(1, (0.30 - lum) / 0.25));

  const cCanvas = document.createElement('canvas');
  cCanvas.width = W;
  cCanvas.height = H;
  const cCtx = cCanvas.getContext('2d');
  const cImg = cCtx.createImageData(W, H);

  for (let y = 0; y < H; y++) {
    const v = y / (H - 1);
    const tipLift = 1.0 + 0.05 * Math.sin(v * Math.PI);
    for (let x = 0; x < W; x++) {
      const h = heights[y * W + x];
      const ao = aoMap[y * W + x];
      const crest = Math.pow(h, 1.45);
      const liftR = darkBoost * (0.042 + crest * 0.145);
      const liftG = darkBoost * (0.040 + crest * 0.140);
      const liftB = darkBoost * (0.055 + crest * 0.172);
      const shade = ao * tipLift;

      const rr = Math.min(1.0, Math.max(0.0, srgb.r * shade + liftR));
      const gg = Math.min(1.0, Math.max(0.0, srgb.g * shade + liftG));
      const bb = Math.min(1.0, Math.max(0.0, srgb.b * shade + liftB));

      const i = (y * W + x) * 4;
      cImg.data[i] = Math.round(rr * 255);
      cImg.data[i + 1] = Math.round(gg * 255);
      cImg.data[i + 2] = Math.round(bb * 255);
      cImg.data[i + 3] = 255;
    }
  }
  cCtx.putImageData(cImg, 0, 0);
  const colorTex = new THREE.CanvasTexture(cCanvas);
  colorTex.colorSpace = THREE.SRGBColorSpace;
  colorTex.wrapS = THREE.ClampToEdgeWrapping;
  colorTex.wrapT = THREE.ClampToEdgeWrapping;
  colorTex.anisotropy = 4;

  const rCanvas = document.createElement('canvas');
  rCanvas.width = W;
  rCanvas.height = H;
  const rCtx = rCanvas.getContext('2d');
  const rImg = rCtx.createImageData(W, H);
  for (let i = 0; i < W * H; i++) {
    const h = heights[i];
    const rough = Math.round((0.70 - h * 0.36) * 255);
    const p = i * 4;
    rImg.data[p] = rough;
    rImg.data[p + 1] = rough;
    rImg.data[p + 2] = rough;
    rImg.data[p + 3] = 255;
  }
  rCtx.putImageData(rImg, 0, 0);
  const roughTex = new THREE.CanvasTexture(rCanvas);
  roughTex.wrapS = THREE.ClampToEdgeWrapping;
  roughTex.wrapT = THREE.ClampToEdgeWrapping;
  roughTex.anisotropy = 4;

  const sheenColor = new THREE.Color().setRGB(
    Math.min(1, srgb.r * 0.85 + 0.28),
    Math.min(1, srgb.g * 0.85 + 0.25),
    Math.min(1, srgb.b * 0.85 + 0.28),
    THREE.SRGBColorSpace,
  );

  const mat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color('#FFFFFF'),
    map: colorTex,
    normalMap: normalTex,
    normalScale: new THREE.Vector2(1.05, 0.72),
    roughness: 1.0,
    roughnessMap: roughTex,
    metalness: 0.03,
    sheen: 0.72,
    sheenRoughness: 0.34,
    sheenColor,
    clearcoat: 0.14,
    clearcoatRoughness: 0.40,
  });
  _matCache.set(key, mat);
  return mat;
}

/**
 * Warm honey-oak wooden plank flooring for furnished interior rooms.
 */
export function makeWoodFloorMat(repeatX = 3, repeatY = 3) {
  const key = `wood_floor_${repeatX}_${repeatY}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const W = 512;
  const H = 512;
  const c = document.createElement('canvas');
  c.width = W;
  c.height = H;
  const ctx = c.getContext('2d');

  ctx.fillStyle = '#9C6F47';
  ctx.fillRect(0, 0, W, H);

  const planks = 8;
  const pH = H / planks;
  const shades = ['#C99768', '#BE8B5C', '#CE9D6E', '#B68355', '#C69262'];
  for (let r = 0; r < planks; r++) {
    const y = r * pH;
    const splitX = ((r * 173 + 90) % (W - 120)) + 60;
    ctx.fillStyle = shades[r % shades.length];
    ctx.fillRect(0, y + 2, splitX - 2, pH - 4);
    ctx.fillStyle = shades[(r + 2) % shades.length];
    ctx.fillRect(splitX + 2, y + 2, W - splitX - 2, pH - 4);
    ctx.strokeStyle = 'rgba(72, 42, 20, 0.14)';
    ctx.lineWidth = 2;
    for (let g = 1; g <= 3; g++) {
      ctx.beginPath();
      ctx.moveTo(0, y + (pH * g) / 4);
      ctx.lineTo(W, y + (pH * g) / 4 + ((r % 2 === 0) ? 2 : -2));
      ctx.stroke();
    }
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeatX, repeatY);

  const mat = new THREE.MeshToonMaterial({
    map: tex,
    gradientMap: getToonGradientMap(),
  });
  _matCache.set(key, mat);
  return mat;
}

/**
 * Warm painted interior plaster wall with subtle texture grain.
 */
export function makePlasterWallMat(baseHex = '#E6D4BC') {
  const key = `plaster_${baseHex}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const S = 256;
  const c = document.createElement('canvas');
  c.width = S;
  c.height = S;
  const ctx = c.getContext('2d');
  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, S, S);
  for (let i = 0; i < 420; i++) {
    const x = (i * 73) % S;
    const y = (i * 137) % S;
    ctx.fillStyle = i % 2 === 0 ? 'rgba(255,250,240,0.06)' : 'rgba(90,70,50,0.04)';
    ctx.fillRect(x, y, 10, 6);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(2, 2);

  const mat = new THREE.MeshToonMaterial({
    map: tex,
    gradientMap: getToonGradientMap(),
  });
  _matCache.set(key, mat);
  return mat;
}

/**
 * Cozy woven cream/terracotta geometric area rug texture for interior rooms.
 */
export function makeRugMat() {
  const key = 'woven_rug_v1';
  if (_matCache.has(key)) return _matCache.get(key);

  const W = 512;
  const H = 384;
  const c = document.createElement('canvas');
  c.width = W;
  c.height = H;
  const ctx = c.getContext('2d');

  // Warm woven cream base
  ctx.fillStyle = '#E8D8C3';
  ctx.fillRect(0, 0, W, H);

  // Subtle horizontal weave lines
  ctx.strokeStyle = 'rgba(130, 96, 68, 0.14)';
  ctx.lineWidth = 2;
  for (let y = 6; y < H; y += 8) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(W, y);
    ctx.stroke();
  }

  // Outer terracotta border & inner muted teal accent stripe
  ctx.strokeStyle = '#B86A4B';
  ctx.lineWidth = 24;
  ctx.strokeRect(20, 20, W - 40, H - 40);
  ctx.strokeStyle = '#5B8082';
  ctx.lineWidth = 6;
  ctx.strokeRect(46, 46, W - 92, H - 92);

  // Center woven diamond motifs
  ctx.strokeStyle = '#B86A4B';
  ctx.lineWidth = 5;
  for (const cx of [W * 0.28, W * 0.5, W * 0.72]) {
    ctx.beginPath();
    ctx.moveTo(cx, H * 0.34);
    ctx.lineTo(cx + 42, H * 0.5);
    ctx.lineTo(cx, H * 0.66);
    ctx.lineTo(cx - 42, H * 0.5);
    ctx.closePath();
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;

  const mat = new THREE.MeshToonMaterial({
    map: tex,
    gradientMap: getToonGradientMap(),
  });
  _matCache.set(key, mat);
  return mat;
}

/**
 * HDR glowing material for lamps, bulbs & sunlit window panes (triggers calibrated bloom cleanly).
 */
export function makeGlowMat(colorHex = '#FFE4A0', intensity = 1.9) {
  const key = `glow_${colorHex}_${intensity}`;
  if (_matCache.has(key)) return _matCache.get(key);
  const col = new THREE.Color(colorHex).multiplyScalar(intensity);
  const mat = new THREE.MeshBasicMaterial({ color: col });
  _matCache.set(key, mat);
  return mat;
}

/**
 * Omnipresent realistic warm golden-afternoon GLSL sky.
 */
export function makeRealisticSkyDome(opts = {}) {
  const {
    sunDir = [0.34, 0.30, -0.89],
    cloudCoverage = 0.50,
    timeOffset = 12.0,
  } = opts;

  const uniforms = {
    uSunDir: { value: new THREE.Vector3(...sunDir).normalize() },
    uTime: { value: timeOffset },
    uCoverage: { value: cloudCoverage },
  };

  const mat = new THREE.ShaderMaterial({
    uniforms,
    side: THREE.BackSide,
    depthTest: true,
    depthWrite: false,
    depthFunc: THREE.LessEqualDepth,
    fog: false,
    vertexShader: `
      varying vec3 vDir;
      void main() {
        vDir = normalize(position);
        vec3 viewDir = (viewMatrix * vec4(position, 0.0)).xyz;
        vec4 clipPos = projectionMatrix * vec4(viewDir, 1.0);
        gl_Position = vec4(clipPos.xy, clipPos.w * 0.999995, clipPos.w);
      }
    `,
    fragmentShader: `
      precision highp float;
      uniform vec3 uSunDir;
      uniform float uTime;
      uniform float uCoverage;
      varying vec3 vDir;

      float hash21(vec2 p) {
        p = fract(p * vec2(123.34, 456.21));
        p += dot(p, p + 45.32);
        return fract(p.x * p.y);
      }

      float noise2D(vec2 p) {
        vec2 i = floor(p);
        vec2 f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        float a = hash21(i);
        float b = hash21(i + vec2(1.0, 0.0));
        float c = hash21(i + vec2(0.0, 1.0));
        float d = hash21(i + vec2(1.0, 1.0));
        return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
      }

      float fbm(vec2 p) {
        float v = 0.0;
        float amp = 0.5;
        mat2 rot = mat2(0.80, 0.60, -0.60, 0.80);
        for (int i = 0; i < 5; i++) {
          v += amp * noise2D(p);
          p = rot * p * 2.03 + vec2(17.1, 31.7);
          amp *= 0.5;
        }
        return v;
      }

      void main() {
        vec3 dir = normalize(vDir);
        vec3 sunDir = normalize(uSunDir);
        float y = clamp(dir.y, -1.0, 1.0);

        vec3 zenithCol  = vec3(0.22, 0.48, 0.80);
        vec3 midSkyCol  = vec3(0.56, 0.72, 0.88);
        vec3 horizonCol = vec3(0.97, 0.82, 0.64);
        vec3 groundCol  = vec3(0.86, 0.74, 0.62);

        float hT = pow(clamp(y, 0.0, 1.0), 0.48);
        vec3 sky = mix(horizonCol, midSkyCol, smoothstep(0.0, 0.42, hT));
        sky = mix(sky, zenithCol, smoothstep(0.28, 1.0, hT));
        if (y < 0.0) {
          sky = mix(horizonCol, groundCol, smoothstep(0.0, -0.25, y));
        }

        float sunDot = max(dot(dir, sunDir), 0.0);
        float warmHorizonBand = pow(sunDot, 2.5) * smoothstep(0.45, -0.02, y) * 0.28;
        sky += vec3(1.0, 0.66, 0.34) * warmHorizonBand;

        float mieWide = pow(sunDot, 6.0) * 0.22;
        float mieTight = pow(sunDot, 36.0) * 0.40;
        float sunDisk = smoothstep(0.9975, 0.9993, sunDot) * 1.15;
        vec3 sunAdd = vec3(1.0, 0.86, 0.58) * (mieWide + mieTight) + vec3(1.0, 0.94, 0.76) * sunDisk;
        sunAdd *= smoothstep(-0.04, 0.08, y);

        if (y > 0.008) {
          vec2 uv = dir.xz / (y + 0.16);
          vec2 drift = vec2(uTime * 0.015, uTime * 0.005);
          vec2 warp = vec2(
            fbm(uv * 0.36 + drift),
            fbm(uv * 0.36 + vec2(5.2, 1.3) + drift)
          );
          vec2 p = uv * 0.56 + warp * 0.42 + drift;
          float d = fbm(p);
          float thresh = mix(0.58, 0.38, uCoverage);
          float density = smoothstep(thresh, thresh + 0.30, d);

          float dSun = fbm(p + sunDir.xz * 0.16);
          float lit = clamp((d - dSun) * 2.8 + 0.56, 0.0, 1.0);
          vec3 cloudShadow = mix(vec3(0.76, 0.68, 0.72), vec3(0.82, 0.76, 0.78), clamp(y * 1.4, 0.0, 1.0));
          vec3 cloudLit = vec3(1.0, 0.93, 0.82) + vec3(0.14, 0.08, 0.02) * pow(sunDot, 3.0);
          vec3 cloudCol = mix(cloudShadow, cloudLit, lit);

          float horizonFade = smoothstep(0.008, 0.22, y);
          sky = mix(sky, cloudCol, density * horizonFade * 0.88);

          float cirrus = smoothstep(0.58, 0.86, fbm(uv * 1.18 - drift * 0.5 + vec2(11.4, 3.8)));
          sky = mix(sky, vec3(1.0, 0.94, 0.86), cirrus * horizonFade * 0.20);
        }

        vec3 linearSky = pow(clamp(sky, 0.0, 0.94), vec3(2.2)) + sunAdd * 0.72;
        gl_FragColor = vec4(linearSky, 1.0);
      }
    `,
  });

  const dome = new THREE.Mesh(new THREE.SphereGeometry(10, 24, 16), mat);
  dome.frustumCulled = false;
  dome.renderOrder = 999;
  dome.castShadow = false;
  dome.receiveShadow = false;
  dome.userData.noOutline = true;
  dome.userData.updateTime = (tSec) => {
    uniforms.uTime.value = timeOffset + tSec;
  };
  return dome;
}

export function createVolumetricSunShaft({
  length = 26,
  radiusTop = 1.6,
  radiusBot = 5.4,
  colorHex = '#FFD58A',
  opacity = 0.16,
} = {}) {
  const geom = new THREE.CylinderGeometry(radiusTop, radiusBot, length, 20, 1, true);
  geom.translate(0, -length * 0.5, 0);

  const mat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.FrontSide,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uColor: { value: new THREE.Color(colorHex) },
      uOpacity: { value: opacity },
    },
    vertexShader: `
      varying vec2 vUv;
      varying vec3 vNormalV;
      varying vec3 vViewPos;
      void main() {
        vUv = uv;
        vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
        vViewPos = -mvPos.xyz;
        vNormalV = normalize(normalMatrix * normal);
        gl_Position = projectionMatrix * mvPos;
      }
    `,
    fragmentShader: `
      precision highp float;
      uniform vec3 uColor;
      uniform float uOpacity;
      varying vec2 vUv;
      varying vec3 vNormalV;
      varying vec3 vViewPos;
      void main() {
        vec3 N = normalize(vNormalV);
        vec3 V = normalize(vViewPos);
        float fresnel = pow(max(dot(N, V), 0.0), 1.85);
        float along = smoothstep(0.0, 0.28, vUv.y) * smoothstep(1.0, 0.78, vUv.y);
        float streak = 0.82 + 0.18 * sin(vUv.x * 25.1327);
        float alpha = fresnel * along * streak * uOpacity;
        gl_FragColor = vec4(uColor * alpha, 1.0);
      }
    `,
  });

  const mesh = new THREE.Mesh(geom, mat);
  mesh.castShadow = false;
  mesh.receiveShadow = false;
  mesh.renderOrder = 20;
  mesh.userData.noOutline = true;
  return mesh;
}

export function createWindowBeamPrism({
  paneCenter,
  paneRight,
  paneUp,
  width,
  height,
  rayDir,
  length = 4.2,
  colorHex = '#FFD27D',
  opacity = 0.11,
}) {
  const hw = width * 0.5;
  const hh = height * 0.5;
  const dir = rayDir.clone().normalize();

  const c0 = [
    paneCenter.clone().addScaledVector(paneRight, -hw).addScaledVector(paneUp, -hh),
    paneCenter.clone().addScaledVector(paneRight,  hw).addScaledVector(paneUp, -hh),
    paneCenter.clone().addScaledVector(paneRight,  hw).addScaledVector(paneUp,  hh),
    paneCenter.clone().addScaledVector(paneRight, -hw).addScaledVector(paneUp,  hh),
  ];
  const spread = 1.05;
  const c1 = [
    paneCenter.clone().addScaledVector(paneRight, -hw * spread).addScaledVector(paneUp, -hh * spread).addScaledVector(dir, length),
    paneCenter.clone().addScaledVector(paneRight,  hw * spread).addScaledVector(paneUp, -hh * spread).addScaledVector(dir, length),
    paneCenter.clone().addScaledVector(paneRight,  hw * spread).addScaledVector(paneUp,  hh * spread).addScaledVector(dir, length),
    paneCenter.clone().addScaledVector(paneRight, -hw * spread).addScaledVector(paneUp,  hh * spread).addScaledVector(dir, length),
  ];

  const positions = [];
  const uvs = [];
  const indices = [];

  for (let i = 0; i < 4; i++) {
    const j = (i + 1) % 4;
    const base = positions.length / 3;
    const a = c0[i], b = c0[j], c = c1[j], d = c1[i];
    positions.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z, d.x, d.y, d.z);
    uvs.push(0, 0, 0, 1, 1, 1, 1, 0);
    indices.push(base, base + 1, base + 2, base, base + 2, base + 3);
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geom.setIndex(indices);
  geom.computeVertexNormals();

  const mat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uColor: { value: new THREE.Color(colorHex) },
      uOpacity: { value: opacity },
    },
    vertexShader: `
      varying vec2 vUv;
      varying vec3 vNormalV;
      varying vec3 vViewPos;
      varying vec3 vWorldPos;
      void main() {
        vUv = uv;
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        vec4 mvPos = viewMatrix * wp;
        vViewPos = -mvPos.xyz;
        vNormalV = normalize(normalMatrix * normal);
        gl_Position = projectionMatrix * mvPos;
      }
    `,
    fragmentShader: `
      precision highp float;
      uniform vec3 uColor;
      uniform float uOpacity;
      varying vec2 vUv;
      varying vec3 vNormalV;
      varying vec3 vViewPos;
      varying vec3 vWorldPos;
      void main() {
        vec3 N = normalize(vNormalV);
        vec3 V = normalize(vViewPos);
        float viewFade = smoothstep(0.06, 0.52, abs(dot(N, V)));
        float along = smoothstep(0.0, 0.08, vUv.x) * pow(1.0 - vUv.x, 1.30);
        float edge = pow(sin(clamp(vUv.y, 0.0, 1.0) * 3.14159265), 0.75);
        float dust = 0.88 + 0.12 * sin(vWorldPos.x * 11.0 + vWorldPos.y * 9.0 + vWorldPos.z * 7.0);
        float a = viewFade * along * edge * dust * uOpacity;
        gl_FragColor = vec4(uColor * a, 1.0);
      }
    `,
  });

  const mesh = new THREE.Mesh(geom, mat);
  mesh.castShadow = false;
  mesh.receiveShadow = false;
  mesh.renderOrder = 25;
  mesh.userData.noOutline = true;
  return mesh;
}

function getFlareTexture(kind) {
  if (_flareTexCache[kind]) return _flareTexCache[kind];
  const S = 256;
  const c = document.createElement('canvas');
  c.width = S;
  c.height = S;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, S, S);
  const cx = S * 0.5;
  const cy = S * 0.5;

  if (kind === 'starburst') {
    const g = ctx.createRadialGradient(cx, cy, 2, cx, cy, cx);
    g.addColorStop(0.0, 'rgba(255, 252, 232, 1.0)');
    g.addColorStop(0.18, 'rgba(255, 224, 150, 0.80)');
    g.addColorStop(0.48, 'rgba(255, 178, 92, 0.25)');
    g.addColorStop(1.0, 'rgba(255, 150, 60, 0.0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, S, S);
    ctx.save();
    ctx.translate(cx, cy);
    for (const [ang, len, thick, alpha] of [
      [0, cx * 0.98, 7, 0.62],
      [Math.PI * 0.5, cx * 0.72, 4, 0.34],
      [0.52, cx * 0.78, 3, 0.30],
      [-0.52, cx * 0.78, 3, 0.30],
    ]) {
      ctx.save();
      ctx.rotate(ang);
      const rg = ctx.createLinearGradient(-len, 0, len, 0);
      rg.addColorStop(0.0, 'rgba(255, 220, 140, 0.0)');
      rg.addColorStop(0.5, `rgba(255, 245, 210, ${alpha})`);
      rg.addColorStop(1.0, 'rgba(255, 220, 140, 0.0)');
      ctx.fillStyle = rg;
      ctx.fillRect(-len, -thick * 0.5, len * 2, thick);
      ctx.restore();
    }
    ctx.restore();
  } else if (kind === 'ring') {
    const g = ctx.createRadialGradient(cx, cy, cx * 0.58, cx, cy, cx * 0.95);
    g.addColorStop(0.0, 'rgba(255, 210, 130, 0.0)');
    g.addColorStop(0.55, 'rgba(255, 200, 120, 0.26)');
    g.addColorStop(0.82, 'rgba(255, 145, 95, 0.40)');
    g.addColorStop(1.0, 'rgba(255, 120, 80, 0.0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(cx, cy, cx * 0.96, 0, Math.PI * 2);
    ctx.fill();
  } else {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.beginPath();
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2 + 0.25;
      const px = Math.cos(a) * cx * 0.84;
      const py = Math.sin(a) * cx * 0.84;
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.closePath();
    const g = ctx.createRadialGradient(0, 0, 4, 0, 0, cx * 0.86);
    g.addColorStop(0.0, 'rgba(255, 232, 178, 0.34)');
    g.addColorStop(0.72, 'rgba(255, 192, 118, 0.20)');
    g.addColorStop(1.0, 'rgba(255, 165, 95, 0.0)');
    ctx.fillStyle = g;
    ctx.fill();
    ctx.restore();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  _flareTexCache[kind] = tex;
  return tex;
}

export function createSunLensFlareRig(sunDirectionVec3, intensityScale = 1.0) {
  const group = new THREE.Group();
  group.userData.noOutline = true;

  const specs = [
    { kind: 'starburst', t: 1.00, size: 0.40, color: '#FFF0C8', opacity: 0.62 * intensityScale },
    { kind: 'ring',      t: 0.62, size: 0.23, color: '#FFC884', opacity: 0.38 * intensityScale },
    { kind: 'hex',       t: 0.34, size: 0.13, color: '#FFD99B', opacity: 0.44 * intensityScale },
    { kind: 'hex',       t: -0.22, size: 0.17, color: '#FFB478', opacity: 0.34 * intensityScale },
    { kind: 'ring',      t: -0.58, size: 0.27, color: '#FF9F68', opacity: 0.28 * intensityScale },
    { kind: 'hex',       t: -0.88, size: 0.11, color: '#FFE2A8', opacity: 0.32 * intensityScale },
  ];

  const sprites = specs.map((sp) => {
    const mat = new THREE.SpriteMaterial({
      map: getFlareTexture(sp.kind),
      color: new THREE.Color(sp.color),
      transparent: true,
      opacity: sp.opacity,
      blending: THREE.AdditiveBlending,
      depthTest: false,
      depthWrite: false,
      fog: false,
    });
    const sprite = new THREE.Sprite(mat);
    sprite.renderOrder = 1005;
    sprite.frustumCulled = false;
    sprite.userData.noOutline = true;
    group.add(sprite);
    return { sprite, spec: sp };
  });

  const sunDir = sunDirectionVec3.clone().normalize();
  const _sunWorld = new THREE.Vector3();
  const _ndc = new THREE.Vector3();
  const _camForward = new THREE.Vector3();
  const _worldPos = new THREE.Vector3();

  function update(camera, visible = true, overrideScale = 1.0) {
    if (!visible) {
      group.visible = false;
      return;
    }
    camera.updateMatrixWorld(true);
    camera.matrixWorldInverse.copy(camera.matrixWorld).invert();
    camera.getWorldDirection(_camForward);
    const facing = _camForward.dot(sunDir);
    if (facing <= 0.18) {
      group.visible = false;
      return;
    }
    _sunWorld.copy(camera.position).addScaledVector(sunDir, 200);
    _ndc.copy(_sunWorld).project(camera);
    if (_ndc.z > 1.0 || Math.abs(_ndc.x) > 1.45 || Math.abs(_ndc.y) > 1.45) {
      group.visible = false;
      return;
    }
    group.visible = true;
    const edgeFade = Math.max(0, 1.0 - Math.max(Math.abs(_ndc.x), Math.abs(_ndc.y)) * 0.55);
    const distFromCam = 2.2;
    const halfH = Math.tan(THREE.MathUtils.degToRad(camera.fov * 0.5)) * distFromCam;

    for (const { sprite, spec } of sprites) {
      _worldPos.set(_ndc.x * spec.t, _ndc.y * spec.t, 0.5).unproject(camera);
      _worldPos.sub(camera.position).normalize().multiplyScalar(distFromCam).add(camera.position);
      sprite.position.copy(_worldPos);
      const sc = halfH * 2.0 * spec.size;
      sprite.scale.set(sc, sc, 1);
      sprite.material.opacity = spec.opacity * overrideScale * Math.min(1.0, edgeFade * 1.15);
    }
  }

  return { group, update };
}

export function makeGlassMat(topHex = '#CFE9FF', midHex = '#8AC4F4', botHex = '#5B98D8') {
  const key = `glass_v3_${topHex}_${midHex}_${botHex}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const W = 256;
  const H = 512;
  const canvas = document.createElement('canvas');
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext('2d');

  const grad = ctx.createLinearGradient(0, 0, 0, H);
  grad.addColorStop(0.0, topHex);
  grad.addColorStop(0.50, midHex);
  grad.addColorStop(1.0, botHex);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, W, H);

  const drawSlash = (yStart, thickness, alpha) => {
    ctx.fillStyle = `rgba(255, 248, 232, ${alpha})`;
    ctx.beginPath();
    ctx.moveTo(0, yStart);
    ctx.lineTo(W, yStart - W * 0.55);
    ctx.lineTo(W, yStart - W * 0.55 + thickness);
    ctx.lineTo(0, yStart + thickness);
    ctx.closePath();
    ctx.fill();
  };
  drawSlash(135, 34, 0.44);
  drawSlash(182, 12, 0.34);
  drawSlash(365, 24, 0.30);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;

  const mat = new THREE.MeshToonMaterial({
    map: tex,
    gradientMap: getToonGradientMap(),
  });
  _matCache.set(key, mat);
  return mat;
}

export function makeRecessedWindowMat(warmLit = false) {
  const key = `recessed_win_v4_${warmLit ? 'warm' : 'day'}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const S = 256;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');

  const grad = ctx.createLinearGradient(0, 0, 0, S);
  if (warmLit) {
    grad.addColorStop(0.0, '#FFF2B8');
    grad.addColorStop(0.65, '#FFD374');
    grad.addColorStop(1.0, '#E8A84E');
  } else {
    grad.addColorStop(0.0, '#7FB4E2');
    grad.addColorStop(0.55, '#A6CEF0');
    grad.addColorStop(1.0, '#628EC0');
  }
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, S, S);

  ctx.fillStyle = 'rgba(28, 38, 62, 0.22)';
  ctx.fillRect(0, 0, S, 24);
  ctx.fillRect(0, 0, 14, S);

  ctx.fillStyle = warmLit ? 'rgba(255, 250, 236, 0.30)' : 'rgba(255, 248, 232, 0.44)';
  ctx.beginPath();
  ctx.moveTo(0, 118);
  ctx.lineTo(138, 0);
  ctx.lineTo(182, 0);
  ctx.lineTo(0, 156);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = warmLit ? 'rgba(255, 250, 236, 0.20)' : 'rgba(255, 248, 232, 0.32)';
  ctx.beginPath();
  ctx.moveTo(0, 176);
  ctx.lineTo(205, 0);
  ctx.lineTo(222, 0);
  ctx.lineTo(0, 192);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = '#F6F0E4';
  ctx.fillRect(S * 0.5 - 5, 0, 10, S);
  ctx.fillRect(0, S * 0.5 - 5, S, 10);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;

  const mat = new THREE.MeshToonMaterial({
    map: tex,
    gradientMap: getToonGradientMap(),
    emissive: warmLit ? new THREE.Color('#FFD982') : new THREE.Color('#000000'),
    emissiveMap: warmLit ? tex : null,
    emissiveIntensity: warmLit ? 1.15 : 0.0,
  });
  _matCache.set(key, mat);
  return mat;
}

export function makeSidewalkTileMat(repeatX = 2, repeatY = 54) {
  const key = `sidewalk_tile_${repeatX}_${repeatY}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const S = 256;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#E6D8C2';
  ctx.fillRect(0, 0, S, S);
  ctx.strokeStyle = '#C2B29A';
  ctx.lineWidth = 4;
  ctx.strokeRect(2, 2, S - 4, S - 4);
  ctx.beginPath();
  ctx.moveTo(0, S * 0.5);
  ctx.lineTo(S, S * 0.5);
  ctx.moveTo(S * 0.5, 0);
  ctx.lineTo(S * 0.5, S);
  ctx.stroke();

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeatX, repeatY);

  const mat = new THREE.MeshToonMaterial({
    map: tex,
    gradientMap: getToonGradientMap(),
  });
  _matCache.set(key, mat);
  return mat;
}

export function makeBrickMat(
  wallHex = '#E2BC96',
  altHex = '#D4AA82',
  mortarHex = '#AE8A6E',
  repeatX = 5,
  repeatY = 3.5,
) {
  const key = `brick_${wallHex}_${altHex}_${mortarHex}_${repeatX}_${repeatY}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const w = 512;
  const h = 512;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = mortarHex;
  ctx.fillRect(0, 0, w, h);

  const rows = 8;
  const cols = 4;
  const rowH = h / rows;
  const colW = w / cols;
  const mortar = 5;

  for (let r = 0; r < rows; r++) {
    const offset = (r % 2) * (colW * 0.5);
    for (let c = -1; c <= cols; c++) {
      const x = c * colW + offset;
      const y = r * rowH;
      ctx.fillStyle = (r * 3 + c) % 3 === 0 ? altHex : wallHex;
      ctx.fillRect(x + mortar * 0.5, y + mortar * 0.5, colW - mortar, rowH - mortar);
    }
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeatX, repeatY);

  const mat = new THREE.MeshToonMaterial({
    map: tex,
    gradientMap: getToonGradientMap(),
  });
  _matCache.set(key, mat);
  return mat;
}

/**
 * Darker translucent asphalt puddle that blends naturally into the street instead of looking pasted-on.
 */
export function makePuddleMat() {
  const key = 'puddle_water_v2';
  if (_matCache.has(key)) return _matCache.get(key);

  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0.0, '#A88E72');
  grad.addColorStop(0.42, '#5E6B80');
  grad.addColorStop(1.0, '#3C4658');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 256, 256);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;

  const mat = new THREE.MeshBasicMaterial({
    map: tex,
    transparent: true,
    opacity: 0.48,
    depthWrite: false,
  });
  _matCache.set(key, mat);
  return mat;
}

export function createContactShadowMesh(width, depth, opacity = 0.36) {
  if (!_contactShadowMat) {
    const S = 128;
    const c = document.createElement('canvas');
    c.width = S;
    c.height = S;
    const ctx = c.getContext('2d');
    const g = ctx.createRadialGradient(S * 0.5, S * 0.5, S * 0.14, S * 0.5, S * 0.5, S * 0.5);
    g.addColorStop(0.0, 'rgba(24, 18, 36, 0.85)');
    g.addColorStop(0.65, 'rgba(24, 18, 36, 0.48)');
    g.addColorStop(1.0, 'rgba(24, 18, 36, 0.0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, S, S);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    _contactShadowMat = new THREE.MeshBasicMaterial({
      map: tex,
      transparent: true,
      opacity: 1.0,
      depthWrite: false,
    });
  }
  const mat = opacity === 0.36 ? _contactShadowMat : _contactShadowMat.clone();
  mat.opacity = opacity;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(width, depth), mat);
  mesh.rotation.x = -Math.PI * 0.5;
  mesh.castShadow = false;
  mesh.receiveShadow = false;
  mesh.userData.noOutline = true;
  return mesh;
}

export function loadLogoDecalMaterial(url = '/assets/kei_logo.png') {
  if (_logoMatPromise) return _logoMatPromise;
  _logoMatPromise = new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      const size = 512;
      const canvas = document.createElement('canvas');
      canvas.width = size;
      canvas.height = size;
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0, size, size);

      const imgData = ctx.getImageData(0, 0, size, size);
      const px = imgData.data;
      for (let i = 0; i < px.length; i += 4) {
        const minRgb = Math.min(px[i], px[i + 1], px[i + 2]);
        if (minRgb >= 225) {
          px[i + 3] = 0;
        } else if (minRgb > 155) {
          const t = (225 - minRgb) / (225 - 155);
          px[i + 3] = Math.round(px[i + 3] * t);
        }
      }
      ctx.putImageData(imgData, 0, 0);

      const tex = new THREE.CanvasTexture(canvas);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = 4;
      tex.needsUpdate = true;

      const mat = new THREE.MeshToonMaterial({
        map: tex,
        gradientMap: getToonGradientMap(),
        transparent: true,
        alphaTest: 0.08,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -2,
        polygonOffsetUnits: -2,
      });
      console.log(`[LOGO] Loaded hoodie logo ${url} (${img.naturalWidth}x${img.naturalHeight})`);
      resolve(mat);
    };
    img.onerror = () => {
      console.warn(`[LOGO] Failed to load ${url}; continuing without hoodie logo.`);
      resolve(null);
    };
    img.src = url;
  });
  return _logoMatPromise;
}

export function makeOutlineGeometry(srcGeom, thickness = 0.0082) {
  const geom = srcGeom.clone();
  if (!geom.attributes.normal) geom.computeVertexNormals();

  const pos = geom.attributes.position;
  const norm = geom.attributes.normal;

  const accum = new Map();
  for (let i = 0; i < pos.count; i++) {
    const k = `${Math.round(pos.getX(i) * 2000)},${Math.round(pos.getY(i) * 2000)},${Math.round(pos.getZ(i) * 2000)}`;
    let acc = accum.get(k);
    if (!acc) {
      acc = [0, 0, 0];
      accum.set(k, acc);
    }
    acc[0] += norm.getX(i);
    acc[1] += norm.getY(i);
    acc[2] += norm.getZ(i);
  }

  for (let i = 0; i < pos.count; i++) {
    const k = `${Math.round(pos.getX(i) * 2000)},${Math.round(pos.getY(i) * 2000)},${Math.round(pos.getZ(i) * 2000)}`;
    const acc = accum.get(k);
    const len = Math.hypot(acc[0], acc[1], acc[2]) || 1.0;
    pos.setXYZ(
      i,
      pos.getX(i) + (acc[0] / len) * thickness,
      pos.getY(i) + (acc[1] / len) * thickness,
      pos.getZ(i) + (acc[2] / len) * thickness,
    );
  }
  pos.needsUpdate = true;
  return geom;
}

export function convertGlbToToon(root, tintHex = '#FFFFFF', tintStrength = 0.45) {
  const tint = new THREE.Color(tintHex);
  const gradMap = getToonGradientMap();

  root.traverse((node) => {
    if (!node.isMesh || !node.material) return;
    node.castShadow = true;
    node.receiveShadow = true;

    const convertSingle = (oldMat) => {
      const hasMap = Boolean(oldMat.map);
      const baseColor = oldMat.color ? oldMat.color.clone() : new THREE.Color(0xffffff);
      const finalColor = hasMap
        ? new THREE.Color(0xffffff).lerp(tint, tintStrength)
        : baseColor.clone().multiply(tint).lerp(tint, 0.35);
      const toon = new THREE.MeshToonMaterial({
        color: finalColor,
        map: oldMat.map || null,
        gradientMap: gradMap,
      });
      if (toon.map) toon.map.colorSpace = THREE.SRGBColorSpace;
      return toon;
    };

    if (Array.isArray(node.material)) {
      node.material = node.material.map(convertSingle);
    } else {
      node.material = convertSingle(node.material);
    }
  });
}

export function createLevelBadge(text, scale = 0.38) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, 512, 256);

  ctx.font = '900 176px "DejaVu Sans", "Arial Black", sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  ctx.lineWidth = 26;
  ctx.strokeStyle = INK_HEX;
  ctx.strokeText(String(text), 256, 134);
  ctx.fillStyle = '#FFFFFF';
  ctx.fillText(String(text), 256, 134);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;

  const mat = new THREE.SpriteMaterial({
    map: tex,
    transparent: true,
    depthTest: true,
    depthWrite: false,
  });
  const sprite = new THREE.Sprite(mat);
  sprite.scale.set(scale * 2.0, scale, 1.0);
  sprite.castShadow = false;
  sprite.receiveShadow = false;
  return sprite;
}
