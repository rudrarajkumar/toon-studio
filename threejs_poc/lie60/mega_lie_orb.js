import * as THREE from 'three';
import { LOCKED_INK } from '../lie_bubble_fx.js';

function createMegaOrbLabelTexture(label = '100% LIES') {
  const c = document.createElement('canvas');
  c.width = 1024;
  c.height = 384;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, 1024, 384);

  // Subtle top glossy rim band
  ctx.fillStyle = 'rgba(255, 190, 195, 0.25)';
  ctx.beginPath();
  ctx.roundRect(140, 28, 340, 42, 21);
  ctx.fill();

  // Giant warning triangle icon on left
  ctx.save();
  ctx.translate(155, 198);
  ctx.fillStyle = '#FFE066';
  ctx.strokeStyle = LOCKED_INK;
  ctx.lineWidth = 18;
  ctx.lineJoin = 'round';
  ctx.beginPath();
  ctx.moveTo(0, -76);
  ctx.lineTo(74, 58);
  ctx.lineTo(-74, 58);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = LOCKED_INK;
  ctx.fillRect(-10, -34, 20, 48);
  ctx.beginPath();
  ctx.arc(0, 34, 12, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();

  // Ultra-bold universal comic text
  ctx.font = '900 132px sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  ctx.lineWidth = 28;
  ctx.strokeStyle = LOCKED_INK;
  ctx.strokeText(label, 585, 202);
  ctx.fillStyle = '#FFFFFF';
  ctx.fillText(label, 585, 202);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

function makeOrbToonMat() {
  const lit = new THREE.Color('#E62244');
  const shd = new THREE.Color('#5A0A22');
  const rim = new THREE.Color('#FF9CA8');

  const mat = new THREE.MeshToonMaterial({ color: lit });
  mat.onBeforeCompile = (shader) => {
    const marker = '#include <opaque_fragment>';
    if (!shader.fragmentShader.includes(marker)) return;
    shader.fragmentShader = shader.fragmentShader.replace(
      marker,
      `${marker}
      vec3 oN = normalize(normal);
      vec3 oKey = normalize(vec3(-0.35, 0.72, 0.60));
      float oLit = smoothstep(0.0, 0.14, dot(oN, oKey));
      vec3 oCol = mix(
        vec3(${shd.r.toFixed(3)}, ${shd.g.toFixed(3)}, ${shd.b.toFixed(3)}),
        vec3(${lit.r.toFixed(3)}, ${lit.g.toFixed(3)}, ${lit.b.toFixed(3)}),
        oLit
      );
      float oFres = 1.0 - max(0.0, dot(oN, normalize(vViewPosition)));
      float oRim = smoothstep(0.56, 0.72, oFres);
      oCol = mix(oCol, vec3(${rim.r.toFixed(3)}, ${rim.g.toFixed(3)}, ${rim.b.toFixed(3)}), oRim * 0.62);
      gl_FragColor.rgb = oCol;
      `
    );
  };
  mat.customProgramCacheKey = () => 'mega_lie_orb_toon_v1';
  return mat;
}

export function createMegaLieOrb({ label = '100% LIES', radius = 1.52, createNormalOutlineMesh } = {}) {
  const root = new THREE.Group();
  root.name = 'mega_lie_orb_fx';

  const bodyPivot = new THREE.Group();
  root.add(bodyPivot);

  const orbGeom = new THREE.SphereGeometry(radius, 28, 22);
  const orbMesh = new THREE.Mesh(orbGeom, makeOrbToonMat());
  orbMesh.castShadow = true;
  bodyPivot.add(orbMesh);

  if (createNormalOutlineMesh) {
    bodyPivot.add(createNormalOutlineMesh(orbGeom, 0.068, LOCKED_INK));
  }

  // Huge bold decal floating across front face
  const bannerMat = new THREE.MeshBasicMaterial({
    map: createMegaOrbLabelTexture(label),
    transparent: true,
    depthWrite: false,
    toneMapped: false,
  });
  const bannerPlane = new THREE.Mesh(new THREE.PlaneGeometry(radius * 1.92, radius * 0.72), bannerMat);
  bannerPlane.position.set(0, 0.02, radius + 0.09);
  bannerPlane.renderOrder = 5;
  bannerPlane.userData.noOutline = true;
  bodyPivot.add(bannerPlane);

  // Crackling yellow-white energy rings orbiting deterministically
  const boltMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color('#FFF3B0'),
    transparent: true,
    opacity: 0.92,
    depthWrite: false,
    toneMapped: false,
  });
  const ring1 = new THREE.Mesh(new THREE.TorusGeometry(radius * 1.18, 0.055, 8, 40), boltMat);
  ring1.rotation.set(0.55, 0.25, 0);
  ring1.userData.noOutline = true;
  const ring2 = new THREE.Mesh(new THREE.TorusGeometry(radius * 1.28, 0.042, 8, 40), boltMat);
  ring2.rotation.set(-0.62, -0.4, 0.35);
  ring2.userData.noOutline = true;
  bodyPivot.add(ring1, ring2);

  // Jagged lightning spikes around perimeter
  const spikeGroup = new THREE.Group();
  const spikeGeom = new THREE.ConeGeometry(0.11, 0.65, 5);
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2;
    const sp = new THREE.Mesh(spikeGeom, boltMat);
    sp.position.set(Math.cos(a) * (radius + 0.26), Math.sin(a) * (radius + 0.26), -0.05);
    sp.rotation.z = a - Math.PI * 0.5;
    sp.userData.noOutline = true;
    spikeGroup.add(sp);
  }
  root.add(spikeGroup);

  // Giant white shockwave burst torus on spawn
  const shockMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color('#FFFFFF'),
    transparent: true,
    opacity: 0.0,
    depthWrite: false,
    toneMapped: false,
  });
  const shockRing = new THREE.Mesh(new THREE.TorusGeometry(radius * 0.95, 0.11, 10, 48), shockMat);
  shockRing.userData.noOutline = true;
  shockRing.renderOrder = 4;
  root.add(shockRing);

  // Giant eclipse shadow disc lying flat on the sidewalk below the orb
  const shadowMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color('#190E2B'),
    transparent: true,
    opacity: 0.0,
    depthWrite: false,
    toneMapped: false,
  });
  const shadowMesh = new THREE.Mesh(new THREE.CircleGeometry(6.2, 40), shadowMat);
  shadowMesh.rotation.x = -Math.PI * 0.5;
  shadowMesh.position.set(0, 0.018, 0);
  shadowMesh.visible = false;
  shadowMesh.userData.noOutline = true;
  shadowMesh.renderOrder = 1;

  function setState(st = {}) {
    const vis = Boolean(st.visible);
    root.visible = vis;
    if (!vis) {
      shadowMesh.visible = false;
      return;
    }

    if (st.pos) root.position.set(st.pos[0], st.pos[1], st.pos[2]);
    const sc = st.scale || [1, 1, 1];
    bodyPivot.scale.set(sc[0], sc[1], sc[2]);
    bodyPivot.rotation.z = st.rotZ || 0;

    const f = st.frame || 0;
    ring1.rotation.z = f * 0.14;
    ring2.rotation.z = -f * 0.19;
    ring1.visible = (st.boltsAlpha ?? 0) > 0.05;
    ring2.visible = ring1.visible;
    spikeGroup.visible = ring1.visible;
    spikeGroup.rotation.z = f * 0.09;
    boltMat.opacity = st.boltsAlpha ?? 0;

    const sa = st.ringAlpha || 0;
    shockRing.visible = sa > 0.01;
    if (shockRing.visible) {
      const rs = st.ringScale || 1;
      shockRing.scale.set(rs, rs, 1);
      shockMat.opacity = sa;
    }

    const shA = st.shadowAlpha || 0;
    shadowMesh.visible = shA > 0.01;
    if (shadowMesh.visible) {
      if (st.shadowPos) shadowMesh.position.set(st.shadowPos[0], 0.018, st.shadowPos[2]);
      const ss = st.shadowScale || 1;
      shadowMesh.scale.set(ss, ss, 1);
      shadowMat.opacity = shA;
    }
  }

  setState({ visible: false });
  return { root, shadowMesh, setState };
}
