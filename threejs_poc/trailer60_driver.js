import * as THREE from 'three';
import { createFaceController } from './face_engine.js';
import { evalClip, resolveRig, applyPose } from './anim_clips.js';
import { evaluateFrame, STORYBOARD_FRAMES, TOTAL_FRAMES, FPS } from './trailer60_timeline.js';

function createDynamicBadgeSprite(scaleHeight = 0.42) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false });
  const sprite = new THREE.Sprite(mat);
  const aspect = canvas.width / canvas.height;
  const baseW = scaleHeight * aspect;
  const baseH = scaleHeight;
  sprite.scale.set(baseW, baseH, 1);
  sprite.renderOrder = 25;
  sprite.userData.noOutline = true;

  let lastKey = '';
  function update(text = '900', color = '#FFFFFF', popScale = 1.0) {
    const key = `${text}|${color}`;
    if (key !== lastKey) {
      lastKey = key;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.font = '900 168px "Arial Black", "Helvetica Neue", Arial, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.lineJoin = 'round';
      ctx.lineWidth = 24;
      ctx.strokeStyle = '#15151C';
      ctx.strokeText(String(text), canvas.width * 0.5, canvas.height * 0.54);
      ctx.fillStyle = color;
      ctx.fillText(String(text), canvas.width * 0.5, canvas.height * 0.54);
      tex.needsUpdate = true;
    }
    sprite.scale.set(baseW * popScale, baseH * popScale, 1);
  }

  update('900', '#FFFFFF', 1.0);
  return { sprite, update };
}

function attachFaceController(charObj, size = 512) {
  const ctrl = createFaceController(size);
  if (charObj?.faceMesh) {
    const mat = charObj.faceMesh.material.clone();
    mat.map = ctrl.texture;
    mat.transparent = true;
    mat.alphaTest = 0.01;
    mat.depthWrite = false;
    mat.needsUpdate = true;
    charObj.faceMesh.material = mat;
    charObj.faceMesh.userData.noOutline = true;
  }
  return ctrl;
}

function makeCharRigAdapter(charObj) {
  const rig = resolveRig(charObj.root, {
    root: charObj.root,
    body: charObj.pivots?.hip || null,
    head: charObj.pivots?.head || null,
    armL: null, armR: null, forearmL: null, forearmR: null,
    legL: null, legR: null, kneeL: null, kneeR: null,
  });
  return { rig, charObj };
}

function applyCharacterPose(adapter, pose, baseY = 0) {
  const { rig, charObj } = adapter;
  const origScale = charObj.root.scale.y > 0 ? charObj.root.userData.baseScale || charObj.root.scale.y : 1;
  if (!charObj.root.userData.baseScale) charObj.root.userData.baseScale = origScale;
  const baseS = charObj.root.userData.baseScale;

  applyPose(rig, pose, baseY);
  // Preserve character's real height scale while applying squash & stretch
  const invXZ = 1 / Math.sqrt(Math.max(0.7, pose.squashY));
  charObj.root.scale.set(baseS * invXZ, baseS * pose.squashY, baseS * invXZ);
  if (charObj.pivots?.hip) {
    charObj.pivots.hip.position.y = 0.49;
  }
  if (typeof charObj.setArmPose === 'function') {
    charObj.setArmPose('l', { swingX: pose.armLX, swingZ: pose.armLZ, bend: Math.max(0.18, -pose.forearmLX + 0.35), bendOut: 0.25 });
    charObj.setArmPose('r', { swingX: pose.armRX, swingZ: pose.armRZ, bend: Math.max(0.18, -pose.forearmRX + 0.35), bendOut: 0.25 });
  }
  if (typeof charObj.setLegPose === 'function') {
    charObj.setLegPose('l', { swingX: pose.legLX, swingZ: 0, bend: Math.max(0.08, pose.kneeLX) });
    charObj.setLegPose('r', { swingX: pose.legRX, swingZ: 0, bend: Math.max(0.08, pose.kneeRX) });
  }
}

