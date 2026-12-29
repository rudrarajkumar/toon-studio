import * as THREE from 'three';

const _matCache = new Map();
let _toonGradientMap = null;
let _outlineMat = null;
let _contactShadowMat = null;
let _logoMatPromise = null;

// Crisp charcoal-black character ink matching reference video
export const INK_HEX = '#15151C';

/**
 * 8-byte aligned 2-band crisp cel gradientMap (RedFormat, NearestFilter).
 * Split at 5/8 = 0.625 -> dot(N, L) = 0.25 -> clean ~30% cel shadow crescent.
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
 */
export function makeToonMat(colorHex, opts = {}) {
  const { side = THREE.FrontSide, keySuffix = '' } = opts;
  const key = `toon_${colorHex}_${side}_${keySuffix}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const mat = new THREE.MeshToonMaterial({
    color: new THREE.Color(colorHex),
    gradientMap: getToonGradientMap(),
    side,
  });
  _matCache.set(key, mat);
  return mat;
}

let _archEdgeMat = null;

export function getArchEdgeMaterial(colorHex = '#141722', opacity = 0.86) {
  if (colorHex === '#141722' && opacity === 0.86 && _archEdgeMat) return _archEdgeMat;
  const mat = new THREE.LineBasicMaterial({
    color: new THREE.Color(colorHex),
    transparent: opacity < 1.0,
    opacity,
  });
  if (colorHex === '#141722' && opacity === 0.86) _archEdgeMat = mat;
  return mat;
}

/**
 * Attach crisp comic ink crease lines to architectural, prop, or vehicle meshes (never on organic curves).
 */
export function addArchEdges(mesh, thresholdAngle = 24, colorHex = '#141722', opacity = 0.86) {
  if (!mesh || !mesh.geometry) return null;
  const edges = new THREE.EdgesGeometry(mesh.geometry, thresholdAngle);
  const lines = new THREE.LineSegments(edges, getArchEdgeMaterial(colorHex, opacity));
  lines.castShadow = false;
  lines.receiveShadow = false;
  lines.userData.noOutline = true;
  mesh.add(lines);
  return lines;
}

/**
 * Cartoon skyscraper curtain-wall glass: vivid sky-blue/cobalt gradient with bold repeating
 * diagonal white cel-reflection slashes matching the Blender preview.
 */
export function makeGlassMat(topHex = '#8ED0FF', midHex = '#48A2EE', botHex = '#2D78C8', repeatX = 1, repeatY = 3) {
  const key = `glass_v4_${topHex}_${midHex}_${botHex}_${repeatX}_${repeatY}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const W = 256;
  const H = 256;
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

  // Subtle vertical sky sheen variance so each panel reads crisply
  ctx.fillStyle = 'rgba(20, 60, 120, 0.14)';
  ctx.fillRect(0, 0, W, 18);

  // Bold repeating diagonal white cel-reflection slashes (tileable across floors)
  const drawSlashBand = (offset, widthPx, alpha) => {
    ctx.fillStyle = `rgba(255, 255, 255, ${alpha})`;
    ctx.beginPath();
    ctx.moveTo(offset - H, H);
    ctx.lineTo(offset, 0);
    ctx.lineTo(offset + widthPx, 0);
    ctx.lineTo(offset - H + widthPx, H);
    ctx.closePath();
    ctx.fill();
  };
  for (const base of [-64, 192, 448]) {
    drawSlashBand(base, 46, 0.62);
    drawSlashBand(base + 62, 16, 0.48);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeatX, repeatY);
  tex.anisotropy = 4;

  const mat = new THREE.MeshToonMaterial({
    map: tex,
    gradientMap: getToonGradientMap(),
  });
  _matCache.set(key, mat);
  return mat;
}

/**
 * Recessed apartment / alley window glass: vivid cerulean interior with bold crisp
 * diagonal white reflection slashes and white 2x2 pane muntins.
 */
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
    grad.addColorStop(0.0, '#FFF2B2');
    grad.addColorStop(0.60, '#F5C452');
    grad.addColorStop(1.0, '#C98A2B');
  } else {
    grad.addColorStop(0.0, '#3C93DB');
    grad.addColorStop(0.55, '#68BBF5');
    grad.addColorStop(1.0, '#2E6CB0');
  }
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, S, S);

  // Crisp upper/side recess shadow
  ctx.fillStyle = 'rgba(18, 28, 52, 0.30)';
  ctx.fillRect(0, 0, S, 24);
  ctx.fillRect(0, 0, 14, S);

  // Bold diagonal white cel reflection slashes
  ctx.fillStyle = warmLit ? 'rgba(255, 255, 255, 0.38)' : 'rgba(255, 255, 255, 0.68)';
  ctx.beginPath();
  ctx.moveTo(0, 155);
  ctx.lineTo(155, 0);
  ctx.lineTo(208, 0);
  ctx.lineTo(0, 208);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = warmLit ? 'rgba(255, 255, 255, 0.24)' : 'rgba(255, 255, 255, 0.46)';
  ctx.beginPath();
  ctx.moveTo(0, 224);
  ctx.lineTo(224, 0);
  ctx.lineTo(246, 0);
  ctx.lineTo(0, 246);
  ctx.closePath();
  ctx.fill();

  // Crisp white 2x2 pane muntin dividers with thin dark outer bevel
  ctx.fillStyle = '#FFFFFF';
  ctx.fillRect(S * 0.5 - 6, 0, 12, S);
  ctx.fillRect(0, S * 0.5 - 6, S, 12);
  ctx.strokeStyle = '#1E2433';
  ctx.lineWidth = 4;
  ctx.strokeRect(2, 2, S - 4, S - 4);

  const tex = new THREE.CanvasTexture(canvas);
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
 * Warm tan/beige tiled sidewalk with crisp paving lines (matches reference avenue).
 */
export function makeSidewalkTileMat(repeatX = 2, repeatY = 54) {
  const key = `sidewalk_tile_v4_${repeatX}_${repeatY}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const S = 256;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#E4D6BE';
  ctx.fillRect(0, 0, S, S);
  ctx.strokeStyle = '#A8977D';
  ctx.lineWidth = 5;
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

/**
 * Warm stylized horizontal-course cartoon brick material (tileable CanvasTexture).
 */
export function makeBrickMat(
  wallHex = '#D2A682',
  altHex = '#C0916D',
  mortarHex = '#8D6B53',
  repeatX = 5,
  repeatY = 3.5,
) {
  const key = `brick_v4_${wallHex}_${altHex}_${mortarHex}_${repeatX}_${repeatY}`;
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
  const mortar = 6;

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
 * Subtle wet-asphalt sky-reflecting puddle material.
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
 * Soft dark ground contact shadow plane (grounds vehicles & buildings on the street).
 */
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
 * Smooth-normal-extruded inverted-hull outline geometry (zero UV-seam cracks, never casts self-shadow).
 */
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

/**
 * Convert an imported Kenney GLB object hierarchy to crisp cel-shading.
 * Preserves extracted Kenney Textures/colormap.png details (windshields, headlights, windows),
 * keeps colors richly saturated, and adds crisp dark ink crease edges matching Blender.
 */
export function convertGlbToToon(root, tintHex = '#FFFFFF', tintStrength = 0.28, addInk = true) {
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
        : baseColor.clone().multiply(tint).lerp(tint, 0.45);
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

    if (addInk && node.geometry && !node.userData.__hasArchEdges) {
      node.userData.__hasArchEdges = true;
      addArchEdges(node, 26, '#141722', 0.88);
    }
  });
}

/**
 * Floating bold comic level badge ("900", "72", "45", "31") with crisp charcoal outline.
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
