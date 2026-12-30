import * as THREE from 'three';

export const LOCKED_INK = '#2B164A';

const TIER_PALETTES = {
  small: {
    lit: '#FFE066',
    shadow: '#E2A42B',
    rim: '#FFF7C2',
    badgeBg: '#FFB703',
    text: '#2B164A',
    stroke: '#FFF9DB',
  },
  medium: {
    lit: '#FF8A3D',
    shadow: '#CC4E1C',
    rim: '#FFD2A6',
    badgeBg: '#D9480F',
    text: '#FFFFFF',
    stroke: '#2B164A',
  },
  big: {
    lit: '#F03E55',
    shadow: '#9F1836',
    rim: '#FF9EAA',
    badgeBg: '#C92A42',
    text: '#FFFFFF',
    stroke: '#2B164A',
  },
};

function makeBubbleToonMat(tier = 'big') {
  const p = TIER_PALETTES[tier] || TIER_PALETTES.big;
  const lit = new THREE.Color(p.lit);
  const shd = new THREE.Color(p.shadow);
  const rim = new THREE.Color(p.rim);

  const mat = new THREE.MeshToonMaterial({ color: lit });
  mat.onBeforeCompile = (shader) => {
    const marker = '#include <opaque_fragment>';
    if (!shader.fragmentShader.includes(marker)) return;
    shader.fragmentShader = shader.fragmentShader.replace(
      marker,
      `${marker}
      vec3 bN = normalize(normal);
      vec3 bKey = normalize(vec3(-0.42, 0.72, 0.56));
      float bLit = smoothstep(0.02, 0.12, dot(bN, bKey));
      vec3 bCol = mix(
        vec3(${shd.r.toFixed(3)}, ${shd.g.toFixed(3)}, ${shd.b.toFixed(3)}),
        vec3(${lit.r.toFixed(3)}, ${lit.g.toFixed(3)}, ${lit.b.toFixed(3)}),
        bLit
      );
      float bFres = 1.0 - max(0.0, dot(bN, normalize(vViewPosition)));
      float bRim = smoothstep(0.54, 0.68, bFres);
      bCol = mix(bCol, vec3(${rim.r.toFixed(3)}, ${rim.g.toFixed(3)}, ${rim.b.toFixed(3)}), bRim * 0.55);
      gl_FragColor.rgb = bCol;
      `
    );
  };
  mat.customProgramCacheKey = () => `lie_bubble_toon_v1_${tier}`;
  return mat;
}

function createBubbleLabelTexture(label = 'ATE IT', tier = 'big') {
  const p = TIER_PALETTES[tier] || TIER_PALETTES.big;
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 256;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, 512, 256);

  // Subtle glossy highlight pill along upper-left interior
  ctx.fillStyle = 'rgba(255, 255, 255, 0.24)';
  ctx.beginPath();
  ctx.roundRect(42, 24, 150, 26, 13);
  ctx.fill();

  // Small warning diamond icon on the left
  ctx.save();
  ctx.translate(92, 132);
  ctx.fillStyle = '#FFE066';
  ctx.strokeStyle = LOCKED_INK;
  ctx.lineWidth = 10;
  ctx.lineJoin = 'round';
  ctx.beginPath();
  ctx.moveTo(0, -46);
  ctx.lineTo(44, 34);
  ctx.lineTo(-44, 34);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = LOCKED_INK;
  ctx.fillRect(-6, -20, 12, 28);
  ctx.beginPath();
  ctx.arc(0, 20, 7, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();

  // Crisp universal bold comic text
  ctx.font = '900 84px sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  ctx.lineWidth = 18;
  ctx.strokeStyle = p.stroke;
  ctx.strokeText(label, 304, 136);
  ctx.fillStyle = p.text;
  ctx.fillText(label, 304, 136);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

function createRoundedBubbleGeometry(width, height, radius, depth) {
  const hw = width * 0.5;
  const hh = height * 0.5;
  const r = Math.min(radius, hw * 0.9, hh * 0.9);

  const shape = new THREE.Shape();
  shape.moveTo(-hw + r, -hh);
  shape.lineTo(hw - r, -hh);
  shape.quadraticCurveTo(hw, -hh, hw, -hh + r);
  shape.lineTo(hw, hh - r);
  shape.quadraticCurveTo(hw, hh, hw - r, hh);
  shape.lineTo(-hw + r, hh);
  shape.quadraticCurveTo(-hw, hh, -hw, hh - r);
  shape.lineTo(-hw, -hh + r);
  shape.quadraticCurveTo(-hw, -hh, -hw + r, -hh);

  const geom = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: true,
    bevelSegments: 4,
    steps: 1,
    bevelSize: 0.036,
    bevelThickness: 0.042,
    curveSegments: 16,
  });
  geom.translate(0, 0, -depth * 0.5);
  geom.computeVertexNormals();
  return geom;
}