function drawFxOverlay(ctx, W, H, fx) {
  if (!fx) return;

  if (fx.whipBlur > 0.01) {
    ctx.save();
    ctx.fillStyle = `rgba(255, 255, 255, ${Math.min(0.24, fx.whipBlur * 0.20)})`;
    for (let i = 0; i < 6; i++) {
      const y = (i / 6) * H + (H / 12);
      ctx.fillRect(0, y, W, 6 + fx.whipBlur * 18);
    }
    ctx.restore();
  }

  if (fx.shockwave > 0.01 && fx.shockwave < 0.999) {
    const t = fx.shockwave;
    const rad = Math.hypot(W, H) * 0.52 * t;
    const alpha = Math.max(0, (1 - t) * 0.85);
    ctx.save();
    ctx.strokeStyle = `rgba(255, 255, 255, ${alpha})`;
    ctx.lineWidth = Math.max(2, (1 - t) * 34);
    ctx.beginPath();
    ctx.arc(W * 0.5, H * 0.48, rad, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
  }

  if (fx.irisRewind > 0.01) {
    const h = Math.min(H * 0.5, H * 0.52 * fx.irisRewind);
    ctx.save();
    ctx.fillStyle = '#0B0C12';
    ctx.fillRect(0, 0, W, h);
    ctx.fillRect(0, H - h, W, h);
    ctx.restore();
  }

  if (fx.vignette > 0.01) {
    ctx.save();
    const g = ctx.createRadialGradient(W * 0.5, H * 0.5, H * 0.30, W * 0.5, H * 0.5, Math.hypot(W, H) * 0.58);
    g.addColorStop(0, 'rgba(0, 0, 0, 0)');
    g.addColorStop(1, `rgba(10, 12, 22, ${Math.min(0.75, fx.vignette)})`);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  if (fx.fadeBlack > 0.01) {
    ctx.save();
    ctx.fillStyle = `rgba(0, 0, 0, ${Math.min(1, fx.fadeBlack)})`;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }
}

export function createTrailer60Driver({ skylineSceneObj, alleySceneObj, renderViewWithInk, width = 1280, height = 720 }) {
  const {
    hero,
    heroBadge: oldHeroBadge,
    crowd,
    heroFront,
    heroRoom,
    heroJoy,
    stageOffsets,
    setAlleySun,
    setStageSun,
    setRoomSun,
    setJoySun,
  } = alleySceneObj.refs;

  const { sx, rx, jx } = stageOffsets;

  // Hide static alley badge and use dynamic color/text/scale badge attached cleanly above Hero's head
  if (oldHeroBadge) oldHeroBadge.visible = false;
  const dynBadge = createDynamicBadgeSprite(0.42);
  alleySceneObj.scene.add(dynBadge.sprite);

  // One face controller per Hero instance + shared deterministic controllers for crowd variety
  const heroFaces = {
    alley: attachFaceController(hero, 512),
    front: attachFaceController(heroFront, 512),
    room: attachFaceController(heroRoom, 512),
    joy: attachFaceController(heroJoy, 512),
  };
  const crowdFaces = crowd.map((fan) => attachFaceController(fan, 256));

  const heroRigs = {
    alley: makeCharRigAdapter(hero),
    front: makeCharRigAdapter(heroFront),
    room: makeCharRigAdapter(heroRoom),
    joy: makeCharRigAdapter(heroJoy),
  };
  const crowdRigs = crowd.map((fan) => makeCharRigAdapter(fan));
  const crowdBasePos = crowd.map((fan) => fan.root.position.clone());

  const cam = new THREE.PerspectiveCamera(44, width / height, 0.1, 900);

  function setCam(pos, look, fov, roll) {
    cam.position.set(pos[0], pos[1], pos[2]);
    cam.fov = fov;
    cam.aspect = width / height;
    cam.updateProjectionMatrix();
    cam.lookAt(look[0], look[1], look[2]);
    cam.rotation.z += roll || 0;
  }

  function placeHero(key, xOff, zOff, state) {
    const adapter = heroRigs[key];
    const face = heroFaces[key];
    const [hx, hy, hz] = state.hero.pos;
    adapter.charObj.root.position.set(xOff + hx, hy, zOff + hz);
    adapter.charObj.root.rotation.set(0, state.hero.rotY, 0);
    applyCharacterPose(adapter, state.hero.pose, hy);
    face.update(state.hero.face.preset, state.hero.face.overrides);

    dynBadge.sprite.visible = true;
    dynBadge.update(state.badge.text, state.badge.color, state.badge.scale);
    dynBadge.sprite.position.set(xOff + hx, hy + 1.96 + state.hero.pose.bobY, zOff + hz);
  }

  function renderFrame(frameRaw, targetCtx = null) {
    const state = evaluateFrame(frameRaw);
    skylineSceneObj.seekToFrame(state.frame);
    alleySceneObj.seekToFrame(0); // update sky time without overriding trailer60 poses

    let activeScene = alleySceneObj.scene;
    dynBadge.sprite.visible = false;

    if (state.scene === 'city_overhead') {
      activeScene = skylineSceneObj.scene;
      setCam(state.camPos, state.camLook, state.fov, state.camRoll);
    } else if (state.scene === 'city_street') {
      activeScene = skylineSceneObj.scene;
      setCam(state.camPos, state.camLook, state.fov, state.camRoll);
    } else if (state.scene === 'room_sunrays') {
      const originX = rx;
      const originZ = -0.65;
      placeHero('room', originX, originZ, state);
      setCam(
        [originX + state.camPos[0] * 0.65, state.camPos[1] - 0.14, originZ + state.camPos[2] * 0.72],
        [originX + state.camLook[0], state.camLook[1] - 0.12, originZ + state.camLook[2]],
        Math.max(40, state.fov + 8),
        state.camRoll
      );
      setRoomSun();
    } else if (state.scene === 'brick_wall_closeup') {
      placeHero('front', sx, 0, state);
      setCam(
        [sx + state.camPos[0], state.camPos[1] - 0.24, state.camPos[2] + 0.85],
        [sx + state.camLook[0], state.camLook[1] - 0.22, state.camLook[2]],
        Math.max(36, state.fov + 6),
        state.camRoll
      );
      setStageSun(sx, 0);
    } else if (state.scene === 'brick_wall') {
      placeHero('front', sx, 0, state);
      setCam(
        [sx + state.camPos[0], state.camPos[1] - 0.18, state.camPos[2] + 0.90],
        [sx + state.camLook[0], state.camLook[1] - 0.18, state.camLook[2]],
        Math.max(40, state.fov + 4),
        state.camRoll
      );
      setStageSun(sx, 0);
    } else if (state.scene === 'rooftop_sunset') {
      placeHero('joy', jx, 0, state);
      setCam(
        [jx + state.camPos[0], state.camPos[1] - 0.22, state.camPos[2] + 0.95],
        [jx + state.camLook[0], state.camLook[1] - 0.22, state.camLook[2]],
        Math.max(38, state.fov + 6),
        state.camRoll
      );
      setJoySun();
    } else if (state.scene === 'alley_back' || state.scene === 'alley_crowd_closeup') {
      placeHero('alley', 0, 0, state);
      hero.root.visible = state.scene === 'alley_back';
      dynBadge.sprite.visible = state.scene === 'alley_back';

      for (let i = 0; i < crowd.length; i++) {
        const bp = crowdBasePos[i];
        crowd[i].root.position.set(bp.x, 0, bp.z);
        crowd[i].root.rotation.set(0, 0, 0);
        const clipPose = evalClip(state.crowd.clip, state.time, { twos: true, phase: i * 0.43 });
        applyCharacterPose(crowdRigs[i], clipPose, 0);
        crowdFaces[i].update(state.crowd.face.preset, state.crowd.face.overrides);
      }

      const yOff = state.scene === 'alley_back' ? -0.14 : -0.18;
      setCam(
        [state.camPos[0], state.camPos[1] + yOff, state.camPos[2] + (state.scene === 'alley_back' ? 0.25 : 0.0)],
        [state.camLook[0], state.camLook[1] + yOff, state.camLook[2]],
        state.fov,
        state.camRoll
      );
      setAlleySun(0, state.scene === 'alley_crowd_closeup' ? -6 : -4, state.scene === 'alley_back' ? cam : null);
    }

    renderViewWithInk(activeScene, cam);

    if (targetCtx) {
      drawFxOverlay(targetCtx, width, height, state.fx);
    }
    return state;
  }

  return {
    FPS,
    TOTAL_FRAMES,
    STORYBOARD_FRAMES,
    renderFrame,
    drawFxOverlay,
  };
}
