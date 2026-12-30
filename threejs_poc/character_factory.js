import * as THREE from 'three';
import { createFaceController12FPS, FACE_CALIBRATION } from './face_engine_12fps.js';
import {
  buildSculptedHairV2,
  buildFittedGlassesV2,
  buildFacialPropsV2,
} from './hair_and_props_v2.js';
import {
  createOutfitToonMaterial,
  createTorsoFrontArtShell,
  buildDetailedShoeV2,
  buildWristCuffV2,
} from './outfit_engine_v2.js';

export const LOCKED_INK = '#2B164A';

// Part 3: Selectable Body Silhouette Builds (normalized cleanly to Hero's 1.74m standard height)
export const SILHOUETTE_BUILDS = {
  standard: {
    heightScale: 1.00,
    torsoScale: [1.00, 1.00, 1.00],
    shoulderSpread: 1.00,
    armScale: [1.00, 1.00, 1.00],
    legScale: [1.00, 1.00, 1.00],
    headScale: [1.00, 1.00, 1.00],
    shoulderPads: false,
  },
  slim: {
    heightScale: 0.96,
    torsoScale: [0.91, 1.00, 0.93],
    shoulderSpread: 0.92,
    armScale: [0.91, 1.00, 0.91],
    legScale: [0.93, 1.00, 0.93],
    headScale: [0.98, 1.00, 0.98],
    shoulderPads: false,
  },
  buff_broad: {
    heightScale: 1.08,
    torsoScale: [1.32, 1.04, 1.18],
    shoulderSpread: 1.28,
    armScale: [1.36, 1.02, 1.30],
    legScale: [1.14, 1.02, 1.12],
    headScale: [1.02, 0.98, 1.02],
    shoulderPads: true,
  },
  short_round: {
    heightScale: 0.87,
    torsoScale: [1.15, 0.93, 1.16],
    shoulderSpread: 1.08,
    armScale: [1.03, 0.92, 1.03],
    legScale: [1.04, 0.88, 1.04],
    headScale: [1.05, 1.02, 1.05],
    shoulderPads: false,
  },
  kid_pear: {
    heightScale: 0.79,
    torsoScale: [1.18, 0.94, 1.18],
    shoulderSpread: 1.04,
    armScale: [0.96, 0.90, 0.96],
    legScale: [0.96, 0.86, 0.96],
    headScale: [1.15, 1.13, 1.15],
    shoulderPads: false,
  },
};

export const HEAD_SHAPES = {
  round:      [1.00, 1.00, 1.00],
  square_jaw: [1.13, 0.92, 1.05],
  tall_oval:  [0.93, 1.07, 0.96],
};

