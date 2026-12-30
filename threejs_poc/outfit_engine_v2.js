import * as THREE from 'three';

export const LOCKED_INK = '#2B164A';

const outfitMatCache = new Map();

function shadeHex(hex, factor) {
  const c = new THREE.Color(hex);
  c.r = THREE.MathUtils.clamp(c.r * factor, 0, 1);
  c.g = THREE.MathUtils.clamp(c.g * factor, 0, 1);
  c.b = THREE.MathUtils.clamp(c.b * factor, 0, 1);
  return `#${c.getHexString()}`;
}

// 1. Seamless 512x512 illustrated cloth texture (wraps cleanly around torso, sleeves, skirts, and pants)
export function createFabricTexture(hex = '#2E3440', fabricType = 'solid_seamed', accentHex = '#FFFFFF') {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = hex;
  ctx.fillRect(0, 0, 512, 512);

  const subtleDark = shadeHex(hex, 0.78);
  const subtleLight = shadeHex(hex, 1.18);

  if (fabricType === 'pinstripe') {
    // Crisp executive suit pinstripes (matches bodyguards & mayor trousers/jackets)
    ctx.fillStyle = 'rgba(255, 255, 255, 0.14)';
    for (let x = 16; x < 512; x += 42) {
      ctx.fillRect(x, 0, 5, 512);
    }
    ctx.fillStyle = 'rgba(18, 12, 34, 0.14)';
    for (let x = 21; x < 512; x += 42) {
      ctx.fillRect(x, 0, 3, 512);
    }
  } else if (fabricType === 'plaid') {
    // Clean cartoon tartan plaid for skirts/shirts
    ctx.fillStyle = subtleDark;
    for (let i = 0; i < 512; i += 96) {
      ctx.fillRect(i, 0, 28, 512);
      ctx.fillRect(0, i, 512, 28);
    }
    ctx.strokeStyle = accentHex;
    ctx.globalAlpha = 0.55;
    ctx.lineWidth = 6;
    for (let i = 48; i < 512; i += 96) {
      ctx.beginPath();
      ctx.moveTo(i, 0); ctx.lineTo(i, 512);
      ctx.moveTo(0, i); ctx.lineTo(512, i);
      ctx.stroke();
    }
    ctx.globalAlpha = 1.0;
  } else if (fabricType === 'knit') {
    // Soft vertical sweater/cardigan/scarf rib texture
    ctx.strokeStyle = subtleDark;
    ctx.lineWidth = 4;
    for (let x = 12; x < 512; x += 24) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, 512);
      ctx.stroke();
    }
    ctx.strokeStyle = subtleLight;
    ctx.globalAlpha = 0.25;
    ctx.lineWidth = 3;
    for (let x = 16; x < 512; x += 24) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, 512);
      ctx.stroke();
    }
    ctx.globalAlpha = 1.0;
  } else if (fabricType === 'hoodie_fleece') {
    // Clean cotton fleece with subtle horizontal ribbed hem band at bottom
    ctx.fillStyle = subtleDark;
    ctx.fillRect(0, 444, 512, 68);
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.moveTo(0, 444);
    ctx.lineTo(512, 444);
    ctx.stroke();

    ctx.strokeStyle = 'rgba(255, 255, 255, 0.12)';
    ctx.lineWidth = 4;
    for (let x = 12; x < 512; x += 24) {
      ctx.beginPath();
      ctx.moveTo(x, 448);
      ctx.lineTo(x, 512);
      ctx.stroke();
    }
  } else {
    // 'solid_seamed': subtle cloth sheen + clean bottom hem stitch
    ctx.strokeStyle = subtleDark;
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(0, 470);
    ctx.lineTo(512, 470);
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 4;
  return tex;
}

