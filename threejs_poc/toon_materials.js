import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const _matCache = new Map();
let _toonGradientMap = null;
let _outlineMat = null;
let _contactShadowMat = null;
let _logoMatPromise = null;
let _capProtoPromise = null;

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

/**
 * Cartoon skyscraper curtain-wall glass: pale sky-blue/periwinkle gradient crossed by
 * 3 crisp diagonal white cel-reflection slashes of varying thickness (matches reference video).
 */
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

  // 3 crisp diagonal cel-reflection slashes of varying thickness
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

/**
 * Recessed apartment / alley window glass: warm pastel interior backdrop behind glass,
 * thin crisp white 2x2 pane muntins, and a semi-transparent diagonal white cel reflection streak.
 */
export function makeRecessedWindowMat(warmLit = false) {
  const key = `recessed_win_${warmLit ? 'warm' : 'day'}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const S = 256;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');

  // Interior room depth gradient behind glass
  const grad = ctx.createLinearGradient(0, 0, 0, S);
  if (warmLit) {
    grad.addColorStop(0.0, '#FFF1B8');
    grad.addColorStop(0.65, '#F8D47C');
    grad.addColorStop(1.0, '#D9A754');
  } else {
    grad.addColorStop(0.0, '#78B6E8');
    grad.addColorStop(0.55, '#9BD0F5');
    grad.addColorStop(1.0, '#5B8DC4');
  }
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, S, S);

  // Subtle upper interior recess shadow
  ctx.fillStyle = 'rgba(28, 38, 62, 0.22)';
  ctx.fillRect(0, 0, S, 24);
  ctx.fillRect(0, 0, 14, S);

  // Semi-transparent diagonal white reflection streaks
  ctx.fillStyle = warmLit ? 'rgba(255, 255, 255, 0.28)' : 'rgba(255, 255, 255, 0.42)';
  ctx.beginPath();
  ctx.moveTo(0, 118);
  ctx.lineTo(138, 0);
  ctx.lineTo(182, 0);
  ctx.lineTo(0, 156);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = warmLit ? 'rgba(255, 255, 255, 0.18)' : 'rgba(255, 255, 255, 0.30)';
  ctx.beginPath();
  ctx.moveTo(0, 176);
  ctx.lineTo(205, 0);
  ctx.lineTo(222, 0);
  ctx.lineTo(0, 192);
  ctx.closePath();
  ctx.fill();

  // Crisp white 2x2 pane muntin dividers
  ctx.fillStyle = '#F8F5EE';
  ctx.fillRect(S * 0.5 - 5, 0, 10, S);
  ctx.fillRect(0, S * 0.5 - 5, S, 10);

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
 * Warm tan/beige tiled sidewalk with subtle paving lines (matches reference avenue).
 */
export function makeSidewalkTileMat(repeatX = 2, repeatY = 54) {
  const key = `sidewalk_tile_${repeatX}_${repeatY}`;
  if (_matCache.has(key)) return _matCache.get(key);

  const S = 256;
  const canvas = document.createElement('canvas');
  canvas.width = S;
  canvas.height = S;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#EFE5D4';
  ctx.fillRect(0, 0, S, S);
  ctx.strokeStyle = '#C9BCA6';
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

/**
 * Warm stylized horizontal-course cartoon brick material (tileable CanvasTexture).
 */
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
 * Preserves extracted Kenney Textures/colormap.png details (windshields, headlights, windows)
 * and relies on the screen-space Normal+Depth outline pass instead of noisy EdgesGeometry wireframes.
 */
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
      // Keep textured Kenney car/building details crisp while gently tinting untextured surfaces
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

/**
 * Load user-uploaded baseball_cap.glb, cel-shade it in dark charcoal matching the hero hoodie,
 * add smooth outer ink outlines to the crown & visor, and return a cached prototype group.
 */
export function loadBaseballCapPrototype(url = '/assets/baseball_cap.glb') {
  if (_capProtoPromise) return _capProtoPromise;
  _capProtoPromise = new Promise((resolve) => {
    const loader = new GLTFLoader();
    loader.load(
      url,
      (gltf) => {
        const raw = gltf.scene;
        const capMat = makeToonMat('#2E3440', { side: THREE.DoubleSide, keySuffix: 'baseball_cap' });
        const trimMat = makeToonMat('#1F242D', { side: THREE.DoubleSide, keySuffix: 'baseball_cap_trim' });
        const outlineMat = getOutlineMaterial(INK_HEX);

        const meshes = [];
        raw.traverse((node) => {
          if (!node.isMesh) return;
          meshes.push(node);
        });

        for (const node of meshes) {
          const n = (node.name || '').toLowerCase();
          const isStrap = n.includes('plastic') || n.includes('blinn');
          node.material = isStrap ? trimMat : capMat;
          node.castShadow = true;
          node.receiveShadow = true;

          // Add clean smooth ink outline only on crown & visor (skip tiny high-poly snap dots)
          if (!isStrap && node.geometry && node.geometry.attributes?.position?.count > 200) {
            const outGeom = makeOutlineGeometry(node.geometry, 0.14);
            const outMesh = new THREE.Mesh(outGeom, outlineMat);
            outMesh.castShadow = false;
            outMesh.receiveShadow = false;
            node.add(outMesh);
          }
        }

        const anchor = new THREE.Group();
        raw.updateMatrixWorld(true);
        const box = new THREE.Box3().setFromObject(raw);
        const size = new THREE.Vector3();
        const center = new THREE.Vector3();
        box.getSize(size);
        box.getCenter(center);

        // Normalize so cap width (X) == 1.0 unit, bottom-center of crown at (0, 0, 0)
        const scale = size.x > 1e-4 ? 1.0 / size.x : 1.0;
        raw.scale.setScalar(scale);
        raw.position.set(-center.x * scale, -box.min.y * scale, -center.z * scale);
        anchor.add(raw);
        console.log(
          `[CAP] Loaded baseball cap ${url} (meshes=${meshes.length}, rawSize=[${size.x.toFixed(2)},${size.y.toFixed(2)},${size.z.toFixed(2)}], normScale=${scale.toFixed(4)})`,
        );
        resolve(anchor);
      },
      undefined,
      (err) => {
        console.warn(`[CAP] Failed to load ${url}:`, err?.message || err);
        resolve(null);
      },
    );
  });
  return _capProtoPromise;
}