// Locked base templates cloned for every new script character (never mutates Hero or Female originals)
export const LOCKED_BASE_SPECS = {
  male_base: {
    gender: 'male',
    skinHex: null, // null = locked pure-white TOI cel skin (makeWhiteSkinMat)
    body: { build: 'standard', headShape: 'round' },
    faceCalibration: { ...FACE_CALIBRATION },
    faceDetails: null,
    hair: { style: 'parted_dome', color: '#3B2820', accessory: null, accessoryColor: '#E54B6B' },
    outfit: {
      type: 'hoodie', // 'hoodie' | 'tshirt' | 'dress_aline' | 'skirt_top' | 'suit_tie' | 'suit_tux' | 'long_coat' | 'lab_coat'
      primaryColor: '#2E3440',
      secondaryColor: '#D8DEE9',
      accentColor: '#E54B4B',
      pantsColor: '#222633',
      shoeColor: '#1E202B',
      sleeveLength: 'long',
    },
    accessories: { glasses: null, hat: null, scarf: null },
  },
  female_base: {
    gender: 'female',
    skinHex: null,
    body: { build: 'slim', headShape: 'round' },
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

export function resolveBodyBuild(bodySpec = {}) {
  const buildName = bodySpec.build || 'standard';
  const preset = SILHOUETTE_BUILDS[buildName] || SILHOUETTE_BUILDS.standard;
  const shapeMul = HEAD_SHAPES[bodySpec.headShape || 'round'] || HEAD_SHAPES.round;

  const baseTorso = bodySpec.torsoScale || preset.torsoScale;
  const tx = (bodySpec.torsoWidth ?? 1.0) * baseTorso[0];
  const ty = baseTorso[1];
  const tz = baseTorso[2];

  const baseHead = bodySpec.headScale || preset.headScale;
  const headScale = [
    baseHead[0] * shapeMul[0],
    baseHead[1] * shapeMul[1],
    baseHead[2] * shapeMul[2],
  ];

  return {
    buildName,
    heightScale: bodySpec.heightScale ?? preset.heightScale,
    torsoScale: [tx, ty, tz],
    shoulderSpread: (bodySpec.shoulderScale ?? 1.0) * preset.shoulderSpread,
    armScale: bodySpec.armScale || preset.armScale,
    legScale: bodySpec.legScale || preset.legScale,
    headScale,
    shoulderPads: bodySpec.shoulderPads ?? preset.shoulderPads,
  };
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

// Crisp 2-band matte TOI cel material for accessories
export function makeCleanToonMat(hex, shadowShift = 0.72) {
  const baseCol = new THREE.Color(hex);
  const shadowCol = baseCol.clone().multiplyScalar(shadowShift);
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

// Legacy alias kept for backward compatibility
export function buildScriptHair(hairSpec, headR, createNormalOutlineMesh, headCenterY = 0.202) {
  const g = buildSculptedHairV2(hairSpec, headR, createNormalOutlineMesh);
  g.position.y = headCenterY;
  return g;
}

// Apply Part 3 body & head silhouette scaling cleanly without distorting hands, shoes, or face overlays
export function applyBodySilhouette(charObj, bodyResolved, matPrimary, headR, createNormalOutlineMesh) {
  const [tx, ty, tz] = bodyResolved.torsoScale;
  const [ax, ay, az] = bodyResolved.armScale;
  const [lx, ly, lz] = bodyResolved.legScale;
  const [hx, hy, hz] = bodyResolved.headScale;

  const headGroup = charObj.parts?.headGroup || charObj.pivots?.head;
  const hip = charObj.parts?.torsoGroup || charObj.pivots?.hip;

  // 1. Scale torso mesh independently (do NOT scale hip, which would distort head & hands)
  if (charObj.parts?.torsoMesh) {
    charObj.parts.torsoMesh.scale.set(tx, ty, tz);
  }
  if (charObj.parts?.hoodieDetails) {
    charObj.parts.hoodieDetails.scale.set(tx, ty, tz);
  }

  // 2. Align neck/head to scaled torso height & apply head silhouette shape
  if (headGroup) {
    headGroup.position.y = 0.388 * ty;
    headGroup.scale.set(hx, hy, hz);
  }

  // 3. Reposition shoulders & scale arms while keeping hands/cuffs cleanly proportioned
  const armMounts = charObj.parts?.armMounts || [];
  const sideSigns = [1, -1];
  armMounts.forEach((mount, i) => {
    const armGroup = mount?.parent;
    if (!armGroup) return;
    const sx = sideSigns[i] ?? (armGroup.position.x >= 0 ? 1 : -1);
    armGroup.position.set(sx * 0.154 * bodyResolved.shoulderSpread, 0.330 * ty, 0);
    armGroup.scale.set(ax, ay, az);
    const handBoost = bodyResolved.buildName === 'buff_broad' ? 1.12 : 1.0;
    mount.scale.set(handBoost / ax, handBoost / ay, handBoost / az);

    if (bodyResolved.shoulderPads && hip && matPrimary) {
      const padGeom = new THREE.SphereGeometry(0.056, 14, 12);
      addOutlined(
        hip,
        padGeom,
        matPrimary,
        headR * 0.028,
        createNormalOutlineMesh,
        [sx * 0.154 * bodyResolved.shoulderSpread, 0.326 * ty, 0],
        null,
        [1.12, 1.18, 1.08]
      );
    }
  });

  // 4. Scale legs & keep shoes planted flush on y = 0 with zero squashing
  const legMounts = charObj.parts?.legMounts || [];
  legMounts.forEach((mount, i) => {
    const legGroup = mount?.parent;
    if (!legGroup) return;
    const sx = sideSigns[i] ?? (legGroup.position.x >= 0 ? 1 : -1);
    const hipSpread = Math.max(0.95, tx * 0.94);
    legGroup.position.set(sx * 0.066 * hipSpread, 0.015, 0);
    legGroup.scale.set(lx, ly, lz);
    const shoeScale = bodyResolved.buildName === 'buff_broad' ? 1.08 : 1.0;
    mount.scale.set(shoeScale / lx, shoeScale / ly, shoeScale / lz);
  });

  if (hip) {
    hip.position.y = 0.435 * ly + 0.055;
  }
}

// Script-driven Dress / Suit / Coat / Casual Outfit Overlay applied onto the cloned torso group
export function applyScriptOutfit(charObj, outfitSpec, headR, createNormalOutlineMesh, torsoCenterY = 0.22, bodyResolved = null) {
  const b = bodyResolved || resolveBodyBuild({});
  const [tx, ty, tz] = b.torsoScale;

  const type = outfitSpec.type || 'hoodie';
  const fabricType =
    outfitSpec.fabric ||
    (type === 'suit_tie' || type === 'suit_tux'
      ? 'pinstripe'
      : type === 'hoodie'
        ? 'hoodie_fleece'
        : type === 'long_coat' || type === 'cardigan'
          ? 'knit'
          : 'solid_seamed');

  const matPrimary = createOutfitToonMaterial(outfitSpec.primaryColor || '#2E3440', fabricType, outfitSpec.accentColor || '#FFFFFF');
  const matSecondary = createOutfitToonMaterial(outfitSpec.secondaryColor || '#FFFFFF', 'solid_seamed');
  const matAccent = createOutfitToonMaterial(outfitSpec.accentColor || '#E54B4B', 'solid_seamed');
  const matPants = createOutfitToonMaterial(
    outfitSpec.pantsColor || '#222633',
    type === 'suit_tie' || type === 'suit_tux' ? 'pinstripe' : 'solid_seamed'
  );
  const t = headR * 0.030;

  // Recolor base torso/sleeves/pants meshes with illustrated rim-lit cloth material
  if (charObj.parts?.torsoMesh) charObj.parts.torsoMesh.material = matPrimary;
  if (charObj.parts?.armMeshes) {
    for (const m of charObj.parts.armMeshes) m.material = matPrimary;
  }
  if (charObj.parts?.legMeshes) {
    for (const m of charObj.parts.legMeshes) m.material = matPants;
  }

  // Apply Part 3 body silhouette (including muscular shoulder pads when buff_broad)
  applyBodySilhouette(charObj, b, matPrimary, headR, createNormalOutlineMesh);

  // Hide legacy hoodie drawstrings/pocket when switching away from hoodie
  if (type !== 'hoodie' && charObj.parts?.hoodieDetails) {
    charObj.parts.hoodieDetails.visible = false;
  }

  const parent = charObj.parts?.torsoGroup || charObj.torso || charObj.group;

  // Crisp curved front-only illustrated torso art aligned cleanly to scaled torso
  const frontArt = createTorsoFrontArtShell(0.105, 0.110, 0.335, outfitSpec);
  frontArt.position.set(0, 0.195 * ty, 0);
  frontArt.scale.set(1.44 * tx, ty, 0.90 * tz);
  frontArt.userData.noOutline = true;
  parent.add(frontArt);

  const outfitGroup = new THREE.Group();
  outfitGroup.name = `script_outfit_${type}`;
  outfitGroup.position.y = torsoCenterY * ty;
  outfitGroup.scale.set(tx, ty, tz);

  if (type === 'dress_aline' || type === 'skirt_top') {
    // 3D flared A-line skirt tucked below waist + crisp 3D gold belt & buckle sitting cleanly OVER the skirt!
    const skirtH = type === 'dress_aline' ? headR * 1.42 : headR * 1.05;
    const skirtMat = type === 'dress_aline' ? matPrimary : matPants;
    const skirtGeom = new THREE.CylinderGeometry(headR * 0.62, headR * 1.08, skirtH, 24);
    addOutlined(outfitGroup, skirtGeom, skirtMat, t, createNormalOutlineMesh, [0, -headR * 0.78, 0]);

    // Visible 3D outlined waist ribbon wrapping cleanly outside skirt waist
    const beltGeom = new THREE.CylinderGeometry(headR * 0.66, headR * 0.70, headR * 0.16, 24);
    addOutlined(outfitGroup, beltGeom, matAccent, t * 0.75, createNormalOutlineMesh, [0, -headR * 0.14, 0]);

    // Crisp 3D outlined center belt buckle
    const buckleMat = createOutfitToonMaterial('#FFF3B8', 'solid_seamed');
    const buckleGeom = new THREE.BoxGeometry(headR * 0.24, headR * 0.21, headR * 0.08);
    addOutlined(outfitGroup, buckleGeom, buckleMat, t * 0.65, createNormalOutlineMesh, [0, -headR * 0.14, headR * 0.68]);

    const collarGeom = new THREE.TorusGeometry(headR * 0.36, headR * 0.080, 10, 22);
    addOutlined(outfitGroup, collarGeom, matSecondary, t * 0.72, createNormalOutlineMesh, [0, headR * 0.76, 0.01], [Math.PI * 0.5, 0, 0]);
  } else if (type === 'long_coat' || type === 'lab_coat') {
    const coatMat = type === 'lab_coat' ? createOutfitToonMaterial('#F4F6FA', 'solid_seamed') : matPrimary;
    const coatTail = new THREE.CylinderGeometry(headR * 0.64, headR * 0.86, headR * 1.55, 22, 1, false, Math.PI * 0.24, Math.PI * 1.52);
    addOutlined(outfitGroup, coatTail, coatMat, t, createNormalOutlineMesh, [0, -headR * 0.62, -headR * 0.02]);

    const collar = new THREE.TorusGeometry(headR * 0.40, headR * 0.105, 10, 22);
    addOutlined(outfitGroup, collar, coatMat, t * 0.78, createNormalOutlineMesh, [0, headR * 0.74, 0], [Math.PI * 0.5, 0, 0]);
  } else if (type === 'tshirt') {
    const neckRim = new THREE.TorusGeometry(headR * 0.36, headR * 0.068, 10, 20);
    addOutlined(outfitGroup, neckRim, matSecondary, t * 0.72, createNormalOutlineMesh, [0, headR * 0.78, 0.02], [Math.PI * 0.5, 0, 0]);
  }

  parent.add(outfitGroup);

  // Crisp 3D wrist cuffs on suits/coats/hoodies
  if (charObj.parts?.armMounts?.length) {
    let cuffHex = null;
    let cuffStripe = null;
    if (type === 'suit_tie' || type === 'suit_tux') {
      cuffHex = '#FFFFFF';
    } else if (type === 'long_coat' || type === 'cardigan') {
      cuffHex = outfitSpec.primaryColor || '#96B8B8';
    } else if (type === 'hoodie') {
      cuffHex = outfitSpec.primaryColor || '#2E3440';
      cuffStripe = outfitSpec.accentColor || '#E54B4B';
    }
    if (cuffHex) {
      for (const mount of charObj.parts.armMounts) {
        const cuff = buildWristCuffV2(cuffHex, cuffStripe, 0.034, createNormalOutlineMesh);
        cuff.position.set(0, 0.014, 0);
        mount.add(cuff);
      }
    }
  }

  // Replace default shoes with detailed cartoon sneakers / dress shoes / Mary Janes
  if (charObj.parts?.legMounts?.length) {
    const shoeStyle = outfitSpec.shoeStyle || 'sneaker';
    const shoeColor = outfitSpec.shoeColor || '#2B164A';
    if (charObj.parts.defaultShoes?.length) {
      for (const oldShoe of charObj.parts.defaultShoes) {
        oldShoe.visible = false;
      }
    }
    for (const mount of charObj.parts.legMounts) {
      const shoe = buildDetailedShoeV2(shoeStyle, shoeColor, 0.85, createNormalOutlineMesh);
      shoe.position.set(0, -0.048, 0);
      mount.add(shoe);
    }
  }

  return outfitGroup;
}

// Optional head/neck accessories (glasses, sunglasses, scarf)
export function applyScriptAccessories(headGroup, torsoGroup, accSpec, headR, createNormalOutlineMesh, headCenterY = 0.202, torsoCenterY = 0.22, bodyResolved = null) {
  if (!accSpec) return;
  const b = bodyResolved || resolveBodyBuild({});
  const [tx, ty, tz] = b.torsoScale;
  const t = headR * 0.022;

  if (accSpec.glasses) {
    const glassesGroup = buildFittedGlassesV2(accSpec.glasses, headR, createNormalOutlineMesh, accSpec.glassesColor);
    glassesGroup.position.y = headCenterY;
    headGroup.add(glassesGroup);
  }

  if (accSpec.scarf) {
    const scarfMat = makeCleanToonMat(accSpec.scarf);
    const sg = new THREE.Group();
    sg.name = 'script_scarf';
    sg.position.y = torsoCenterY * ty;
    sg.scale.set(tx, ty, tz);
    const ring = new THREE.TorusGeometry(headR * 0.44, headR * 0.14, 12, 24);
    addOutlined(sg, ring, scarfMat, t, createNormalOutlineMesh, [0, headR * 0.62, 0.02], [Math.PI * 0.5, 0, 0]);
    const tail = new THREE.BoxGeometry(headR * 0.22, headR * 0.68, headR * 0.10);
    addOutlined(sg, tail, scarfMat, t, createNormalOutlineMesh, [headR * 0.22, headR * 0.24, headR * 0.46], [0, 0, -0.14]);
    torsoGroup.add(sg);
  }
}

// Master Cloner: copies locked base character and tweaks silhouette, head shape, face, hair, outfit, and accessories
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
  const bodyResolved = resolveBodyBuild(spec.body);

  // 1. Clone base locked character rig at TRUE normalized cast height (Hero = 1.74m)
  const charObj = createCharacter({
    height: 1.74 * bodyResolved.heightScale,
    gender: spec.gender,
    hairStyle: 'bald', // replaced cleanly by buildSculptedHairV2 below
    hasHoodie: spec.outfit.type === 'hoodie',
    outfitColor: spec.outfit.primaryColor,
    pantsColor: spec.outfit.pantsColor,
  });

  const headGroup = charObj.parts?.headGroup || charObj.head;
  const torsoGroup = charObj.parts?.torsoGroup || charObj.torso || charObj.group;

  // 2. Wire script-calibrated face controller (retains locked 4-way eye gaze + 12 expressions + optional facial details)
  const faceCtrl = createFaceController12FPS(1024, spec.faceCalibration, spec.gender);
  const baseUpdate = faceCtrl.update;
  const details2D = spec.faceDetails
    ? {
        hairColor: spec.hair.color,
        ...spec.faceDetails,
        ...(spec.faceDetails.mustache3D ? { facialHair: null } : {}),
      }
    : null;
  faceCtrl.update = (presetName = 'neutral', overrides = {}) =>
    baseUpdate(presetName, {
      gender: spec.gender,
      faceDetails: details2D,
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

  // 3. Attach sculpted v2 hair, Part 3 silhouette + outfit, fitted glasses/accessories, and 3D facial props
  if (headGroup) {
    const hairGroup = buildSculptedHairV2(spec.hair, headR, createNormalOutlineMesh);
    hairGroup.position.y = headCenterY;
    headGroup.add(hairGroup);
  }
  applyScriptOutfit(charObj, spec.outfit, headR, createNormalOutlineMesh, torsoCenterY, bodyResolved);
  if (headGroup) {
    applyScriptAccessories(headGroup, torsoGroup, spec.accessories, headR, createNormalOutlineMesh, headCenterY, torsoCenterY, bodyResolved);
    if (spec.faceDetails?.mustache3D || spec.faceDetails?.bushyBrows || spec.faceDetails?.earpiece) {
      const propsGroup = buildFacialPropsV2(spec.faceDetails, headR, spec.hair?.color, createNormalOutlineMesh);
      propsGroup.position.y = headCenterY;
      headGroup.add(propsGroup);
    }
  }

  charObj.spec = spec;
  charObj.bodyResolved = bodyResolved;
  return charObj;
}