// 2. 3-Tone Cel + Crisp Studio Rim-Light Outfit Material (gives dark hoodies & suits vibrant depth)
export function createOutfitToonMaterial(hex = '#2E3440', fabricType = 'solid_seamed', accentHex = '#FFFFFF') {
  const key = `${hex}_${fabricType}_${accentHex}`;
  if (outfitMatCache.has(key)) return outfitMatCache.get(key);

  const tex = createFabricTexture(hex, fabricType, accentHex);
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
      vec3 oN = normalize(normal);
      vec3 oKey = normalize(vec3(-0.45, 0.70, 0.55));
      float oNdl = dot(oN, oKey);
      float oLit = smoothstep(0.00, 0.10, oNdl);
      vec3 oBase = diffuseColor.rgb;
      vec3 oShadow = oBase * vec3(0.62, 0.58, 0.74);
      vec3 oCol = mix(oShadow, oBase * 1.05, oLit);
      float oFresnel = 1.0 - max(0.0, dot(oN, normalize(vViewPosition)));
      float oRim = smoothstep(0.58, 0.70, oFresnel) * smoothstep(-0.20, 0.45, oN.y + 0.35);
      oCol = mix(oCol, min(vec3(1.0), oBase * 1.48 + vec3(0.20, 0.20, 0.28)), oRim * 0.50);
      gl_FragColor.rgb = oCol;
      `
    );
  };
  mat.customProgramCacheKey = () => `outfit_toon_v2_${fabricType}`;
  outfitMatCache.set(key, mat);
  return mat;
}

// 3. Razor-sharp 512x512 Front Torso Illustrated Art (mapped onto exact +Z curved front overlay)
export function createFrontOutfitArtTexture(outfitSpec = {}) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, 512, 512);

  const type = outfitSpec.type || 'hoodie';
  const primary = outfitSpec.primaryColor || '#2E3440';
  const secondary = outfitSpec.secondaryColor || '#FFFFFF';
  const accent = outfitSpec.accentColor || '#E54B4B';
  const graphic = outfitSpec.graphic || null;

  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (type === 'hoodie' || type === 'hoodie_hero') {
    // Crisp center seam stitch
    ctx.strokeStyle = 'rgba(43, 22, 74, 0.35)';
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(256, 32);
    ctx.lineTo(256, 305);
    ctx.stroke();

    // Embroidered left-chest badge/emblem
    const ex = 336, ey = 176;
    ctx.fillStyle = shadeHex(primary, 0.80);
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.roundRect(ex - 28, ey - 26, 56, 52, 12);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = accent;
    ctx.beginPath();
    ctx.roundRect(ex - 16, ey - 14, 32, 28, 6);
    ctx.fill();

    // Bold illustrated kangaroo pocket across lower torso
    ctx.fillStyle = shadeHex(primary, 0.88);
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 11;
    ctx.beginPath();
    ctx.moveTo(148, 306);
    ctx.lineTo(364, 306);
    ctx.lineTo(404, 428);
    ctx.lineTo(108, 428);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Pocket hand-slot shadow curves
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 9;
    ctx.beginPath();
    ctx.moveTo(148, 306);
    ctx.quadraticCurveTo(138, 366, 114, 408);
    ctx.moveTo(364, 306);
    ctx.quadraticCurveTo(374, 366, 398, 408);
    ctx.stroke();

    // Center kangaroo pocket seam
    ctx.strokeStyle = 'rgba(43, 22, 74, 0.45)';
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(256, 312);
    ctx.lineTo(256, 422);
    ctx.stroke();
  } else if (type === 'suit_tie' || type === 'suit_tux') {
    const isTux = type === 'suit_tux';

    // Crisp white dress shirt V-front
    ctx.fillStyle = secondary;
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 11;
    ctx.beginPath();
    ctx.moveTo(164, 16);
    ctx.lineTo(348, 16);
    ctx.lineTo(256, 268);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    if (isTux) {
      // Gold VIP waistcoat vest + crisp center seam & buttons (matches Mayor reference!)
      ctx.fillStyle = outfitSpec.vestColor || '#F4D17A';
      ctx.strokeStyle = LOCKED_INK;
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.moveTo(192, 165);
      ctx.lineTo(320, 165);
      ctx.lineTo(306, 442);
      ctx.lineTo(206, 442);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Shirt V over gold vest
      ctx.fillStyle = secondary;
      ctx.beginPath();
      ctx.moveTo(176, 18);
      ctx.lineTo(336, 18);
      ctx.lineTo(256, 212);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Vest seam & 3 buttons
      ctx.beginPath();
      ctx.moveTo(256, 212);
      ctx.lineTo(256, 440);
      ctx.stroke();
      ctx.fillStyle = LOCKED_INK;
      for (const by of [266, 326, 386]) {
        ctx.beginPath();
        ctx.arc(256, by, 10, 0, Math.PI * 2);
        ctx.fill();
      }

      // Bold crimson bow tie
      ctx.fillStyle = accent;
      ctx.strokeStyle = LOCKED_INK;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.moveTo(256, 74);
      ctx.lineTo(196, 44);
      ctx.lineTo(196, 104);
      ctx.closePath();
      ctx.moveTo(256, 74);
      ctx.lineTo(316, 44);
      ctx.lineTo(316, 104);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(256, 74, 16, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else {
      // Bold striped necktie (matches Bodyguards reference!)
      ctx.fillStyle = accent;
      ctx.strokeStyle = LOCKED_INK;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.moveTo(234, 52);
      ctx.lineTo(278, 52);
      ctx.lineTo(268, 92);
      ctx.lineTo(286, 276);
      ctx.lineTo(256, 322);
      ctx.lineTo(226, 276);
      ctx.lineTo(244, 92);
      ctx.closePath();
      ctx.fill();

      // Diagonal white tie stripes
      ctx.save();
      ctx.clip();
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.55)';
      ctx.lineWidth = 10;
      for (let ty = 80; ty < 330; ty += 44) {
        ctx.beginPath();
        ctx.moveTo(210, ty + 20);
        ctx.lineTo(304, ty - 16);
        ctx.stroke();
      }
      ctx.restore();
      ctx.stroke();

      // Center jacket button placket
      ctx.strokeStyle = LOCKED_INK;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.moveTo(256, 322);
      ctx.lineTo(256, 476);
      ctx.stroke();
      ctx.fillStyle = LOCKED_INK;
      for (const by of [356, 422]) {
        ctx.beginPath();
        ctx.arc(236, by, 10, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Crisp jacket notch lapels framing shirt V
    ctx.fillStyle = shadeHex(primary, 1.15);
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 11;
    // Left lapel
    ctx.beginPath();
    ctx.moveTo(164, 16);
    ctx.lineTo(126, 98);
    ctx.lineTo(162, 134);
    ctx.lineTo(138, 174);
    ctx.lineTo(234, 314);
    ctx.lineTo(256, 268);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    // Right lapel
    ctx.beginPath();
    ctx.moveTo(348, 16);
    ctx.lineTo(386, 98);
    ctx.lineTo(350, 134);
    ctx.lineTo(374, 174);
    ctx.lineTo(278, 314);
    ctx.lineTo(256, 268);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Crisp folded white triangular pocket square on left chest
    ctx.fillStyle = '#FFFFFF';
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 9;
    ctx.beginPath();
    ctx.moveTo(324, 186);
    ctx.lineTo(354, 146);
    ctx.lineTo(372, 168);
    ctx.lineTo(392, 152);
    ctx.lineTo(408, 186);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else if (type === 'dress_aline' || type === 'skirt_top') {
    // Crisp white rounded Peter Pan collar wings
    ctx.fillStyle = secondary;
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 11;
    ctx.beginPath();
    ctx.moveTo(256, 54);
    ctx.bezierCurveTo(212, 128, 126, 126, 126, 48);
    ctx.quadraticCurveTo(188, 22, 256, 54);
    ctx.bezierCurveTo(300, 128, 386, 126, 386, 48);
    ctx.quadraticCurveTo(324, 22, 256, 54);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Delicate center buttons
    ctx.fillStyle = secondary;
    ctx.lineWidth = 8;
    for (const by of [140, 206]) {
      ctx.beginPath();
      ctx.arc(256, by, 13, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    // Gold waist ribbon + centered buckle
    ctx.fillStyle = accent;
    ctx.lineWidth = 10;
    ctx.fillRect(68, 266, 376, 46);
    ctx.strokeRect(68, 266, 376, 46);

    ctx.fillStyle = '#FFF4C2';
    ctx.beginPath();
    ctx.roundRect(222, 258, 68, 62, 12);
    ctx.fill();
    ctx.stroke();

    // Subtle crisp skirt pleat lines below waist
    ctx.strokeStyle = 'rgba(43, 22, 74, 0.36)';
    ctx.lineWidth = 8;
    for (const px of [154, 210, 302, 358]) {
      ctx.beginPath();
      ctx.moveTo(px, 324);
      ctx.lineTo(px + (px < 256 ? -24 : 24), 488);
      ctx.stroke();
    }
  } else if (type === 'long_coat' || type === 'lab_coat' || type === 'cardigan') {
    // Cozy inner shirt V + coat lapel lines + 3 large buttons + hip flap pockets
    ctx.fillStyle = secondary;
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(186, 18);
    ctx.lineTo(326, 18);
    ctx.lineTo(256, 156);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Coat center closure line
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(256, 156);
    ctx.lineTo(256, 488);
    ctx.stroke();

    // Coat buttons
    ctx.fillStyle = shadeHex(primary, 0.58);
    ctx.lineWidth = 8;
    for (const by of [206, 290, 374]) {
      ctx.beginPath();
      ctx.arc(224, by, 16, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    // Two stitched front hip pockets
    ctx.fillStyle = shadeHex(primary, 0.88);
    ctx.lineWidth = 9;
    for (const px of [104, 316]) {
      ctx.beginPath();
      ctx.roundRect(px, 326, 92, 96, 14);
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(px + 6, 354);
      ctx.lineTo(px + 86, 354);
      ctx.stroke();
    }
  } else {
    // 'tshirt' / 'sweater' with bold illustrated chest icon
    // Crisp neckline collar rib
    ctx.strokeStyle = LOCKED_INK;
    ctx.lineWidth = 12;
    ctx.beginPath();
    ctx.moveTo(164, 36);
    ctx.quadraticCurveTo(256, 96, 348, 36);
    ctx.stroke();

    if (graphic === 'donut') {
      // Exact Cafeteria Kid pink-frosted donut graphic (matches 1000326805.png!)
      const dx = 228, dy = 264;
      ctx.fillStyle = '#E8AD6A';
      ctx.strokeStyle = LOCKED_INK;
      ctx.lineWidth = 11;
      ctx.beginPath();
      ctx.arc(dx, dy, 66, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      // Pink wavy frosting
      ctx.fillStyle = '#F78DA7';
      ctx.beginPath();
      ctx.arc(dx, dy - 4, 54, 0, Math.PI * 2);
      ctx.fill();

      // Donut center hole (reveals shirt primary color)
      ctx.fillStyle = primary;
      ctx.beginPath();
      ctx.arc(dx, dy, 22, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      // Cute candy sprinkles
      const sprinkles = [
        [dx - 32, dy - 26, '#FFF275', 0.4],
        [dx + 24, dy - 30, '#7AD2FF', -0.5],
        [dx + 34, dy + 16, '#FFF275', 0.7],
        [dx - 28, dy + 24, '#FFFFFF', -0.3],
      ];
      for (const [sx, sy, col, rot] of sprinkles) {
        ctx.save();
        ctx.translate(sx, sy);
        ctx.rotate(rot);
        ctx.fillStyle = col;
        ctx.fillRect(-9, -3.5, 18, 7);
        ctx.restore();
      }
    } else if (graphic === 'chevron') {
      // Bold cartoon V-stripe across chest
      ctx.strokeStyle = accent;
      ctx.lineWidth = 34;
      ctx.beginPath();
      ctx.moveTo(86, 174);
      ctx.lineTo(256, 276);
      ctx.lineTo(426, 174);
      ctx.stroke();
      ctx.strokeStyle = LOCKED_INK;
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.moveTo(86, 156); ctx.lineTo(256, 258); ctx.lineTo(426, 156);
      ctx.moveTo(86, 192); ctx.lineTo(256, 294); ctx.lineTo(426, 192);
      ctx.stroke();
    } else if (graphic === 'star') {
      ctx.fillStyle = accent;
      ctx.strokeStyle = LOCKED_INK;
      ctx.lineWidth = 10;
      ctx.beginPath();
      for (let i = 0; i < 10; i++) {
        const a = -Math.PI / 2 + (i * Math.PI) / 5;
        const r = i % 2 === 0 ? 64 : 28;
        const px = 256 + Math.cos(a) * r;
        const py = 228 + Math.sin(a) * r;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

// 4. Curved front-only chest overlay hugging torso +Z (zero UV seam / back-flip bugs!)
export function createTorsoFrontArtShell(rTop, rBot, height, outfitSpec) {
  const thetaLen = 1.68; // Cleanly spans frontal chest & belly
  const geom = new THREE.CylinderGeometry(
    rTop * 1.032,
    rBot * 1.032,
    height * 0.94,
    24,
    1,
    true,
    -thetaLen * 0.5,
    thetaLen
  );
  const tex = createFrontOutfitArtTexture(outfitSpec);
  const mat = new THREE.MeshBasicMaterial({
    map: tex,
    transparent: true,
    depthWrite: false,
    toneMapped: false,
  });
  const mesh = new THREE.Mesh(geom, mat);
  mesh.name = 'outfit_front_art_v2';
  mesh.renderOrder = 2;
  return mesh;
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

// 5. Detailed Cartoon Sneakers, Dress Shoes & Mary Janes (with contrast white soles & lace bars)
export function buildDetailedShoeV2(style = 'sneaker', shoeHex = '#E86A33', scale = 1.0, createNormalOutlineMesh) {
  const g = new THREE.Group();
  g.name = `shoe_v2_${style}`;
  const t = 0.013 * scale;

  const upperMat = createOutfitToonMaterial(shoeHex, 'solid_seamed');
  const soleMat = createOutfitToonMaterial('#F7F8FC', 'solid_seamed');
  const inkMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(LOCKED_INK), toneMapped: false });

  // Plump rounded cartoon shoe upper
  const upperGeom = new THREE.CapsuleGeometry(0.068 * scale, 0.105 * scale, 8, 14);
  addOutlined(g, upperGeom, upperMat, t, createNormalOutlineMesh, [0, 0.062 * scale, 0.042 * scale], [Math.PI * 0.5, 0, 0], [1.05, 1.0, 0.86]);

  // Crisp ankle collar opening
  const ankleGeom = new THREE.CylinderGeometry(0.064 * scale, 0.070 * scale, 0.045 * scale, 14);
  addOutlined(g, ankleGeom, style === 'sneaker' ? soleMat : upperMat, t * 0.85, createNormalOutlineMesh, [0, 0.095 * scale, -0.012 * scale]);

  // Thick cartoon sole (bright white on sneakers, dark on dress shoes)
  const soleColorMat = style === 'dress_shoe' ? createOutfitToonMaterial('#1F1A2B', 'solid_seamed') : soleMat;
  const soleGeom = new THREE.CapsuleGeometry(0.070 * scale, 0.118 * scale, 6, 14);
  addOutlined(g, soleGeom, soleColorMat, t, createNormalOutlineMesh, [0, 0.024 * scale, 0.044 * scale], [Math.PI * 0.5, 0, 0], [1.08, 1.02, 0.42]);

  if (style === 'sneaker') {
    // White toe bumper cap + 2 crisp dark lace bars
    const toeGeom = new THREE.SphereGeometry(0.058 * scale, 12, 10);
    addOutlined(g, toeGeom, soleMat, t * 0.75, createNormalOutlineMesh, [0, 0.050 * scale, 0.102 * scale], null, [1.02, 0.72, 0.72]);

    for (const lz of [0.036, 0.066]) {
      const lace = new THREE.BoxGeometry(0.062 * scale, 0.012 * scale, 0.014 * scale);
      const lm = new THREE.Mesh(lace, inkMat);
      lm.position.set(0, 0.105 * scale, lz * scale);
      g.add(lm);
    }
  } else if (style === 'mary_jane') {
    // Cute top strap across instep
    const strap = new THREE.TorusGeometry(0.062 * scale, 0.013 * scale, 8, 16, Math.PI);
    const sm = new THREE.Mesh(strap, inkMat);
    sm.position.set(0, 0.068 * scale, 0.026 * scale);
    g.add(sm);
  }

  return g;
}

// 6. Crisp 3D Sleeve Wrist Cuff (white shirt cuff on suits, red-striped ribbed cuff on Hero, knit cuff on coats)
export function buildWristCuffV2(cuffHex = '#FFFFFF', stripeHex = null, r = 0.075, createNormalOutlineMesh) {
  const g = new THREE.Group();
  g.name = 'wrist_cuff_v2';
  const t = r * 0.15;
  const mat = createOutfitToonMaterial(cuffHex, 'knit');
  const cuffGeom = new THREE.CylinderGeometry(r * 1.12, r * 1.06, r * 0.75, 16);
  addOutlined(g, cuffGeom, mat, t, createNormalOutlineMesh);

  if (stripeHex) {
    const sMat = createOutfitToonMaterial(stripeHex, 'solid_seamed');
    const stripeGeom = new THREE.TorusGeometry(r * 1.10, r * 0.13, 8, 18);
    addOutlined(g, stripeGeom, sMat, t * 0.7, createNormalOutlineMesh, [0, r * 0.16, 0], [Math.PI * 0.5, 0, 0]);
  }
  return g;
}
