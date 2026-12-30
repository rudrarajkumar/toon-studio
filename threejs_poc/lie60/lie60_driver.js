import * as THREE from 'three';
import {
  createCharacter,
  createNormalOutlineMesh,
  createFullFaceOverlayMesh,
  HEAD_R,
  HEAD_YC,
} from '../character_rig.js';
import { createScriptCharacter } from '../character_factory.js';
import { createLieBubbleFX } from '../lie_bubble_fx.js';
import { getLie60FrameState } from './timeline_master.js';

export function createLie60Driver({ alleySceneObj, renderViewWithInk, width = 1280, height = 720 }) {
  const scene = alleySceneObj.scene;
  const { heroFront, stageOffsets, setStageSun } = alleySceneObj.refs;
  const sx = stageOffsets.sx;
  heroFront.root.visible = false;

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
