import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { createOutfitToonMaterial } from '../outfit_engine_v2.js';
import { LOCKED_INK } from '../lie_bubble_fx.js';

export const STREET_OFFSET_Z = 35.0;

function addOutlinedProp(parent, geom, mat, outlineT, createNormalOutlineMesh, pos, rot = null, scale = null) {
  const g = new THREE.Group();
  const mesh = new THREE.Mesh(geom, mat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  g.add(mesh);
  if (createNormalOutlineMesh && outlineT > 0) {
    g.add(createNormalOutlineMesh(geom, outlineT, LOCKED_INK));
  }
  if (pos) g.position.set(pos[0], pos[1], pos[2]);
  if (rot) g.rotation.set(rot[0], rot[1], rot[2]);
  if (scale) g.scale.set(scale[0], scale[1], scale[2]);
  parent.add(g);
  return g;
}

function makeSkyBackdropTexture() {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext('2d');
  const grad = ctx.createLinearGradient(0, 0, 0, 512);
  grad.addColorStop(0.0, '#6EB8F5');
  grad.addColorStop(0.50, '#B9E2FF');
  grad.addColorStop(0.78, '#FFE2B5');
  grad.addColorStop(1.0, '#FFC48C');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 512, 512);

  // Soft golden sun + stylized toon clouds
  ctx.fillStyle = 'rgba(255, 248, 214, 0.92)';
  ctx.beginPath();
  ctx.arc(385, 130, 44, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = 'rgba(255, 255, 255, 0.88)';
  const clouds = [
    [95, 118, 42], [132, 112, 50], [172, 122, 38],
    [290, 178, 36], [326, 170, 44], [362, 180, 34],
  ];
  for (const [cx, cy, r] of clouds) {
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fill();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function stylizeGlb(sceneObj, targetHeight, castShadow = true) {
  sceneObj.traverse((child) => {
    if (!child.isMesh) return;
    child.castShadow = castShadow;
    child.receiveShadow = true;
    const oldMat = child.material;
    if (oldMat && !oldMat.isMeshToonMaterial) {
      const col = oldMat.color ? oldMat.color.clone() : new THREE.Color('#FFFFFF');
      // Slightly lift dark PBR colors for bright golden-hour toon readability
      col.lerp(new THREE.Color('#FFFFFF'), 0.14);
      child.material = new THREE.MeshToonMaterial({
        color: col,
        map: oldMat.map || null,
      });
    }
  });

  const box = new THREE.Box3().setFromObject(sceneObj);
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);

  const maxH = Math.max(size.y, 0.001);
  const sc = targetHeight / maxH;
  const wrap = new THREE.Group();
  sceneObj.scale.setScalar(sc);
  sceneObj.position.set(-center.x * sc, -box.min.y * sc, -center.z * sc);
  wrap.add(sceneObj);
  return wrap;
}

function pickUrl(list, keywords = [], fallbackIdx = 0) {
  if (!Array.isArray(list) || list.length === 0) return null;
  for (const kw of keywords) {
    const found = list.find((u) => u.toLowerCase().includes(kw));
    if (found) return found;
  }
  return list[fallbackIdx % list.length];
}

function buildFallbackCar(colorHex, createNormalOutlineMesh) {
  const g = new THREE.Group();
  const bodyMat = createOutfitToonMaterial(colorHex, 'solid_seamed');
  const glassMat = createOutfitToonMaterial('#A9DCFF', 'solid_seamed');
  const tireMat = createOutfitToonMaterial('#252834', 'solid_seamed');
  addOutlinedProp(g, new THREE.BoxGeometry(2.3, 0.62, 1.15), bodyMat, 0.015, createNormalOutlineMesh, [0, 0.52, 0]);
  addOutlinedProp(g, new THREE.BoxGeometry(1.22, 0.52, 1.02), glassMat, 0.015, createNormalOutlineMesh, [-0.1, 1.02, 0]);
  for (const wx of [-0.68, 0.68]) {
    for (const wz of [-0.56, 0.56]) {
      addOutlinedProp(g, new THREE.CylinderGeometry(0.24, 0.24, 0.16, 12), tireMat, 0.01, createNormalOutlineMesh, [wx, 0.24, wz], [Math.PI * 0.5, 0, 0]);
    }
  }
  return g;
}

function buildFallbackFood(kind, createNormalOutlineMesh) {
  const g = new THREE.Group();
  if (kind === 'burger') {
    const bun = createOutfitToonMaterial('#E9A958', 'solid_seamed');
    const patty = createOutfitToonMaterial('#6E3B28', 'solid_seamed');
    const letMat = createOutfitToonMaterial('#6AC259', 'solid_seamed');
    addOutlinedProp(g, new THREE.CylinderGeometry(0.11, 0.11, 0.04, 14), bun, 0.008, createNormalOutlineMesh, [0, 0.02, 0]);
    addOutlinedProp(g, new THREE.CylinderGeometry(0.115, 0.115, 0.035, 14), patty, 0.008, createNormalOutlineMesh, [0, 0.055, 0]);
    addOutlinedProp(g, new THREE.CylinderGeometry(0.12, 0.12, 0.015, 14), letMat, 0.006, createNormalOutlineMesh, [0, 0.08, 0]);
    addOutlinedProp(g, new THREE.SphereGeometry(0.11, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.5), bun, 0.008, createNormalOutlineMesh, [0, 0.085, 0]);
  } else if (kind === 'cup') {
    const cup = createOutfitToonMaterial('#E54B6B', 'solid_seamed');
    const lid = createOutfitToonMaterial('#FFFFFF', 'solid_seamed');
    addOutlinedProp(g, new THREE.CylinderGeometry(0.07, 0.05, 0.19, 14), cup, 0.008, createNormalOutlineMesh, [0, 0.095, 0]);
    addOutlinedProp(g, new THREE.CylinderGeometry(0.076, 0.076, 0.022, 14), lid, 0.007, createNormalOutlineMesh, [0, 0.195, 0]);
  } else {
    const dough = createOutfitToonMaterial('#E8A864', 'solid_seamed');
    const icing = createOutfitToonMaterial('#F479A4', 'solid_seamed');
    addOutlinedProp(g, new THREE.TorusGeometry(0.075, 0.034, 10, 18), dough, 0.008, createNormalOutlineMesh, [0, 0.035, 0], [Math.PI * 0.5, 0, 0]);
    addOutlinedProp(g, new THREE.TorusGeometry(0.075, 0.028, 10, 18), icing, 0.006, createNormalOutlineMesh, [0, 0.045, 0], [Math.PI * 0.5, 0, 0]);
  }
  return g;
}

export function createStreetStage({ sx, createNormalOutlineMesh }) {
  const root = new THREE.Group();
  root.name = 'lie60_street_stage';
  root.position.set(sx, 0, STREET_OFFSET_Z);

  // 1. Stylized Sky Backdrop (fills full frame behind city skyline cleanly)
  const skyPlane = new THREE.Mesh(
    new THREE.PlaneGeometry(58, 28),
    new THREE.MeshBasicMaterial({ map: makeSkyBackdropTexture(), toneMapped: false })
  );
  skyPlane.position.set(0, 11.2, -14.5);
  skyPlane.userData.noOutline = true;
  root.add(skyPlane);

  // 2. Crisp Toon Sidewalk (y = 0) + Asphalt Road (y = -0.06) + Curb + Lane Markings
  const sidewalkMat = createOutfitToonMaterial('#E2D4BC', 'solid_seamed');
  const curbMat = createOutfitToonMaterial('#C5B69E', 'solid_seamed');
  const roadMat = createOutfitToonMaterial('#4B5164', 'solid_seamed');
  const stripeMat = new THREE.MeshBasicMaterial({ color: new THREE.Color('#FFE066'), toneMapped: false });
  const whiteMat = new THREE.MeshBasicMaterial({ color: new THREE.Color('#FFF8EC'), toneMapped: false });

  const frontSidewalk = new THREE.Mesh(new THREE.BoxGeometry(44, 0.14, 5.2), sidewalkMat);
  frontSidewalk.position.set(0, -0.07, 1.0);
  frontSidewalk.receiveShadow = true;
  root.add(frontSidewalk);

  const curbFront = new THREE.Mesh(new THREE.BoxGeometry(44, 0.16, 0.20), curbMat);
  curbFront.position.set(0, -0.065, -1.62);
  curbFront.receiveShadow = true;
  root.add(curbFront);

  const road = new THREE.Mesh(new THREE.BoxGeometry(44, 0.10, 4.4), roadMat);
  road.position.set(0, -0.11, -3.85);
  road.receiveShadow = true;
  root.add(road);

  for (let x = -14; x <= 14; x += 2.6) {
    const dash = new THREE.Mesh(new THREE.PlaneGeometry(1.3, 0.15), stripeMat);
    dash.rotation.x = -Math.PI * 0.5;
    dash.position.set(x, -0.055, -3.85);
    dash.userData.noOutline = true;
    root.add(dash);
  }

  // Far sidewalk behind the road
  const backSidewalk = new THREE.Mesh(new THREE.BoxGeometry(44, 0.16, 8.0), sidewalkMat);
  backSidewalk.position.set(0, -0.06, -9.8);
  backSidewalk.receiveShadow = true;
  root.add(backSidewalk);

  // Subtle sidewalk paving seams
  for (let x = -12; x <= 12; x += 2.0) {
    const seam = new THREE.Mesh(new THREE.PlaneGeometry(0.04, 4.8), whiteMat);
    seam.rotation.x = -Math.PI * 0.5;
    seam.position.set(x, 0.002, 0.8);
    seam.material = new THREE.MeshBasicMaterial({ color: '#B7A78E', transparent: true, opacity: 0.45, toneMapped: false });
    seam.userData.noOutline = true;
    root.add(seam);
  }

  // 3. Toon Streetlamps along curb
  const poleMat = createOutfitToonMaterial('#34394A', 'solid_seamed');
  const lampGlowMat = new THREE.MeshBasicMaterial({ color: new THREE.Color('#FFF3B0'), toneMapped: false });
  for (const lx of [-5.2, 5.2]) {
    const lamp = new THREE.Group();
    lamp.position.set(lx, 0, -1.42);
    addOutlinedProp(lamp, new THREE.CylinderGeometry(0.055, 0.08, 3.6, 10), poleMat, 0.010, createNormalOutlineMesh, [0, 1.8, 0]);
    addOutlinedProp(lamp, new THREE.BoxGeometry(0.55, 0.09, 0.12), poleMat, 0.008, createNormalOutlineMesh, [lx < 0 ? 0.24 : -0.24, 3.55, 0]);
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.13, 12, 10), lampGlowMat);
    bulb.position.set(lx < 0 ? 0.44 : -0.44, 3.45, 0);
    bulb.userData.noOutline = true;
    lamp.add(bulb);
    root.add(lamp);
  }

  // 4. Foreground Hedge Shrub (Hero ducks beside it in Batch 4 while his bubbles poke cleanly above it!)
  const bushGroup = new THREE.Group();
  bushGroup.position.set(1.55, 0, -0.58);
  const bushMat = createOutfitToonMaterial('#55A65E', 'solid_seamed');
  const potMat = createOutfitToonMaterial('#C46747', 'solid_seamed');
  addOutlinedProp(bushGroup, new THREE.BoxGeometry(0.95, 0.44, 0.56), potMat, 0.012, createNormalOutlineMesh, [0, 0.22, 0]);
  for (const [bx, by, bz, r] of [[-0.26, 0.66, 0.04, 0.28], [0.0, 0.78, -0.02, 0.34], [0.28, 0.66, 0.04, 0.27]]) {
    addOutlinedProp(bushGroup, new THREE.SphereGeometry(r, 12, 10), bushMat, 0.012, createNormalOutlineMesh, [bx, by, bz]);
  }
  root.add(bushGroup);

  // 5. Dynamic Containers filled asynchronously with real CC0 Kenney GLBs (+ immediate procedural fallbacks)
  const buildingsGroup = new THREE.Group();
  const natureGroup = new THREE.Group();
  const car1 = new THREE.Group();
  const car2 = new THREE.Group();
  car1.position.set(-6.0, -0.05, -2.85);
  car2.position.set(7.5, -0.05, -4.75);
  root.add(buildingsGroup, natureGroup, car1, car2);

  // 6. Toby's Cafeteria Lunch Tray + 3 Individually Animated 3D Food Props (for Batch 5-6 drop gag!)
  const trayGroup = new THREE.Group();
  trayGroup.visible = false;
  const trayMat = createOutfitToonMaterial('#3B82C4', 'solid_seamed');
  addOutlinedProp(trayGroup, new THREE.BoxGeometry(0.54, 0.036, 0.36), trayMat, 0.008, createNormalOutlineMesh, [0, 0, 0]);
  root.add(trayGroup);

  const food1 = new THREE.Group();
  const food2 = new THREE.Group();
  const food3 = new THREE.Group();
  food1.visible = false;
  food2.visible = false;
  food3.visible = false;
  root.add(food1, food2, food3);

  // Populate clean procedural fallbacks first (replaced seamlessly if GLBs load)
  const fallbackCar1 = buildFallbackCar('#F5B841', createNormalOutlineMesh);
  const fallbackCar2 = buildFallbackCar('#4D9DE0', createNormalOutlineMesh);
  car1.add(fallbackCar1);
  car2.add(fallbackCar2);

  const fbFood1 = buildFallbackFood('burger', createNormalOutlineMesh);
  const fbFood2 = buildFallbackFood('cup', createNormalOutlineMesh);
  const fbFood3 = buildFallbackFood('donut', createNormalOutlineMesh);
  food1.add(fbFood1);
  food2.add(fbFood2);
  food3.add(fbFood3);

  // Fallback stylized buildings (replaced when Kenney city GLBs load)
  const fbBldColors = ['#F2C98A', '#8AB8E6', '#E8958A', '#9ED2B5', '#D9B8F0', '#F4D47C'];
  const fbBlds = new THREE.Group();
  [-9.5, -5.8, -2.1, 1.8, 5.6, 9.4].forEach((bx, idx) => {
    const h = 4.6 + (idx % 3) * 1.4;
    const mat = createOutfitToonMaterial(fbBldColors[idx % fbBldColors.length], 'solid_seamed');
    addOutlinedProp(fbBlds, new THREE.BoxGeometry(3.1, h, 2.8), mat, 0.020, createNormalOutlineMesh, [bx, h * 0.5, -8.2]);
  });
  buildingsGroup.add(fbBlds);

  let loadedPromise = null;

  async function initAssets() {
    if (loadedPromise) return loadedPromise;
    loadedPromise = (async () => {
      try {
        const resp = await fetch('/assets_manifest.json');
        if (!resp.ok) return;
        const manifest = await resp.json();
        const loader = new GLTFLoader();

        const loadSafe = (url) =>
          url
            ? new Promise((resolve) => {
                loader.load(url, (gltf) => resolve(gltf.scene), undefined, () => resolve(null));
              })
            : Promise.resolve(null);

        // A. Load Kenney City Buildings along far sidewalk
        const cityPool = [
          ...(manifest.apartments || []),
          ...(manifest.suburban || []),
          ...(manifest.skyscrapers || []),
        ];
        if (cityPool.length > 0) {
          const bldSlots = [
            [-9.6, -8.4, 5.8],
            [-6.0, -8.2, 6.8],
            [-2.4, -8.5, 5.4],
            [ 1.4, -8.2, 7.2],
            [ 5.2, -8.5, 5.6],
            [ 9.0, -8.3, 6.4],
          ];
          const loadedBlds = await Promise.all(
            bldSlots.map((_, i) => loadSafe(cityPool[(i * 3) % cityPool.length]))
          );
          if (loadedBlds.some(Boolean)) {
            fbBlds.visible = false;
            loadedBlds.forEach((scn, i) => {
              if (!scn) return;
              const [bx, bz, th] = bldSlots[i];
              const wrap = stylizeGlb(scn, th, true);
              wrap.position.set(bx, 0, bz);
              buildingsGroup.add(wrap);
            });
          }
        }

        // B. Load Kenney Nature Kit Trees & Bushes along sidewalk & plaza
        const naturePool = manifest.nature || [];
        if (naturePool.length > 0) {
          const treeUrlA = pickUrl(naturePool, ['tree_oak', 'tree_simple', 'tree_detailed', 'tree_round', 'tree'], 0);
          const treeUrlB = pickUrl(naturePool, ['tree_pine', 'tree_cone', 'tree_fat', 'tree_tall', 'tree'], 1);
          const bushUrl = pickUrl(naturePool, ['bush', 'plant', 'flower'], 2);
          const [tA, tB, bA] = await Promise.all([loadSafe(treeUrlA), loadSafe(treeUrlB), loadSafe(bushUrl)]);
          const treePlacements = [
            [tA, -7.8, -6.2, 3.0],
            [tB, -3.9, -6.3, 2.7],
            [tA,  3.6, -6.3, 2.9],
            [tB,  7.6, -6.2, 3.1],
            [bA, -3.4, -1.25, 0.85],
            [bA,  3.7, -1.25, 0.85],
          ];
          for (const [src, nx, nz, nh] of treePlacements) {
            if (!src) continue;
            const clone = stylizeGlb(src.clone(true), nh, true);
            clone.position.set(nx, 0, nz);
            natureGroup.add(clone);
          }
        }

        // C. Load Kenney Cars for animated road traffic
        const carPool = manifest.cars || [];
        if (carPool.length > 0) {
          const urlC1 = pickUrl(carPool, ['taxi', 'sedan', 'hatchback'], 0);
          const urlC2 = pickUrl(carPool, ['suv', 'van', 'police', 'sedan'], 1);
          const [c1Scene, c2Scene] = await Promise.all([loadSafe(urlC1), loadSafe(urlC2)]);
          if (c1Scene) {
            fallbackCar1.visible = false;
            const w1 = stylizeGlb(c1Scene, 1.32, true);
            w1.rotation.y = Math.PI * 0.5;
            car1.add(w1);
          }
          if (c2Scene) {
            fallbackCar2.visible = false;
            const w2 = stylizeGlb(c2Scene, 1.38, true);
            w2.rotation.y = -Math.PI * 0.5;
            car2.add(w2);
          }
        }

        // D. Load Kenney Food Kit 3D models onto Toby's Cafeteria Lunch Tray!
        const foodPool = manifest.food || [];
        if (foodPool.length > 0) {
          const uBurger = pickUrl(foodPool, ['burger', 'sandwich', 'hotdog'], 0);
          const uCup = pickUrl(foodPool, ['soda', 'cup', 'drink', 'bottle', 'carton'], 1);
          const uDonut = pickUrl(foodPool, ['donut', 'cupcake', 'cake', 'muffin', 'cookie'], 2);
          const [sB, sC, sD] = await Promise.all([loadSafe(uBurger), loadSafe(uCup), loadSafe(uDonut)]);
          if (sB) {
            fbFood1.visible = false;
            food1.add(stylizeGlb(sB, 0.20, true));
          }
          if (sC) {
            fbFood2.visible = false;
            food2.add(stylizeGlb(sC, 0.24, true));
          }
          if (sD) {
            fbFood3.visible = false;
            food3.add(stylizeGlb(sD, 0.14, true));
          }
        }
      } catch (err) {
        console.warn('[STREET] Optional GLB load warning (fallbacks active):', err?.message || err);
      }
    })();
    return loadedPromise;
  }

  function updateStreetProps(props = {}) {
    if (props.car1X !== undefined) car1.position.x = props.car1X;
    if (props.car2X !== undefined) car2.position.x = props.car2X;

    const tr = props.tray;
    if (tr && tr.visible) {
      trayGroup.visible = true;
      trayGroup.position.set(tr.pos[0], tr.pos[1], tr.pos[2]);
      const r = tr.rot || [0, 0, 0];
      trayGroup.rotation.set(r[0], r[1], r[2]);
    } else {
      trayGroup.visible = false;
    }

    const foods = [
      [food1, props.food1],
      [food2, props.food2],
      [food3, props.food3],
    ];
    for (const [obj, spec] of foods) {
      if (spec && spec.visible) {
        obj.visible = true;
        obj.position.set(spec.pos[0], spec.pos[1], spec.pos[2]);
        const r = spec.rot || [0, 0, 0];
        obj.rotation.set(r[0], r[1], r[2]);
      } else {
        obj.visible = false;
      }
    }
  }

  return { root, initAssets, updateStreetProps };
}
