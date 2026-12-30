import * as THREE from 'three';
import {
  createCharacter,
  createNormalOutlineMesh,
  createFullFaceOverlayMesh,
  HEAD_R,
  HEAD_YC,
} from '../character_rig.js';
import { createScriptCharacter } from '../character_factory.js';
import { createOutfitToonMaterial } from '../outfit_engine_v2.js';
import { createLieBubbleFX, LOCKED_INK } from '../lie_bubble_fx.js';
import { getLie60FrameState } from './timeline_master.js';

function addPropOutlined(parent, geom, mat, outlineT, pos, rot = null, scale = null) {
  const g = new THREE.Group();
  const mesh = new THREE.Mesh(geom, mat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  const hull = createNormalOutlineMesh(geom, outlineT, LOCKED_INK);
  g.add(mesh, hull);
  if (pos) g.position.set(pos[0], pos[1], pos[2]);
  if (rot) g.rotation.set(rot[0], rot[1], rot[2]);
  if (scale) g.scale.set(scale[0], scale[1], scale[2]);
  parent.add(g);
  return g;
}

function createNoticeboardTexture() {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 320;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#D9A773';
  ctx.fillRect(0, 0, 512, 320);

  // Subtle cork speckles
  ctx.fillStyle = 'rgba(110, 68, 34, 0.22)';
  for (let i = 0; i < 90; i++) {
    const x = (i * 73) % 500;
    const y = (i * 47) % 310;
    ctx.fillRect(x, y, 6, 4);
  }

  // Pinned cream cafe flyer
  ctx.fillStyle = '#FFF8E7';
  ctx.strokeStyle = LOCKED_INK;
  ctx.lineWidth = 7;
  ctx.fillRect(36, 36, 200, 236);
  ctx.strokeRect(36, 36, 200, 236);
  ctx.fillStyle = '#E04F67';
  ctx.fillRect(56, 62, 160, 42);
  ctx.fillStyle = LOCKED_INK;
  ctx.fillRect(56, 126, 140, 14);
  ctx.fillRect(56, 156, 118, 14);
  ctx.fillRect(56, 186, 146, 14);

  // Pinned blue note
  ctx.fillStyle = '#D7F3FF';
  ctx.fillRect(274, 54, 196, 164);
  ctx.strokeRect(274, 54, 196, 164);
  ctx.fillStyle = '#2B7A9E';
  ctx.fillRect(296, 82, 150, 16);
  ctx.fillRect(296, 114, 120, 14);
  ctx.fillRect(296, 144, 140, 14);

  // Red pushpins
  ctx.fillStyle = '#E63946';
  for (const [px, py] of [[136, 46], [372, 64]]) {
    ctx.beginPath();
    ctx.arc(px, py, 12, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

// Clean Toon Courtyard Props layered onto Alley Stage (without modifying locked scenes.js)
function buildCourtyardDressing(sx) {
  const g = new THREE.Group();
  g.name = 'lie60_courtyard_dressing';
  g.position.set(sx, 0, 0);

  const woodMat = createOutfitToonMaterial('#A96E44', 'solid_seamed');
  const ironMat = createOutfitToonMaterial('#353848', 'solid_seamed');
  const potMat = createOutfitToonMaterial('#C86246', 'solid_seamed');
  const leafMat = createOutfitToonMaterial('#5AA862', 'solid_seamed');
  const bentoMat = createOutfitToonMaterial('#F4748B', 'solid_seamed');
  const creamMat = createOutfitToonMaterial('#FFF6EC', 'solid_seamed');
  const crumbMat = createOutfitToonMaterial('#E8B86D', 'solid_seamed');

  // 1. Wooden Courtyard Bench sitting cleanly behind Hero & Maya (z = -0.58)
  const bench = new THREE.Group();
  bench.position.set(0.0, 0, -0.58);
  addPropOutlined(bench, new THREE.BoxGeometry(1.76, 0.08, 0.44), woodMat, 0.012, [0, 0.46, 0]);
  addPropOutlined(bench, new THREE.BoxGeometry(1.76, 0.16, 0.06), woodMat, 0.012, [0, 0.80, -0.20], [-0.12, 0, 0]);
  for (const bx of [-0.74, 0.74]) {
    addPropOutlined(bench, new THREE.BoxGeometry(0.09, 0.46, 0.40), ironMat, 0.010, [bx, 0.23, 0]);
    addPropOutlined(bench, new THREE.BoxGeometry(0.07, 0.44, 0.07), ironMat, 0.010, [bx, 0.66, -0.18], [-0.12, 0, 0]);
  }
  g.add(bench);

  // 2. Open Empty Pink Bento Lunchbox on center of bench (visual storytelling for "I didn't touch your lunch!")
  const bento = new THREE.Group();
  bento.position.set(0.02, 0.505, -0.52);
  bento.rotation.y = 0.18;
  // Base tray + white inner divider + popped-open lid
  addPropOutlined(bento, new THREE.BoxGeometry(0.32, 0.09, 0.22), bentoMat, 0.009, [0, 0.045, 0]);
  addPropOutlined(bento, new THREE.BoxGeometry(0.28, 0.02, 0.18), creamMat, 0.005, [0, 0.088, 0]);
  addPropOutlined(bento, new THREE.BoxGeometry(0.32, 0.03, 0.22), bentoMat, 0.009, [0, 0.16, -0.14], [-1.18, 0, 0]);
  // Tiny leftover sandwich crumbs inside
  for (const [cx, cz] of [[-0.06, 0.02], [0.05, -0.02], [0.01, 0.04]]) {
    addPropOutlined(bento, new THREE.SphereGeometry(0.016, 8, 6), crumbMat, 0.004, [cx, 0.105, cz]);
  }
  g.add(bento);

  // 3. Twin Potted Shrubs framing left & right edges (keeps center silhouettes 100% clean)
  for (const px of [-1.52, 1.52]) {
    const planter = new THREE.Group();
    planter.position.set(px, 0, -0.52);
    addPropOutlined(planter, new THREE.CylinderGeometry(0.23, 0.17, 0.34, 14), potMat, 0.012, [0, 0.17, 0]);
    addPropOutlined(planter, new THREE.TorusGeometry(0.23, 0.035, 8, 18), potMat, 0.010, [0, 0.34, 0], [Math.PI * 0.5, 0, 0]);
    const puffs = [
      [0, 0.54, 0, 0.25],
      [-0.14, 0.46, 0.06, 0.18],
      [0.14, 0.48, 0.04, 0.19],
      [0.02, 0.72, -0.04, 0.17],
    ];
    for (const [lx, ly, lz, r] of puffs) {
      addPropOutlined(planter, new THREE.SphereGeometry(r, 12, 10), leafMat, 0.011, [lx, ly, lz]);
    }
    g.add(planter);
  }

  // 4. Courtyard Noticeboard on brick wall upper-right (away from Hero's left bubble zone!)
  const board = new THREE.Group();
  board.position.set(1.22, 1.88, -0.82);
  addPropOutlined(board, new THREE.BoxGeometry(0.92, 0.58, 0.05), woodMat, 0.012, [0, 0, 0]);
  const faceMat = new THREE.MeshBasicMaterial({ map: createNoticeboardTexture(), toneMapped: false });
  const facePlane = new THREE.Mesh(new THREE.PlaneGeometry(0.82, 0.50), faceMat);
  facePlane.position.z = 0.032;
  facePlane.userData.noOutline = true;
  board.add(facePlane);
  g.add(board);

  return g;
}

export function createLie60Driver({ alleySceneObj, renderViewWithInk, width = 1280, height = 720 }) {
  const scene = alleySceneObj.scene;
  const { heroFront, stageOffsets, setStageSun } = alleySceneObj.refs;
  const sx = stageOffsets.sx;
  heroFront.root.visible = false;

  // Add clean courtyard props to stage
  const dressing = buildCourtyardDressing(sx);
  scene.add(dressing);

  const deps = {
    createCharacter,
    createNormalOutlineMesh,
    createFullFaceOverlayMesh,
    headR: HEAD_R,
    headCenterY: HEAD_YC,
    torsoCenterY: 0.22,
  };

  // Locked Hero (signature white 3-tuft cowlick hair + upgraded hoodie/sneakers)
  const hero = createCharacter({
    gender: 'male',
    hairStyle: 'hero_white_cowlick',
    hasHoodie: true,
    skinHex: '#FFFFFF',
    height: 1.74,
    expression: 'smug',
  });
  if (hero.badge) hero.badge.visible = false;
  if (hero.levelBadge) hero.levelBadge.visible = false;
  scene.add(hero.root);
  const heroCowlick = hero.root.getObjectByName('hero_white_cowlick_hair');

  // Locked Maya (female_base + slim build + 3D belt + winged lashes)
  const maya = createScriptCharacter(
    'female_base',
    {
      body: { build: 'slim', headShape: 'round' },
      hair: { style: 'long_wavy', color: '#5A3322', accessory: 'bow', accessoryColor: '#F5C451' },
      outfit: {
        type: 'dress_aline',
        primaryColor: '#E04F67',
        secondaryColor: '#FFFFFF',
        accentColor: '#F5C451',
        pantsColor: '#2B2F42',
        shoeStyle: 'mary_jane',
        shoeColor: '#2B164A',
      },
    },
    deps
  );
  if (maya.badge) maya.badge.visible = false;
  if (maya.levelBadge) maya.levelBadge.visible = false;
  scene.add(maya.root);

  // Crimson 3D Lie Bubble #1 ("ATE IT")
  const bubble1 = createLieBubbleFX({
    label: 'ATE IT',
    tier: 'big',
    width: 0.80,
    height: 0.39,
    depth: 0.14,
    createNormalOutlineMesh,
  });
  scene.add(bubble1.root);

  // Crimson 3D Lie Bubble #2 ("LIE #2") stacked above #1 in Batch 2+
  const bubble2 = createLieBubbleFX({
    label: 'LIE #2',
    tier: 'big',
    width: 0.86,
    height: 0.41,
    depth: 0.15,
    createNormalOutlineMesh,
  });
  scene.add(bubble2.root);

  const cam = new THREE.PerspectiveCamera(38, width / height, 0.1, 100);
  const baseHipYHero = hero.pivots.hip.position.y;
  const baseHipYMaya = maya.pivots.hip.position.y;

  function applyCharPose(charObj, baseHipY, spec) {
    charObj.root.position.set(sx + spec.pos[0], spec.pos[1], spec.pos[2]);
    charObj.root.rotation.y = spec.rotY || 0;
    charObj.pivots.hip.position.y = baseHipY + (spec.hipY || 0);
    const hr = spec.headRot || [0, 0, 0];
    charObj.pivots.head.rotation.set(hr[0], hr[1], hr[2]);
    if (spec.armL) charObj.setArmPose('l', spec.armL);
    if (spec.armR) charObj.setArmPose('r', spec.armR);
    if (spec.legL) charObj.setLegPose('l', spec.legL);
    if (spec.legR) charObj.setLegPose('r', spec.legR);
    charObj.faceCtrl.update(spec.expr || 'neutral', spec.face || {});
  }

  function renderFrame(frameIdx) {
    const st = getLie60FrameState(frameIdx);

    applyCharPose(hero, baseHipYHero, st.hero);
    if (heroCowlick) {
      heroCowlick.rotation.z = st.hero.cowlickRotZ || 0;
    }
    applyCharPose(maya, baseHipYMaya, st.maya);

    const b = st.bubble || { visible: false };
    bubble1.setState({
      ...b,
      pos: b.pos ? [sx + b.pos[0], b.pos[1], b.pos[2]] : undefined,
    });

    const b2 = st.bubble2 || { visible: false };
    bubble2.setState({
      ...b2,
      pos: b2.pos ? [sx + b2.pos[0], b2.pos[1], b2.pos[2]] : undefined,
    });

    const c = st.cam;
    const sh = c.shake || [0, 0];
    cam.fov = c.fov || 38;
    cam.updateProjectionMatrix();
    cam.position.set(sx + c.pos[0] + sh[0], c.pos[1] + sh[1], c.pos[2]);
    cam.up.set(0, 1, 0);
    cam.lookAt(sx + c.look[0] + sh[0] * 0.5, c.look[1] + sh[1] * 0.5, c.look[2]);
    if (c.rollDeg) {
      cam.rotateZ(THREE.MathUtils.degToRad(c.rollDeg));
    }
    cam.updateMatrixWorld();

    setStageSun(sx, 0);
    renderViewWithInk(scene, cam);
    return st;
  }

  // Deterministic 2D comic post overlay (pop speedlines + subtle selective DOF vignette)
  function drawFxOverlay(ctx, W, H, camSpec = {}) {
    const speed = camSpec.speedlines || 0;
    if (speed > 0.01) {
      ctx.save();
      const cx = W * 0.44;
      const cy = H * 0.30;
      ctx.strokeStyle = `rgba(255, 250, 224, ${(0.55 * speed).toFixed(3)})`;
      for (let i = 0; i < 36; i++) {
        const a = (i / 36) * Math.PI * 2;
        const inner = 210 + (i % 3) * 55;
        const outer = Math.max(W, H) * 0.85;
        ctx.lineWidth = i % 2 === 0 ? 4 : 2;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner);
        ctx.lineTo(cx + Math.cos(a) * outer, cy + Math.sin(a) * outer);
        ctx.stroke();
      }
      ctx.restore();
    }

    const dof = camSpec.dof || 0;
    if (dof > 0.01) {
      ctx.save();
      const grad = ctx.createRadialGradient(W * 0.45, H * 0.44, H * 0.28, W * 0.50, H * 0.50, W * 0.72);
      grad.addColorStop(0, 'rgba(18, 12, 34, 0)');
      grad.addColorStop(1, `rgba(18, 12, 34, ${(0.34 * dof).toFixed(3)})`);
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
    }
  }

  return { renderFrame, drawFxOverlay };
}
