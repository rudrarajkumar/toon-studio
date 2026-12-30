import * as THREE from 'three';
import { createFaceController12FPS, FACE_CALIBRATION } from './face_engine_12fps.js';

export const LOCKED_INK = '#2B164A';

// Locked base templates cloned for every new script character (never mutates Hero or Female originals)
export const LOCKED_BASE_SPECS = {
  male_base: {
    gender: 'male',
    skinHex: null, // null = locked pure-white TOI cel skin (makeWhiteSkinMat)
    body: { heightScale: 1.0, torsoWidth: 1.0, shoulderScale: 1.0, headScale: [1.0, 1.0, 1.0] },
    faceCalibration: { ...FACE_CALIBRATION },
    faceDetails: null,
    hair: { style: 'parted_dome', color: '#3B2820', accessory: null, accessoryColor: '#E54B6B' },
    outfit: {
      type: 'hoodie', // 'hoodie' | 'tshirt' | 'dress_aline' | 'skirt_top' | 'suit_tie' | 'long_coat' | 'lab_coat'
      primaryColor: '#2E3440',
      secondaryColor: '#D8DEE9',
      accentColor: '#E54B4B',
      pantsColor: '#222633',
      shoeColor: '#1E202B',
      sleeveLength: 'long', // 'long' | 'short'
    },
    accessories: { glasses: null, hat: null, scarf: null }, // glasses: 'round' | 'square' | 'sunglasses'
  },
  female_base: {
    gender: 'female',
    skinHex: null,
    body: { heightScale: 0.96, torsoWidth: 0.92, shoulderScale: 0.90, headScale: [1.0, 1.0, 1.0] },
    faceCalibration: { ...FACE_CALIBRATION },
    faceDetails: null,
    hair: { style: 'long_wavy', color: '#3B241A', accessory: null, accessoryColor: '#E85B7A' },
    outfit: {
      type: 'dress_aline',
      primaryColor: '#D94B6A',
      secondaryColor: '#FFF5F7',
      accentColor: '#F5C451',
      pantsColor: '#2B2F42',
      shoeColor: '#2B164A',
      sleeveLength: 'short',
    },
    accessories: { glasses: null, hat: null, scarf: null },
  },
};

function deepMerge(base, overrides = {}) {
  if (!overrides || typeof overrides !== 'object') return structuredClone(base);
  const out = Array.isArray(base) ? [...base] : { ...base };
  for (const [k, v] of Object.entries(overrides)) {
    if (v && typeof v === 'object' && !Array.isArray(v) && base[k] && typeof base[k] === 'object') {
      out[k] = deepMerge(base[k], v);
    } else {
      out[k] = v;
    }
  }
  return out;
}

// Clone a locked base character and apply any script-described tweaks
export function cloneCharacterSpec(basePreset = 'male_base', scriptTweaks = {}) {
  const base = LOCKED_BASE_SPECS[basePreset] || LOCKED_BASE_SPECS.male_base;
  const spec = deepMerge(base, scriptTweaks);
  // Protect Hero's exclusive white cowlick hair unless explicitly flagged as hero
  if (!spec.allowHeroHair && spec.hair?.style === 'hero_white_cowlick') {
    spec.hair.style = spec.gender === 'female' ? 'long_wavy' : 'parted_dome';
  }
  return spec;
}