function createSpeechTailGeometry(depth) {
  const shape = new THREE.Shape();
  shape.moveTo(-0.078, 0.02);
  shape.lineTo(0.078, 0.02);
  shape.quadraticCurveTo(0.024, -0.09, -0.012, -0.175);
  shape.quadraticCurveTo(-0.048, -0.08, -0.078, 0.02);

  const geom = new THREE.ExtrudeGeometry(shape, {
    depth: depth * 0.65,
    bevelEnabled: true,
    bevelSegments: 2,
    steps: 1,
    bevelSize: 0.014,
    bevelThickness: 0.018,
  });
  geom.translate(0, 0, -depth * 0.325);
  geom.computeVertexNormals();
  return geom;
}

export function createLieBubbleFX({
  label = 'ATE IT',
  tier = 'big',
  width = 0.78,
  height = 0.38,
  depth = 0.14,
  createNormalOutlineMesh,
} = {}) {
  const root = new THREE.Group();
  root.name = `lie_bubble_${tier}_${label.replace(/\s+/g, '_')}`;

  const bodyPivot = new THREE.Group();
  root.add(bodyPivot);

  const mat = makeBubbleToonMat(tier);
  const bodyGeom = createRoundedBubbleGeometry(width, height, 0.13, depth);
  const bodyMesh = new THREE.Mesh(bodyGeom, mat);
  bodyMesh.castShadow = true;
  bodyMesh.receiveShadow = false;
  bodyPivot.add(bodyMesh);

  if (createNormalOutlineMesh) {
    const bodyHull = createNormalOutlineMesh(bodyGeom, 0.016, LOCKED_INK);
    bodyPivot.add(bodyHull);
  }

  // Comic speech pointer tail below bubble
  const tailPivot = new THREE.Group();
  tailPivot.position.set(0, -height * 0.5 - 0.012, 0);
  const tailGeom = createSpeechTailGeometry(depth);
  const tailMesh = new THREE.Mesh(tailGeom, mat);
  tailMesh.castShadow = true;
  tailPivot.add(tailMesh);
  if (createNormalOutlineMesh) {
    tailPivot.add(createNormalOutlineMesh(tailGeom, 0.014, LOCKED_INK));
  }
  bodyPivot.add(tailPivot);

  // Razor-sharp front label decal (never washed out by tone mapping or normal outline pass)
  const labelTex = createBubbleLabelTexture(label, tier);
  const labelMat = new THREE.MeshBasicMaterial({
    map: labelTex,
    transparent: true,
    depthWrite: false,
    toneMapped: false,
  });
  const labelPlane = new THREE.Mesh(new THREE.PlaneGeometry(width * 0.96, height * 0.96), labelMat);
  labelPlane.position.set(0, 0, depth * 0.5 + 0.052);
  labelPlane.renderOrder = 4;
  labelPlane.userData.noOutline = true;
  bodyPivot.add(labelPlane);

  // Radial white shockwave ring (bursts outward on Lie Pop!)
  const ringMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color('#FFFFFF'),
    transparent: true,
    opacity: 0.0,
    depthWrite: false,
    toneMapped: false,
  });
  const shockRing = new THREE.Mesh(new THREE.TorusGeometry(0.46, 0.026, 10, 40), ringMat);
  shockRing.position.set(0, 0, -0.02);
  shockRing.visible = false;
  shockRing.renderOrder = 3;
  shockRing.userData.noOutline = true;
  root.add(shockRing);

  // 8 radial comic pop spikes (flash crisp yellow-white on impact frame!)
  const burstGroup = new THREE.Group();
  burstGroup.visible = false;
  const spikeMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color('#FFF3B0'),
    transparent: true,
    opacity: 0.0,
    depthWrite: false,
    toneMapped: false,
  });
  const spikeGeom = new THREE.ConeGeometry(0.038, 0.22, 6);
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2 + Math.PI * 0.125;
    const sp = new THREE.Mesh(spikeGeom, spikeMat);
    sp.position.set(Math.cos(a) * 0.62, Math.sin(a) * 0.44, -0.04);
    sp.rotation.z = a - Math.PI * 0.5;
    sp.userData.noOutline = true;
    burstGroup.add(sp);
  }
  root.add(burstGroup);

  function setState(st = {}) {
    const visible = Boolean(st.visible);
    root.visible = visible;
    if (!visible) return;

    if (st.pos) root.position.set(st.pos[0], st.pos[1], st.pos[2]);
    const sc = st.scale || [1, 1, 1];
    bodyPivot.scale.set(sc[0], sc[1], sc[2]);
    bodyPivot.rotation.z = st.rotZ || 0;
    tailPivot.rotation.z = st.tailRotZ || 0;

    const ringAlpha = st.ringAlpha || 0;
    shockRing.visible = ringAlpha > 0.01;
    if (shockRing.visible) {
      const rs = st.ringScale || 1;
      shockRing.scale.set(rs, rs, 1);
      ringMat.opacity = ringAlpha;
    }

    const burstAlpha = st.burstAlpha || 0;
    burstGroup.visible = burstAlpha > 0.01;
    if (burstGroup.visible) {
      const bs = st.burstScale || 1;
      burstGroup.scale.set(bs, bs, 1);
      spikeMat.opacity = burstAlpha;
    }
  }

  setState({ visible: false });
  return { root, bodyPivot, tailPivot, setState };
}
