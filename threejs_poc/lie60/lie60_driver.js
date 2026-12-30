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
import { createStreetStage, STREET_OFFSET_Z } from './stage_street.js';
import { createMegaLieOrb } from './mega_lie_orb.js';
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

  ctx.fillStyle = 'rgba(110, 68, 34, 0.22)';
  for (let i = 0; i < 90; i++) {
    const x = (i * 73) % 500;
    const y = (i * 47) % 310;
    ctx.fillRect(x, y, 6, 4);
  }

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

  ctx.fillStyle = '#D7F3FF';
  ctx.fillRect(274, 54, 196, 164);
  ctx.strokeRect(274, 54, 196, 164);
  ctx.fillStyle = '#2B7A9E';
  ctx.fillRect(296, 82, 150, 16);
  ctx.fillRect(296, 114, 120, 14);
  ctx.fillRect(296, 144, 140, 14);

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

  const bench = new THREE.Group();
  bench.position.set(0.0, 0, -0.58);
  addPropOutlined(bench, new THREE.BoxGeometry(1.76, 0.08, 0.44), woodMat, 0.012, [0, 0.46, 0]);
  addPropOutlined(bench, new THREE.BoxGeometry(1.76, 0.16, 0.06), woodMat, 0.012, [0, 0.80, -0.20], [-0.12, 0, 0]);
  for (const bx of [-0.74, 0.74]) {
    addPropOutlined(bench, new THREE.BoxGeometry(0.09, 0.46, 0.40), ironMat, 0.010, [bx, 0.23, 0]);
    addPropOutlined(bench, new THREE.BoxGeometry(0.07, 0.44, 0.07), ironMat, 0.010, [bx, 0.66, -0.18], [-0.12, 0, 0]);
  }
  g.add(bench);

  const bento = new THREE.Group();
  bento.position.set(0.02, 0.505, -0.52);
  bento.rotation.y = 0.18;
  addPropOutlined(bento, new THREE.BoxGeometry(0.32, 0.09, 0.22), bentoMat, 0.009, [0, 0.045, 0]);
  addPropOutlined(bento, new THREE.BoxGeometry(0.28, 0.02, 0.18), creamMat, 0.005, [0, 0.088, 0]);
  addPropOutlined(bento, new THREE.BoxGeometry(0.32, 0.03, 0.22), bentoMat, 0.009, [0, 0.16, -0.14], [-1.18, 0, 0]);
  for (const [cx, cz] of [[-0.06, 0.02], [0.05, -0.02], [0.01, 0.04]]) {
    addPropOutlined(bento, new THREE.SphereGeometry(0.016, 8, 6), crumbMat, 0.004, [cx, 0.105, cz]);
  }
  g.add(bento);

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

  const courtyardDressing = buildCourtyardDressing(sx);
  scene.add(courtyardDressing);

  const streetStage = createStreetStage({ sx, createNormalOutlineMesh });
  scene.add(streetStage.root);

  const deps = {
    createCharacter,
    createNormalOutlineMesh,
    createFullFaceOverlayMesh,
    headR: HEAD_R,
    headCenterY: HEAD_YC,
    torsoCenterY: 0.22,
  };

  function prepChar(c, visible = true) {
    if (c.badge) c.badge.visible = false;
    if (c.levelBadge) c.levelBadge.visible = false;
    c.root.visible = visible;
    scene.add(c.root);
    return { obj: c, baseHipY: c.pivots.hip.position.y };
  }

  // 1. Locked Hero
  const heroRec = prepChar(createCharacter({
    gender: 'male',
    hairStyle: 'hero_white_cowlick',
    hasHoodie: true,
    skinHex: '#FFFFFF',
    height: 1.74,
    expression: 'smug',
  }), true);
  const heroCowlick = heroRec.obj.root.getObjectByName('hero_white_cowlick_hair');

  // 2. Locked Maya
  const mayaRec = prepChar(createScriptCharacter('female_base', {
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
  }, deps), true);

  // 3. Toby (Cafeteria Kid)
  const tobyRec = prepChar(createScriptCharacter('male_base', {
    body: { build: 'kid_pear', headShape: 'round' },
    hair: { style: 'curly_afro', color: '#6A3D24' },
    outfit: {
      type: 'tshirt',
      primaryColor: '#5CC8B8',
      secondaryColor: '#E8F7F7',
      graphic: 'donut',
      pantsColor: '#222838',
      shoeStyle: 'sneaker',
      shoeColor: '#EE7B30',
    },
    faceDetails: { freckles: true },
  }, deps), false);

  // 4. Pedestrian #1 ("OMW")
  const ped1Rec = prepChar(createScriptCharacter('male_base', {
    body: { build: 'short_round', headShape: 'round' },
    hair: { style: 'elder_side_tufts', color: '#E6DCD6' },
    outfit: {
      type: 'long_coat',
      primaryColor: '#8FB5B8',
      secondaryColor: '#F4F1EA',
      pantsColor: '#2D3040',
      shoeStyle: 'dress_shoe',
      shoeColor: '#5C3A28',
    },
    accessories: { glasses: 'round', glassesColor: '#5A3A28', scarf: '#1E7C83' },
    faceDetails: { bushyBrows: true, propColor: '#E6DCD6', ageLines: true },
  }, deps), false);

  // 5. Pedestrian #2 ("BUSY")
  const ped2Rec = prepChar(createScriptCharacter('male_base', {
    body: { build: 'standard', headShape: 'tall_oval' },
    hair: { style: 'parted_dome', color: '#3B2820' },
    outfit: {
      type: 'suit_tie',
      primaryColor: '#3A4A6B',
      secondaryColor: '#FFFFFF',
      accentColor: '#F4A261',
      pantsColor: '#263047',
      shoeStyle: 'dress_shoe',
      shoeColor: '#1E1A2A',
    },
    accessories: { glasses: 'square' },
  }, deps), false);

  // 6. VIP Mayor Vance
  const mayorRec = prepChar(createScriptCharacter('male_base', {
    body: { build: 'short_round', headShape: 'round' },
    hair: { style: 'elder_side_tufts', color: '#D0CBD2' },
    outfit: {
      type: 'suit_tie',
      primaryColor: '#232432',
      secondaryColor: '#FFFFFF',
      accentColor: '#F5C451',
      pantsColor: '#1A1B27',
      shoeStyle: 'dress_shoe',
      shoeColor: '#171522',
    },
    accessories: { glasses: 'square', glassesColor: '#2B164A' },
    faceDetails: { bushyBrows: true, propColor: '#D0CBD2', ageLines: true },
  }, deps), false);

  // 7. Towering Bodyguards #1 & #2
  const guardSpec = {
    body: { build: 'buff_broad', headShape: 'square_jaw' },
    hair: { style: 'parted_dome', color: '#2A2934' },
    outfit: {
      type: 'suit_tie',
      primaryColor: '#1E1F2A',
      secondaryColor: '#FFFFFF',
      accentColor: '#E63946',
      pantsColor: '#171822',
      shoeStyle: 'dress_shoe',
      shoeColor: '#121218',
    },
    accessories: { glasses: 'square', glassesColor: '#14111D' },
  };
  const guard1Rec = prepChar(createScriptCharacter('male_base', guardSpec, deps), false);
  const guard2Rec = prepChar(createScriptCharacter('male_base', guardSpec, deps), false);

  // 8. Procedural 3D Lie Bubbles + Giant Eclipse Mega-Lie Orb + Maya Finale Twist Bubble
  const bubble1 = createLieBubbleFX({ label: 'ATE IT', tier: 'big', width: 0.80, height: 0.39, depth: 0.14, createNormalOutlineMesh });
  const bubble2 = createLieBubbleFX({ label: 'LIE #2', tier: 'big', width: 0.86, height: 0.41, depth: 0.15, createNormalOutlineMesh });
  const bubble3 = createLieBubbleFX({ label: 'SO GUILTY', tier: 'big', width: 0.94, height: 0.41, depth: 0.15, createNormalOutlineMesh });
  const bubble4 = createLieBubbleFX({ label: 'NOPE!', tier: 'big', width: 0.86, height: 0.41, depth: 0.15, createNormalOutlineMesh });
  const ped1Bubble = createLieBubbleFX({ label: 'OMW', tier: 'small', width: 0.56, height: 0.28, depth: 0.12, createNormalOutlineMesh });
  const ped2Bubble = createLieBubbleFX({ label: 'BUSY', tier: 'small', width: 0.58, height: 0.28, depth: 0.12, createNormalOutlineMesh });
  const megaOrb = createMegaLieOrb({ label: '100% LIES', radius: 1.52, createNormalOutlineMesh });
  const mayaLieBubble = createLieBubbleFX({ label: 'SO MAD!', tier: 'big', width: 0.96, height: 0.44, depth: 0.16, createNormalOutlineMesh });
  scene.add(
    bubble1.root,
    bubble2.root,
    bubble3.root,
    bubble4.root,
    ped1Bubble.root,
    ped2Bubble.root,
    megaOrb.root,
    megaOrb.shadowMesh,
    mayaLieBubble.root
  );

  const cam = new THREE.PerspectiveCamera(38, width / height, 0.1, 160);

  function applyCharPose(rec, spec, oz) {
    if (!spec || spec.visible === false) {
      rec.obj.root.visible = false;
      return;
    }
    rec.obj.root.visible = true;
    rec.obj.root.position.set(sx + spec.pos[0], spec.pos[1], oz + spec.pos[2]);
    rec.obj.root.rotation.y = spec.rotY || 0;
    rec.obj.pivots.hip.position.y = rec.baseHipY + (spec.hipY || 0);
    const hr = spec.headRot || [0, 0, 0];
    rec.obj.pivots.head.rotation.set(hr[0], hr[1], hr[2]);
    if (spec.armL) rec.obj.setArmPose('l', spec.armL);
    if (spec.armR) rec.obj.setArmPose('r', spec.armR);
    if (spec.legL) rec.obj.setLegPose('l', spec.legL);
    if (spec.legR) rec.obj.setLegPose('r', spec.legR);
    rec.obj.faceCtrl.update(spec.expr || 'neutral', spec.face || {});
  }

  function applyBubble(fxObj, spec, oz) {
    const b = spec || { visible: false };
    fxObj.setState({
      ...b,
      pos: b.pos ? [sx + b.pos[0], b.pos[1], oz + b.pos[2]] : undefined,
    });
  }

  async function init() {
    await streetStage.initAssets();
  }

  function renderFrame(frameIdx) {
    const st = getLie60FrameState(frameIdx);
    const isStreet = st.stage === 'street';
    const oz = isStreet ? STREET_OFFSET_Z : 0;

    courtyardDressing.visible = !isStreet;
    streetStage.root.visible = isStreet;

    applyCharPose(heroRec, st.hero, oz);
    if (heroCowlick && st.hero) heroCowlick.rotation.z = st.hero.cowlickRotZ || 0;
    applyCharPose(mayaRec, st.maya, oz);
    applyCharPose(tobyRec, st.toby, oz);
    applyCharPose(ped1Rec, st.ped1, oz);
    applyCharPose(ped2Rec, st.ped2, oz);
    applyCharPose(mayorRec, st.mayor, oz);
    applyCharPose(guard1Rec, st.guard1, oz);
    applyCharPose(guard2Rec, st.guard2, oz);

    applyBubble(bubble1, st.bubble, oz);
    applyBubble(bubble2, st.bubble2, oz);
    applyBubble(bubble3, st.bubble3, oz);
    applyBubble(bubble4, st.bubble4, oz);
    applyBubble(ped1Bubble, st.ped1Bubble, oz);
    applyBubble(ped2Bubble, st.ped2Bubble, oz);
    applyBubble(mayaLieBubble, st.mayaLie, oz);

    const mo = st.megaOrb || { visible: false };
    megaOrb.setState({
      ...mo,
      pos: mo.pos ? [sx + mo.pos[0], mo.pos[1], oz + mo.pos[2]] : undefined,
      shadowPos: mo.shadowPos ? [sx + mo.shadowPos[0], mo.shadowPos[1], oz + mo.shadowPos[2]] : undefined,
    });

    if (isStreet && st.streetProps) streetStage.updateStreetProps(st.streetProps);

    const c = st.cam;
    const sh = c.shake || [0, 0];
    cam.fov = c.fov || 38;
    cam.updateProjectionMatrix();
    cam.position.set(sx + c.pos[0] + sh[0], c.pos[1] + sh[1], oz + c.pos[2]);
    cam.up.set(0, 1, 0);
    cam.lookAt(sx + c.look[0] + sh[0] * 0.5, c.look[1] + sh[1] * 0.5, oz + c.look[2]);
    if (c.rollDeg) cam.rotateZ(THREE.MathUtils.degToRad(c.rollDeg));
    cam.updateMatrixWorld();

    setStageSun(sx, oz);
    renderViewWithInk(scene, cam);
    return st;
  }

  function drawFxOverlay(ctx, W, H, camSpec = {}) {
    // 1. Ominous crimson-violet eclipse atmospheric wash during Mega-Lie climax
    const ecl = camSpec.eclipse || 0;
    if (ecl > 0.01) {
      ctx.save();
      const eg = ctx.createRadialGradient(W * 0.62, H * 0.25, H * 0.08, W * 0.50, H * 0.45, W * 0.80);
      eg.addColorStop(0, `rgba(195, 22, 62, ${(0.28 * ecl).toFixed(3)})`);
      eg.addColorStop(1, `rgba(24, 10, 42, ${(0.68 * ecl).toFixed(3)})`);
      ctx.fillStyle = eg;
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
    }

    // 2. Impact speedlines
    const speed = camSpec.speedlines || 0;
    if (speed > 0.01) {
      ctx.save();
      const cx = W * (ecl > 0.1 ? 0.60 : 0.48);
      const cy = H * 0.30;
      ctx.strokeStyle = `rgba(255, 250, 224, ${(0.58 * speed).toFixed(3)})`;
      for (let i = 0; i < 36; i++) {
        const a = (i / 36) * Math.PI * 2;
        const inner = 210 + (i % 3) * 55;
        const outer = Math.max(W, H) * 0.88;
        ctx.lineWidth = i % 2 === 0 ? 4 : 2;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner);
        ctx.lineTo(cx + Math.cos(a) * outer, cy + Math.sin(a) * outer);
        ctx.stroke();
      }
      ctx.restore();
    }

    // 3. Whip-pan horizontal streaks
    const whip = camSpec.whipBlur || 0;
    if (whip > 0.01) {
      ctx.save();
      ctx.fillStyle = `rgba(255, 245, 225, ${(0.22 * whip).toFixed(3)})`;
      ctx.fillRect(0, 0, W, H);
      ctx.strokeStyle = `rgba(255, 252, 240, ${(0.68 * whip).toFixed(3)})`;
      for (let i = 0; i < 28; i++) {
        const y = ((i + 0.5) / 28) * H;
        ctx.lineWidth = i % 3 === 0 ? 7 : 3;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(W, y);
        ctx.stroke();
      }
      ctx.restore();
    }

    // 4. Selective DOF vignette
    const dof = camSpec.dof || 0;
    if (dof > 0.01) {
      ctx.save();
      const grad = ctx.createRadialGradient(W * 0.52, H * 0.44, H * 0.28, W * 0.50, H * 0.50, W * 0.72);
      grad.addColorStop(0, 'rgba(18, 12, 34, 0)');
      grad.addColorStop(1, `rgba(18, 12, 34, ${(0.34 * dof).toFixed(3)})`);
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
    }

    // 5. Final cut-to-black binge-loop sting
    const blk = camSpec.fadeBlack || 0;
    if (blk > 0.01) {
      ctx.save();
      ctx.fillStyle = `rgba(8, 6, 14, ${Math.min(1, blk).toFixed(3)})`;
      ctx.fillRect(0, 0, W, H);
      if (blk > 0.85) {
        ctx.fillStyle = '#FFFFFF';
        ctx.font = 'bold 48px sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText('WHO IS NEXT...?', W * 0.5, H * 0.5);
      }
      ctx.restore();
    }
  }

  return { init, renderFrame, drawFxOverlay };
}