// Crisp 2-band matte TOI cel material for outfits, dresses, and hairstyles
export function makeCleanToonMat(hex, shadowShift = 0.72) {
  const baseCol = new THREE.Color(hex);
  const shadowCol = baseCol.clone().multiplyScalar(shadowShift);
  // Slight cool purple tint in shadows to harmonize with #2B164A outlines
  shadowCol.lerp(new THREE.Color('#3A285C'), 0.14);

  const mat = new THREE.MeshToonMaterial({ color: baseCol });
  mat.onBeforeCompile = (shader) => {
    const marker = '#include <opaque_fragment>';
    if (!shader.fragmentShader.includes(marker)) return;
    shader.fragmentShader = shader.fragmentShader.replace(
      marker,
      `${marker}
      vec3 celKeyDir = normalize(vec3(-0.45, 0.72, 0.52));
      float celDot = dot(normalize(normal), celKeyDir);
      float celBand = smoothstep(0.02, 0.10, celDot);
      gl_FragColor.rgb = mix(
        vec3(${shadowCol.r.toFixed(3)}, ${shadowCol.g.toFixed(3)}, ${shadowCol.b.toFixed(3)}),
        vec3(${baseCol.r.toFixed(3)}, ${baseCol.g.toFixed(3)}, ${baseCol.b.toFixed(3)}),
        celBand
      );
      `
    );
  };
  mat.customProgramCacheKey = () => `clean_toon_${hex}_${shadowShift}`;
  return mat;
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

// Script-driven Hair Library (matte cel-shaded + #2B164A outline — never melts into white head)
export function buildScriptHair(hairSpec, headR, createNormalOutlineMesh, headCenterY = 0.202) {
  const g = new THREE.Group();
  g.name = `script_hair_${hairSpec.style}`;
  g.position.y = headCenterY;
  if (!hairSpec || hairSpec.style === 'bald') return g;

  const mat = makeCleanToonMat(hairSpec.color || '#3B2820', 0.68);
  const t = headR * 0.028;
  const style = hairSpec.style;

  // Base crown cap fitted to marshmallow head (HEAD_RX=0.214, HEAD_RY=0.200, HEAD_RZ=0.204)
  const capGeom = new THREE.SphereGeometry(headR * 1.045, 28, 20, 0, Math.PI * 2, 0, Math.PI * 0.46);
  capGeom.scale(1.07, 1.02, 1.04);

  if (style === 'long_straight' || style === 'long_wavy') {
    addOutlined(g, capGeom, mat, t, createNormalOutlineMesh, [0, headR * 0.10, -headR * 0.04]);
    // Soft side-parted bangs framing forehead cleanly above eyebrows
    const bangL = new THREE.SphereGeometry(headR * 0.44, 18, 14);
    const bangR = new THREE.SphereGeometry(headR * 0.48, 18, 14);
    addOutlined(g, bangL, mat, t, createNormalOutlineMesh, [-headR * 0.42, headR * 0.72, headR * 0.50], [0, 0, 0.25], [1.1, 0.55, 0.62]);
    addOutlined(g, bangR, mat, t, createNormalOutlineMesh, [ headR * 0.36, headR * 0.74, headR * 0.53], [0, 0, -0.22], [1.25, 0.53, 0.62]);

    // Back curtain cascading past shoulders behind head (-Z)
    const backLen = headR * 2.15;
    const backGeom = new THREE.CylinderGeometry(headR * 0.96, headR * 1.12, backLen, 20, 4, false, Math.PI * 0.55, Math.PI * 0.90);
    addOutlined(g, backGeom, mat, t, createNormalOutlineMesh, [0, -headR * 0.85, -headR * 0.18], [0, Math.PI, 0]);

    // Two sleek front-side framing locks
    const sideGeom = new THREE.CapsuleGeometry(headR * 0.20, headR * 1.15, 8, 12);
    addOutlined(g, sideGeom, mat, t, createNormalOutlineMesh, [-headR * 0.94, -headR * 0.32, headR * 0.04], [0, 0, -0.10]);
    addOutlined(g, sideGeom, mat, t, createNormalOutlineMesh, [ headR * 0.94, -headR * 0.32, headR * 0.04], [0, 0,  0.10]);

    if (style === 'long_wavy') {
      const waveBall = new THREE.SphereGeometry(headR * 0.34, 16, 12);
      addOutlined(g, waveBall, mat, t, createNormalOutlineMesh, [-headR * 0.96, -headR * 1.05, -headR * 0.06], null, [0.95, 1.15, 0.85]);
      addOutlined(g, waveBall, mat, t, createNormalOutlineMesh, [ headR * 0.96, -headR * 1.05, -headR * 0.06], null, [0.95, 1.15, 0.85]);
    }
  } else if (style === 'bob_cut') {
    addOutlined(g, capGeom, mat, t, createNormalOutlineMesh, [0, headR * 0.10, -headR * 0.03]);
    const bobCurtain = new THREE.CylinderGeometry(headR * 1.04, headR * 1.12, headR * 1.15, 22, 1, false, Math.PI * 0.52, Math.PI * 0.96);
    addOutlined(g, bobCurtain, mat, t, createNormalOutlineMesh, [0, -headR * 0.22, -headR * 0.10], [0, Math.PI, 0]);
    const fringe = new THREE.SphereGeometry(headR * 0.52, 18, 12);
    addOutlined(g, fringe, mat, t, createNormalOutlineMesh, [0, headR * 0.76, headR * 0.56], null, [1.55, 0.45, 0.55]);
  } else if (style === 'ponytail') {
    addOutlined(g, capGeom, mat, t, createNormalOutlineMesh, [0, headR * 0.10, -headR * 0.04]);
    const bang = new THREE.SphereGeometry(headR * 0.46, 16, 12);
    addOutlined(g, bang, mat, t, createNormalOutlineMesh, [headR * 0.22, headR * 0.76, headR * 0.55], [0, 0, -0.18], [1.35, 0.46, 0.55]);
    const tie = new THREE.TorusGeometry(headR * 0.22, headR * 0.07, 10, 18);
    addOutlined(g, tie, makeCleanToonMat(hairSpec.accessoryColor || '#E85B7A'), t * 0.8, createNormalOutlineMesh, [0, headR * 0.48, -headR * 1.02], [0.4, 0, 0]);
    const tail = new THREE.CapsuleGeometry(headR * 0.26, headR * 1.15, 10, 14);
    addOutlined(g, tail, mat, t, createNormalOutlineMesh, [0, -headR * 0.12, -headR * 1.28], [0.28, 0, 0]);
  } else if (style === 'twin_pigtails') {
    addOutlined(g, capGeom, mat, t, createNormalOutlineMesh, [0, headR * 0.10, -headR * 0.03]);
    const puff = new THREE.CapsuleGeometry(headR * 0.24, headR * 0.92, 10, 14);
    addOutlined(g, puff, mat, t, createNormalOutlineMesh, [-headR * 1.18, -headR * 0.08, -headR * 0.12], [0, 0, -0.22]);
    addOutlined(g, puff, mat, t, createNormalOutlineMesh, [ headR * 1.18, -headR * 0.08, -headR * 0.12], [0, 0,  0.22]);
  } else if (style === 'swept_bun') {
    addOutlined(g, capGeom, mat, t, createNormalOutlineMesh, [0, headR * 0.10, -headR * 0.02]);
    const bun = new THREE.SphereGeometry(headR * 0.44, 18, 14);
    addOutlined(g, bun, mat, t, createNormalOutlineMesh, [0, headR * 1.08, -headR * 0.42]);
  } else if (style === 'spiky_short') {
    addOutlined(g, capGeom, mat, t, createNormalOutlineMesh, [0, headR * 0.10, -headR * 0.04]);
    const spikeCoords = [
      [-0.45, 0.98, 0.28,  0.38],
      [-0.12, 1.10, 0.34,  0.10],
      [ 0.26, 1.06, 0.30, -0.24],
      [ 0.56, 0.90, 0.18, -0.52],
    ];
    for (const [sx, sy, sz, rz] of spikeCoords) {
      const cone = new THREE.ConeGeometry(headR * 0.24, headR * 0.62, 14);
      addOutlined(g, cone, mat, t, createNormalOutlineMesh, [headR * sx, headR * sy, headR * sz], [0.18, 0, rz]);
    }
  } else if (style === 'curly_afro') {
    const puffCoords = [
      [0, 0.96, -0.04, 0.56], [-0.58, 0.78, 0.04, 0.46], [0.58, 0.78, 0.04, 0.46],
      [-0.84, 0.36, -0.08, 0.40], [0.84, 0.36, -0.08, 0.40], [0, 0.84, -0.55, 0.50],
    ];
    for (const [px, py, pz, pr] of puffCoords) {
      const puff = new THREE.SphereGeometry(headR * pr, 16, 12);
      addOutlined(g, puff, mat, t, createNormalOutlineMesh, [headR * px, headR * py, headR * pz]);
    }
  } else {
    // 'parted_dome' default clean male hair
    addOutlined(g, capGeom, mat, t, createNormalOutlineMesh, [0, headR * 0.10, -headR * 0.03]);
    const puffL = new THREE.SphereGeometry(headR * 0.48, 18, 14);
    const puffR = new THREE.SphereGeometry(headR * 0.52, 18, 14);
    addOutlined(g, puffL, mat, t, createNormalOutlineMesh, [-headR * 0.38, headR * 0.82, headR * 0.36], null, [1.15, 0.62, 0.85]);
    addOutlined(g, puffR, mat, t, createNormalOutlineMesh, [ headR * 0.36, headR * 0.84, headR * 0.36], null, [1.20, 0.65, 0.85]);
  }

  // Optional hair headband or bow
  if (hairSpec.accessory === 'headband') {
    const band = new THREE.TorusGeometry(headR * 1.07, headR * 0.065, 10, 28, Math.PI);
    addOutlined(g, band, makeCleanToonMat(hairSpec.accessoryColor || '#E85B7A'), t * 0.7, createNormalOutlineMesh, [0, headR * 0.14, headR * 0.12], [-0.28, 0, 0]);
  } else if (hairSpec.accessory === 'bow') {
    const bowMat = makeCleanToonMat(hairSpec.accessoryColor || '#E85B7A');
    const wing = new THREE.ConeGeometry(headR * 0.20, headR * 0.40, 12);
    addOutlined(g, wing, bowMat, t * 0.7, createNormalOutlineMesh, [headR * 0.46, headR * 1.02, headR * 0.46], [0, 0, 1.35]);
    addOutlined(g, wing, bowMat, t * 0.7, createNormalOutlineMesh, [headR * 0.76, headR * 0.96, headR * 0.46], [0, 0, -1.75]);
  }

  return g;
}

// Script-driven Dress / Suit / Coat / Casual Outfit Overlay applied onto the cloned torso group
export function applyScriptOutfit(charObj, outfitSpec, headR, createNormalOutlineMesh, torsoCenterY = 0.22) {
  const matPrimary = makeCleanToonMat(outfitSpec.primaryColor || '#2E3440');
  const matSecondary = makeCleanToonMat(outfitSpec.secondaryColor || '#FFFFFF');
  const matAccent = makeCleanToonMat(outfitSpec.accentColor || '#E54B4B');
  const matPants = makeCleanToonMat(outfitSpec.pantsColor || '#222633');
  const t = headR * 0.030;

  // Recolor base torso/sleeves/pants meshes cleanly if exposed by rig
  if (charObj.parts?.torsoMesh) charObj.parts.torsoMesh.material = matPrimary;
  if (charObj.parts?.armMeshes) {
    for (const m of charObj.parts.armMeshes) m.material = matPrimary;
  }
  if (charObj.parts?.legMeshes) {
    for (const m of charObj.parts.legMeshes) m.material = matPants;
  }

  // Remove old hoodie drawstrings/emblem when switching away from hoodie
  if (outfitSpec.type !== 'hoodie' && charObj.parts?.hoodieDetails) {
    charObj.parts.hoodieDetails.visible = false;
  }

  const outfitGroup = new THREE.Group();
  outfitGroup.name = `script_outfit_${outfitSpec.type}`;
  outfitGroup.position.y = torsoCenterY;
  const parent = charObj.parts?.torsoGroup || charObj.torso || charObj.group;

  if (outfitSpec.type === 'dress_aline' || outfitSpec.type === 'skirt_top') {
    // Flared A-line skirt + waist belt + crisp collar
    const skirtH = outfitSpec.type === 'dress_aline' ? headR * 1.42 : headR * 1.05;
    const skirtMat = outfitSpec.type === 'dress_aline' ? matPrimary : matPants;
    const skirtGeom = new THREE.CylinderGeometry(headR * 0.62, headR * 1.08, skirtH, 24);
    addOutlined(outfitGroup, skirtGeom, skirtMat, t, createNormalOutlineMesh, [0, -headR * 0.72, 0]);

    const beltGeom = new THREE.CylinderGeometry(headR * 0.72, headR * 0.72, headR * 0.16, 22);
    addOutlined(outfitGroup, beltGeom, matAccent, t * 0.85, createNormalOutlineMesh, [0, -headR * 0.18, 0]);

    const collarGeom = new THREE.TorusGeometry(headR * 0.36, headR * 0.085, 10, 22);
    addOutlined(outfitGroup, collarGeom, matSecondary, t * 0.75, createNormalOutlineMesh, [0, headR * 0.76, headR * 0.02], [Math.PI * 0.5, 0, 0]);
  } else if (outfitSpec.type === 'suit_tie') {
    // Crisp white shirt V-front + bold tie + jacket lapels
    const shirtGeom = new THREE.ConeGeometry(headR * 0.28, headR * 0.72, 4);
    addOutlined(outfitGroup, shirtGeom, matSecondary, t * 0.75, createNormalOutlineMesh, [0, headR * 0.28, headR * 0.42], [Math.PI, Math.PI * 0.25, 0], [1.0, 1.0, 0.25]);

    const tieGeom = new THREE.BoxGeometry(headR * 0.14, headR * 0.74, headR * 0.08);
    addOutlined(outfitGroup, tieGeom, matAccent, t * 0.75, createNormalOutlineMesh, [0, headR * 0.04, headR * 0.50]);

    const lapelGeom = new THREE.BoxGeometry(headR * 0.16, headR * 0.78, headR * 0.10);
    addOutlined(outfitGroup, lapelGeom, matPrimary, t * 0.8, createNormalOutlineMesh, [-headR * 0.22, headR * 0.20, headR * 0.46], [0, 0, -0.20]);
    addOutlined(outfitGroup, lapelGeom, matPrimary, t * 0.8, createNormalOutlineMesh, [ headR * 0.22, headR * 0.20, headR * 0.46], [0, 0,  0.20]);
  } else if (outfitSpec.type === 'long_coat' || outfitSpec.type === 'lab_coat') {
    const coatMat = outfitSpec.type === 'lab_coat' ? makeCleanToonMat('#F4F6FA', 0.84) : matPrimary;
    const coatTail = new THREE.CylinderGeometry(headR * 0.64, headR * 0.86, headR * 1.55, 22, 1, false, Math.PI * 0.24, Math.PI * 1.52);
    addOutlined(outfitGroup, coatTail, coatMat, t, createNormalOutlineMesh, [0, -headR * 0.62, -headR * 0.02]);

    const collar = new THREE.TorusGeometry(headR * 0.40, headR * 0.11, 10, 22);
    addOutlined(outfitGroup, collar, coatMat, t * 0.8, createNormalOutlineMesh, [0, headR * 0.74, 0], [Math.PI * 0.5, 0, 0]);
  } else if (outfitSpec.type === 'tshirt') {
    const neckRim = new THREE.TorusGeometry(headR * 0.36, headR * 0.07, 10, 20);
    addOutlined(outfitGroup, neckRim, matSecondary, t * 0.75, createNormalOutlineMesh, [0, headR * 0.78, 0.02], [Math.PI * 0.5, 0, 0]);
  }

  parent.add(outfitGroup);
  return outfitGroup;
}

// Optional head/neck accessories (glasses, sunglasses, scarf)
export function applyScriptAccessories(headGroup, torsoGroup, accSpec, headR, createNormalOutlineMesh, headCenterY = 0.202, torsoCenterY = 0.22) {
  if (!accSpec) return;
  const t = headR * 0.022;

  if (accSpec.glasses) {
    const g = new THREE.Group();
    g.name = `script_glasses_${accSpec.glasses}`;
    g.position.y = headCenterY;
    const frameMat = new THREE.MeshBasicMaterial({ color: LOCKED_INK, toneMapped: false });
    const isSun = accSpec.glasses === 'sunglasses';
    const lensMat = new THREE.MeshBasicMaterial({
      color: isSun ? '#1A132A' : '#FFFFFF',
      transparent: !isSun,
      opacity: isSun ? 0.94 : 0.14,
      toneMapped: false,
    });

    for (const side of [-1, 1]) {
      const gx = side * headR * 0.38;
      const gy = headR * 0.02;
      const gz = headR * 1.07;
      if (accSpec.glasses === 'square') {
        const fw = headR * 0.46;
        const fh = headR * 0.34;
        const bt = headR * 0.044;
        const hBar = new THREE.BoxGeometry(fw + bt, bt, bt);
        const vBar = new THREE.BoxGeometry(bt, fh + bt, bt);
        const top = new THREE.Mesh(hBar, frameMat); top.position.set(gx, gy + fh * 0.5, gz); g.add(top);
        const bot = new THREE.Mesh(hBar, frameMat); bot.position.set(gx, gy - fh * 0.5, gz); g.add(bot);
        const lft = new THREE.Mesh(vBar, frameMat); lft.position.set(gx - fw * 0.5, gy, gz); g.add(lft);
        const rgt = new THREE.Mesh(vBar, frameMat); rgt.position.set(gx + fw * 0.5, gy, gz); g.add(rgt);
      } else {
        const rim = new THREE.TorusGeometry(headR * 0.23, headR * 0.036, 10, 24);
        const rimMesh = new THREE.Mesh(rim, frameMat);
        rimMesh.position.set(gx, gy, gz);
        g.add(rimMesh);
      }

      const lensGeom = accSpec.glasses === 'square'
        ? new THREE.PlaneGeometry(headR * 0.42, headR * 0.30)
        : new THREE.CircleGeometry(headR * 0.21, 20);
      const lens = new THREE.Mesh(lensGeom, lensMat);
      lens.position.set(gx, gy, gz + headR * 0.01);
      g.add(lens);
    }

    const bridge = new THREE.BoxGeometry(headR * 0.26, headR * 0.05, headR * 0.05);
    const bridgeMesh = new THREE.Mesh(bridge, frameMat);
    bridgeMesh.position.set(0, headR * 0.04, headR * 1.08);
    g.add(bridgeMesh);
    headGroup.add(g);
  }

  if (accSpec.scarf) {
    const scarfMat = makeCleanToonMat(accSpec.scarf);
    const sg = new THREE.Group();
    sg.name = 'script_scarf';
    sg.position.y = torsoCenterY;
    const ring = new THREE.TorusGeometry(headR * 0.44, headR * 0.14, 12, 24);
    addOutlined(sg, ring, scarfMat, t, createNormalOutlineMesh, [0, headR * 0.62, 0.02], [Math.PI * 0.5, 0, 0]);
    const tail = new THREE.BoxGeometry(headR * 0.22, headR * 0.68, headR * 0.10);
    addOutlined(sg, tail, scarfMat, t, createNormalOutlineMesh, [headR * 0.22, headR * 0.24, headR * 0.46], [0, 0, -0.14]);
    torsoGroup.add(sg);
  }
}

// Master Cloner: copies locked base character and tweaks face, head shape, body, hair, dress, and accessories
export function createScriptCharacter(basePreset, scriptTweaks, deps) {
  const {
    createCharacter,
    createNormalOutlineMesh,
    createFullFaceOverlayMesh,
    headR = 0.200,
    headCenterY = 0.202,
    torsoCenterY = 0.22,
  } = deps;
  const spec = cloneCharacterSpec(basePreset, scriptTweaks);

  // 1. Clone base locked character rig (inherits #2B164A normal-extruded outlines & pure-white cel skin)
  const charObj = createCharacter({
    gender: spec.gender,
    hairStyle: 'bald', // replaced cleanly by buildScriptHair below
    hasHoodie: spec.outfit.type === 'hoodie',
    outfitColor: spec.outfit.primaryColor,
    pantsColor: spec.outfit.pantsColor,
  });

  // 2. Apply custom body & facial head-structure scaling
  charObj.group.scale.setScalar(spec.body.heightScale || 1.0);
  const headGroup = charObj.parts?.headGroup || charObj.head;
  const torsoGroup = charObj.parts?.torsoGroup || charObj.torso || charObj.group;

  if (headGroup && spec.body.headScale) {
    const [hx, hy, hz] = spec.body.headScale;
    headGroup.scale.set(hx, hy, hz);
  }
  if (torsoGroup && spec.body.torsoWidth && spec.body.torsoWidth !== 1.0) {
    torsoGroup.scale.x *= spec.body.torsoWidth;
  }

  // 3. Wire script-calibrated face controller (retains locked 4-way eye gaze + 12 expressions + optional facial details)
  const faceCtrl = createFaceController12FPS(1024, spec.faceCalibration, spec.gender);
  const baseUpdate = faceCtrl.update;
  faceCtrl.update = (presetName = 'neutral', overrides = {}) =>
    baseUpdate(presetName, {
      gender: spec.gender,
      faceDetails: spec.faceDetails ? { hairColor: spec.hair.color, ...spec.faceDetails } : null,
      ...overrides,
    });
  faceCtrl.update('neutral');

  if (charObj.parts?.faceOverlay) {
    charObj.parts.faceOverlay.material.map = faceCtrl.texture;
    charObj.parts.faceOverlay.material.needsUpdate = true;
  } else if (headGroup && createFullFaceOverlayMesh) {
    const overlay = createFullFaceOverlayMesh(headR, faceCtrl.texture);
    headGroup.add(overlay);
  }
  charObj.faceCtrl = faceCtrl;

  // 4. Attach script hair, dress/outfit, and accessories
  if (headGroup) {
    headGroup.add(buildScriptHair(spec.hair, headR, createNormalOutlineMesh, headCenterY));
  }
  applyScriptOutfit(charObj, spec.outfit, headR, createNormalOutlineMesh, torsoCenterY);
  if (headGroup) {
    applyScriptAccessories(headGroup, torsoGroup, spec.accessories, headR, createNormalOutlineMesh, headCenterY, torsoCenterY);
  }

  charObj.spec = spec;
  return charObj;
}
