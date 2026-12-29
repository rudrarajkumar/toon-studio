import * as THREE from 'three';

const _matCache = new Map();
let _toonGradientMap = null;
let _outlineMat = null;
let _contactShadowMat = null;
let _logoMatPromise = null;

export const INK_HEX = '#1E1C28';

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
 * HDR glowing material for lamps & bulbs (exceeds UnrealBloomPass threshold=1.12 for soft glow).
 */
export function makeGlowMat(colorHex = '#FFF4C8', intensity = 2.0) {
  const key = `glow_${colorHex}_${intensity}`;
  if (_matCache.has(key)) return _matCache.get(key);
  const col = new THREE.Color(colorHex).multiplyScalar(intensity);
  const mat = new THREE.MeshBasicMaterial({ color: col });
  _matCache.set(key, mat);
  return mat;
}

/**
 * Omnipresent realistic daytime GLSL sky (Rayleigh/Mie atmosphere + 3D perspective fBM cumulus clouds).
 * Outputs true Linear HDR colors for EffectComposer + UnrealBloomPass + OutputPass.
 */
export function makeRealisticSkyDome(opts = {}) {
  const {
    sunDir = [0.38, 0.42, -0.82],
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

        vec3 zenithCol  = vec3(0.18, 0.48, 0.88);
        vec3 midSkyCol  = vec3(0.42, 0.72, 0.97);
        vec3 horizonCol = vec3(0.84, 0.93, 0.99);
        vec3 groundCol  = vec3(0.75, 0.84, 0.92);

        float hT = pow(clamp(y, 0.0, 1.0), 0.46);
        vec3 sky = mix(horizonCol, midSkyCol, smoothstep(0.0, 0.44, hT));
        sky = mix(sky, zenithCol, smoothstep(0.30, 1.0, hT));
        if (y < 0.0) {
          sky = mix(horizonCol, groundCol, smoothstep(0.0, -0.25, y));
        }

        float sunDot = max(dot(dir, sunDir), 0.0);
        float mieWide = pow(sunDot, 5.0) * 0.16;
        float mieTight = pow(sunDot, 40.0) * 0.34;
        float sunDisk = smoothstep(0.9985, 0.9995, sunDot) * 0.95;
        vec3 sunAdd = vec3(1.0, 0.96, 0.86) * (mieWide + mieTight + sunDisk) * smoothstep(-0.04, 0.10, y);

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
          vec3 cloudShadow = mix(vec3(0.66, 0.76, 0.88), vec3(0.76, 0.84, 0.93), clamp(y * 1.4, 0.0, 1.0));
          vec3 cloudLit = vec3(0.98, 0.98, 0.96) + vec3(0.06, 0.04, 0.01) * pow(sunDot, 4.0);
          vec3 cloudCol = mix(cloudShadow, cloudLit, lit);

          float horizonFade = smoothstep(0.008, 0.22, y);
          sky = mix(sky, cloudCol, density * horizonFade * 0.90);

          float cirrus = smoothstep(0.57, 0.86, fbm(uv * 1.18 - drift * 0.5 + vec2(11.4, 3.8)));
          sky = mix(sky, vec3(0.95, 0.97, 0.99), cirrus * horizonFade * 0.22);
        }

        // Convert sRGB palette to true linear space; sky stays <= 0.96 so only sunDisk blooms above 1.12
        vec3 linearSky = pow(clamp(sky, 0.0, 0.98), vec3(2.2)) + sunAdd * 0.65;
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
    ctx.fillStyle = `rgba(255, 255, 255, ${alpha})`;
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
  const key = `recessed_win_v3_${warmLit ? 'warm' : 'day'}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const S = 256;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');

  const grad = ctx.createLinearGradient(0, 0, 0, S);
  if (warmLit) {
    grad.addColorStop(0.0, '#FFF6C4');
    grad.addColorStop(0.65, '#FFE084');
    grad.addColorStop(1.0, '#F0B85A');
  } else {
    grad.addColorStop(0.0, '#78B6E8');
    grad.addColorStop(0.55, '#9BD0F5');
    grad.addColorStop(1.0, '#5B8DC4');
  }
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, S, S);

  ctx.fillStyle = 'rgba(28, 38, 62, 0.22)';
  ctx.fillRect(0, 0, S, 24);
  ctx.fillRect(0, 0, 14, S);

  ctx.fillStyle = warmLit ? 'rgba(255, 255, 255, 0.30)' : 'rgba(255, 255, 255, 0.44)';
  ctx.beginPath();
  ctx.moveTo(0, 118);
  ctx.lineTo(138, 0);
  ctx.lineTo(182, 0);
  ctx.lineTo(0, 156);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = warmLit ? 'rgba(255, 255, 255, 0.20)' : 'rgba(255, 255, 255, 0.32)';
  ctx.beginPath();
  ctx.moveTo(0, 176);
  ctx.lineTo(205, 0);
  ctx.lineTo(222, 0);
  ctx.lineTo(0, 192);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = '#F8F5EE';
  ctx.fillRect(S * 0.5 - 5, 0, 10, S);
  ctx.fillRect(0, S * 0.5 - 5, S, 10);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;

  const mat = new THREE.MeshToonMaterial({
    map: tex,
    gradientMap: getToonGradientMap(),
    emissive: warmLit ? new THREE.Color('#FFE494') : new THREE.Color('#000000'),
    emissiveMap: warmLit ? tex : null,
    emissiveIntensity: warmLit ? 0.85 : 0.0,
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

  ctx.fillStyle = '#E8DEC9';
  ctx.fillRect(0, 0, S, S);
  ctx.strokeStyle = '#C5B8A0';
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
  wallHex = '#E5C3A0',
  altHex = '#D7B08B',
  mortarHex = '#B28F74',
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

export function makePuddleMat() {
  const key = 'puddle_water';
  if (_matCache.has(key)) return _matCache.get(key);

  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0.0, '#A8D8FA');
  grad.addColorStop(0.55, '#7BB4E4');
  grad.addColorStop(1.0, '#587496');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 256, 256);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;

  const mat = new THREE.MeshBasicMaterial({
    map: tex,
    transparent: true,
    opacity: 0.86,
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
    g.addColorStop(0.0, 'rgba(18, 22, 42, 0.85)');
    g.addColorStop(0.65, 'rgba(18, 22, 42, 0.48)');
    g.addColorStop(1.0, 'rgba(18, 22, 42, 0.0)');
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
