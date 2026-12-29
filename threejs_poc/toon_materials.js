import * as THREE from 'three';

const _matCache = new Map();
let _toonGradientMap = null;
let _outlineMat = null;
let _logoMatPromise = null;

export const INK_HEX = '#240C78';

/**
 * 8-byte aligned 2-band crisp cel gradientMap (RedFormat, NearestFilter).
 * Split at 5/8 = 0.625 -> dot(N, L) = 0.25 -> clean ~32% crescent shadow band.
 */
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

/**
 * Crisp 2-band cel-shaded MeshToonMaterial (cached by key).
 * Shadows are tinted cool lavender by the scene's HemisphereLight; lit areas stay true to colorHex.
 */
export function makeToonMat(colorHex, opts = {}) {
  const {
    side = THREE.FrontSide,
    polygonOffset = false,
    keySuffix = '',
  } = opts;
  const key = `toon_${colorHex}_${side}_${polygonOffset}_${keySuffix}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const mat = new THREE.MeshToonMaterial({
    color: new THREE.Color(colorHex),
    gradientMap: getToonGradientMap(),
    side,
    polygonOffset,
    polygonOffsetFactor: polygonOffset ? -1 : 0,
    polygonOffsetUnits: polygonOffset ? -1 : 0,
  });
  _matCache.set(key, mat);
  return mat;
}

/**
 * Smooth vertical sky-gradient architectural glass (zero repeating candy-cane stripes).
 */
export function makeGlassMat(topHex = '#CFEAFF', midHex = '#6CB1EC', botHex = '#376CA8') {
  const key = `glass_${topHex}_${midHex}_${botHex}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  const grad = ctx.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0.0, topHex);
  grad.addColorStop(0.45, midHex);
  grad.addColorStop(1.0, botHex);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 256);

  // Subtle soft diagonal sky sheen (single broad band, not zebra stripes)
  ctx.save();
  ctx.fillStyle = 'rgba(255, 255, 255, 0.14)';
  ctx.beginPath();
  ctx.moveTo(0, 24);
  ctx.lineTo(64, 0);
  ctx.lineTo(64, 68);
  ctx.lineTo(0, 96);
  ctx.closePath();
  ctx.fill();
  ctx.restore();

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

/**
 * Warm stylized horizontal-course cartoon brick material (tileable CanvasTexture).
 */
export function makeBrickMat(
  wallHex = '#E5C3A0',
  altHex = '#D7B08B',
  mortarHex = '#B59276',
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
 * Subtle wet-asphalt sky-reflecting puddle material (zero harsh black outline).
 */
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

/**
 * Load kei_logo.png, cleanly key out its white background into smooth alpha,
 * and return a cel-shaded decal material matching the hoodie lighting.
 */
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

/**
 * Create a smooth-normal-extruded inverted-hull outline geometry (zero UV-seam cracks).
 * Outlines ALWAYS have castShadow = false and receiveShadow = false so self-shadowing is impossible.
 */
export function makeOutlineGeometry(srcGeom, thickness = 0.0085) {
  const geom = srcGeom.clone();
  if (!geom.attributes.normal) geom.computeVertexNormals();

  const pos = geom.attributes.position;
  const norm = geom.attributes.normal;

  // Average normals across coincident vertex positions so UV/smoothing seams expand uniformly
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

/**
 * Convert an imported Kenney GLB object hierarchy to crisp cel-shading (un-outlined, warm-tinted).
 */
export function convertGlbToToon(root, tintHex = '#FFFFFF') {
  const tint = new THREE.Color(tintHex);
  const gradMap = getToonGradientMap();

  root.traverse((node) => {
    if (!node.isMesh || !node.material) return;
    node.castShadow = true;
    node.receiveShadow = true;

    const convertSingle = (oldMat) => {
      const baseColor = oldMat.color ? oldMat.color.clone() : new THREE.Color(0xdce2ea);
      // Warm architectural tint blend (78% tint + 22% original GLB tone)
      const finalColor = baseColor.clone().multiply(tint).lerp(tint, 0.32);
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

/**
 * Floating bold comic level badge ("900", "72", "45", "31") with indigo outline.
 */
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
  ctx.lineWidth = 28;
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
