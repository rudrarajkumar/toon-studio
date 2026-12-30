// Super-Batch B — 264 Literal 12 FPS Frames (f0193..f0456 | 16.00s..38.00s)
// VIP Mayor Vance & 2 Bodyguards strut in (empty spotless sky!), smug speech,
// 18-frame dead-air 0 dB freeze, then eclipse Mega-Lie orb ("100% LIES") erupts!

import { compileAct12FPS } from './frame12_compiler.js';

const VO_CUES_B = [
  { id: 'VO_08', speaker: 'mayor', startFrame: 255, endFrame: 295, text: 'Please, everyone! Look at this poor liar.' },
  { id: 'VO_09', speaker: 'mayor', startFrame: 305, endFrame: 361, text: 'Unlike him, I have never told a single lie.' },
];

const SFX_CUES_B = [
  { id: 'SFX_11', file: 'whoosh_strut.wav', frame: 192, gainDb: -1, note: 'VIP Mayor & 2 Bodyguards enter right' },
  { id: 'SFX_12', file: 'boom_rumble.wav', frame: 394, gainDb: -3, note: 'Ominous rumble as crimson spark ignites above Mayor' },
  { id: 'SFX_13', file: 'pop_stack_heavy.wav', frame: 408, gainDb: 1, note: 'MEGA-LIE 100% LIES orb explodes overhead' },
  { id: 'SFX_14', file: 'boom_rumble.wav', frame: 409, gainDb: 0, note: 'Deep eclipse bass shockwave' },
];

const ACT_B = compileAct12FPS({
  batchId: 'superbatchB',
  startFrame: 193,
  endFrame: 456,
  fps: 12,
  voCues: VO_CUES_B,
  sfxCues: SFX_CUES_B,
  buildFrame(f, time, H) {
    const mayorVo = H.activeVoBySpeaker.mayor;
    const isFreeze = f >= 373 && f <= 390;
    const isIgnite = f >= 391 && f <= 408;
    const isEclipse = f >= 409;

    // Background cars pause during dead-air freeze & eclipse shock!
    const freezeCarT = Math.min(f, 372);
    const car1X = -9.5 + ((freezeCarT - 69) * 0.22) % 22.0;
    const car2X = 11.0 - ((freezeCarT - 69) * 0.18) % 23.0;

    // Crowd parts cleanly left during f0193..f0224 to frame Mayor's spotless sky on the right
    const tPart = H.smoothstep(H.clamp((f - 193) / 28, 0, 1));
    const heroX = H.lerp(-0.10, -1.02, tPart);
    const mayaX = H.lerp(1.42, -0.26, tPart);
    const tobyX = H.lerp(-1.18, -1.82, tPart);
    const ped1X = H.lerp(-2.15, -2.75, tPart);
    const ped2X = H.lerp(2.35, -3.45, tPart);

    // Mayor + 2 Bodyguards strut in from right (f0193..f0246)
    const tVip = H.smoothstep(H.clamp((f - 193) / 50, 0, 1));
    const mayorX = H.lerp(5.20, 1.65, tVip);
    const guard1X = mayorX - 0.72;
    const guard2X = mayorX + 0.76;
    const vipWalking = f < 246;
    const mayorWalk = H.evalLocomotionPose(f, { mode: 'walk', speed: 0.95 });
    const g1Walk = H.evalLocomotionPose(f, { mode: 'walk', speed: 0.95, phaseOffset: 2 });
    const g2Walk = H.evalLocomotionPose(f, { mode: 'walk', speed: 0.95, phaseOffset: 5 });

    // Global eye-roll upward once Mega-Lie hits!
    const allLookUp = isEclipse;
    const breath = isFreeze ? 0 : Math.sin(f * 0.35) * 0.005;

    // Mayor acting arc
    let mayorExpr = 'smug';
    let mayorFace = {
      viseme: mayorVo ? mayorVo.viseme : 'smirk',
      lookX: -0.78, lookY: 0.0, blink: f === 384,
    };
    let mayorHeadRot = [0, -0.18, 0];
    let mayorHipY = vipWalking ? mayorWalk.hipY : breath;
    let mayorArmL = vipWalking ? mayorWalk.armL : { swingX: -0.12, swingZ: 0.24, bend: 0.56, bendOut: 0.12 };
    let mayorArmR = vipWalking ? mayorWalk.armR : { swingX: -0.12, swingZ: -0.24, bend: 0.56, bendOut: 0.12 };

    if (f >= 255 && f <= 295) {
      // Points left at Hero's 4-bubble stack ("Look at this poor liar.")
      mayorArmL = { swingX: -0.20, swingZ: 1.78, bend: 0.34, bendOut: 0.16 };
      mayorArmR = { swingX: -0.16, swingZ: -0.34, bend: 0.72, bendOut: 0.14 };
      mayorHeadRot = [0.02, -0.26, 0.04];
    } else if (f >= 305 && f <= 361) {
      // Grand boast palms-open pose under empty sky ("I have never told a single lie.")
      const wave = Math.sin(f * 0.6) * 0.10;
      mayorArmL = { swingX: -0.24, swingZ: 0.72 + wave, bend: 0.78, bendOut: 0.28 };
      mayorArmR = { swingX: -0.24, swingZ: -0.72 - wave, bend: 0.78, bendOut: 0.28 };
      mayorHeadRot = [-0.08, -0.14, -0.02];
    } else if (isIgnite) {
      mayorExpr = f < 401 ? 'smug' : 'wide_panic';
      mayorFace = {
        viseme: f < 401 ? 'smirk' : 'wavy_gritted',
        lookX: -0.25, lookY: f < 401 ? -0.35 : -0.96,
        sweat: f >= 402, sweatOffset: (f * 10) % 72,
      };
      mayorHeadRot = [f < 401 ? -0.04 : -0.18, -0.08, 0];
    } else if (isEclipse) {
      const dt = f - 409;
      mayorExpr = dt < 4 ? 'cringe' : 'shock';
      mayorFace = {
        viseme: dt < 4 ? 'wavy_gritted' : 'vis_O',
        lookX: 0.0, lookY: -1.0,
        sweat: true, sweatOffset: (f * 10) % 72, blush: true,
      };
      mayorHipY = dt === 0 ? -0.095 : dt === 1 ? -0.065 : -0.025;
      mayorHeadRot = dt < 4 ? [0.10, 0, -0.04] : [-0.22, 0, 0];
      mayorArmL = { swingX: -0.40, swingZ: dt === 0 ? 0.85 : 0.42, bend: 1.05, bendOut: 0.22 };
      mayorArmR = { swingX: -0.40, swingZ: dt === 0 ? -0.85 : -0.42, bend: 1.05, bendOut: 0.22 };
    }

    const mayor = {
      visible: true,
      pos: [mayorX, 0, 0.28], rotY: -0.28, hipY: mayorHipY,
      headRot: mayorHeadRot,
      expr: mayorExpr, face: mayorFace,
      armL: mayorArmL, armR: mayorArmR,
      legL: vipWalking ? mayorWalk.legL : { swingX: 0, bend: 0.06 },
      legR: vipWalking ? mayorWalk.legR : { swingX: 0, bend: 0.06 },
    };

    function makeGuard(gx, walk) {
      return {
        visible: true,
        pos: [gx, 0, -0.28], rotY: -0.22,
        hipY: vipWalking ? walk.hipY : 0,
        headRot: allLookUp ? [-0.12, 0, 0] : isIgnite && f >= 402 ? [-0.08, 0, 0] : [0, -0.10, 0],
        expr: allLookUp ? 'shock' : 'neutral',
        face: {
          viseme: allLookUp ? 'vis_O' : 'flat',
          lookX: allLookUp ? 0.0 : -0.55,
          lookY: allLookUp ? -1.0 : (isIgnite && f >= 402 ? -0.85 : 0.0),
        },
        armL: vipWalking ? walk.armL : { swingX: -0.14, swingZ: 0.24, bend: allLookUp ? 0.85 : 0.42, bendOut: 0.14 },
        armR: vipWalking ? walk.armR : { swingX: -0.14, swingZ: -0.24, bend: allLookUp ? 0.85 : 0.42, bendOut: 0.14 },
        legL: vipWalking ? walk.legL : { swingX: 0, bend: 0.06 },
        legR: vipWalking ? walk.legR : { swingX: 0, bend: 0.06 },
      };
    }

    // Hero, Maya, Toby & Pedestrians watch Mayor, then freeze & roll ONLY eyes upward on f0409+
    const hero = {
      visible: true,
      pos: [heroX, 0, 0.24], rotY: 0.30, hipY: f < 221 ? Math.abs(Math.sin(f * 0.9)) * 0.025 : 0,
      headRot: allLookUp ? [-0.10, 0.22, 0] : [0, 0.20, 0],
      cowlickRotZ: isEclipse && f <= 411 ? 0.16 : 0,
      expr: allLookUp ? 'shock' : 'wide_panic',
      face: {
        viseme: allLookUp ? 'vis_O' : 'wavy_gritted',
        lookX: allLookUp ? 0.45 : 0.90,
        lookY: allLookUp ? -1.0 : (isIgnite && f >= 400 ? -0.65 : 0.02),
        sweat: !allLookUp, sweatOffset: (f * 7) % 72, blush: f >= 255 && f <= 300,
      },
      armL: { swingX: -0.18, swingZ: 0.26, bend: 0.70, bendOut: 0.14 },
      armR: { swingX: -0.18, swingZ: -0.26, bend: 0.70, bendOut: 0.14 },
      legL: { swingX: 0, bend: 0.06 }, legR: { swingX: 0, bend: 0.06 },
    };

    const maya = {
      visible: true,
      pos: [mayaX, 0, 0.32], rotY: 0.30, hipY: 0,
      headRot: allLookUp ? [-0.10, 0.20, 0] : [0, 0.18, -0.02],
      expr: allLookUp ? 'shock' : 'skeptical',
      face: {
        viseme: allLookUp ? 'vis_O' : 'flat',
        lookX: allLookUp ? 0.42 : 0.88,
        lookY: allLookUp ? -1.0 : (isIgnite && f >= 398 ? -0.72 : 0.02),
      },
      armL: { swingX: -0.12, swingZ: 0.24, bend: 0.72, bendOut: 0.14 },
      armR: { swingX: -0.12, swingZ: -0.24, bend: 0.72, bendOut: 0.14 },
      legL: { swingX: 0, bend: 0.06 }, legR: { swingX: 0, bend: 0.06 },
    };

    const toby = {
      visible: true,
      pos: [tobyX, 0, 0.30], rotY: 0.36, hipY: 0,
      headRot: allLookUp ? [-0.14, 0.20, 0] : [0, 0.22, 0],
      expr: 'shock',
      face: {
        viseme: 'vis_O',
        lookX: allLookUp ? 0.48 : 0.90,
        lookY: allLookUp ? -1.0 : 0.02,
      },
      armL: { swingX: -0.24, swingZ: 0.38, bend: 0.88, bendOut: 0.18 },
      armR: { swingX: -0.24, swingZ: -0.38, bend: 0.88, bendOut: 0.18 },
      legL: { swingX: 0, bend: 0.06 }, legR: { swingX: 0, bend: 0.06 },
    };

    const ped1 = {
      visible: true,
      pos: [ped1X, 0, -0.78], rotY: 0.42, hipY: 0,
      headRot: allLookUp ? [-0.12, 0.24, 0] : [0, 0.24, 0],
      expr: allLookUp ? 'shock' : 'neutral',
      face: { viseme: allLookUp ? 'vis_O' : 'flat', lookX: allLookUp ? 0.50 : 0.92, lookY: allLookUp ? -1.0 : 0.0 },
      armL: { swingX: -0.14, swingZ: 0.22, bend: 0.55, bendOut: 0.12 },
      armR: { swingX: -0.14, swingZ: -0.22, bend: 0.55, bendOut: 0.12 },
      legL: { swingX: 0, bend: 0.06 }, legR: { swingX: 0, bend: 0.06 },
    };

    const ped2 = {
      visible: true,
      pos: [ped2X, 0, -0.84], rotY: 0.46, hipY: 0,
      headRot: allLookUp ? [-0.12, 0.24, 0] : [0, 0.26, 0],
      expr: allLookUp ? 'shock' : 'neutral',
      face: { viseme: allLookUp ? 'vis_O' : 'flat', lookX: allLookUp ? 0.52 : 0.92, lookY: allLookUp ? -1.0 : 0.0 },
      armL: { swingX: -0.14, swingZ: 0.22, bend: 0.55, bendOut: 0.12 },
      armR: { swingX: -0.14, swingZ: -0.22, bend: 0.55, bendOut: 0.12 },
      legL: { swingX: 0, bend: 0.06 }, legR: { swingX: 0, bend: 0.06 },
    };

    // Hero's 4-bubble stack follows him cleanly on the left!
    const b1 = H.evalLieBubbleState(f, { popFrame: 10, basePos: [heroX, 2.08, 0.22], followX: heroX, scaleMul: 0.88 });
    const b2 = H.evalLieBubbleState(f, { popFrame: 42, basePos: [heroX, 2.48, 0.23], followX: heroX, scaleMul: 0.88 });
    const b3 = H.evalLieBubbleState(f, { popFrame: 132, basePos: [heroX, 2.88, 0.24], followX: heroX, scaleMul: 0.90 });
    const b4 = H.evalLieBubbleState(f, { popFrame: 170, basePos: [heroX, 3.28, 0.25], followX: heroX, scaleMul: 0.92 });

    const ped1Bubble = { visible: true, pos: [ped1X, 1.92 + Math.sin(f * 0.4) * 0.015, -0.74], scale: [0.80, 0.80, 0.80], rotZ: 0.01, tailRotZ: 0, ringAlpha: 0, burstAlpha: 0 };
    const ped2Bubble = { visible: true, pos: [ped2X, 2.04 + Math.cos(f * 0.38) * 0.015, -0.80], scale: [0.80, 0.80, 0.80], rotZ: -0.01, tailRotZ: 0, ringAlpha: 0, burstAlpha: 0 };

    // Scattered Toby tray + food remain neatly visible on left sidewalk
    const streetProps = {
      car1X, car2X,
      tray: { visible: true, pos: [-1.42, 0.025, 0.92], rot: [0, 1.6, Math.PI] },
      food1: { visible: true, pos: [-1.72, 0.01, 1.08], rot: [3.1, 1.4, 2.2] },
      food2: { visible: true, pos: [-1.14, 0.01, 0.86], rot: [4.2, 2.0, 1.5] },
      food3: { visible: true, pos: [-1.46, 0.01, 1.22], rot: [2.4, 3.0, 2.8] },
    };

    // Colossal "100% LIES" Eclipse Mega-Lie Orb state!
    let megaOrb = { visible: false };
    let eclipse = 0.0;
    if (isIgnite) {
      const u = H.clamp((f - 391) / 17, 0, 1);
      const sc = H.lerp(0.06, 0.32, u * u);
      megaOrb = {
        visible: true,
        frame: f,
        pos: [mayorX, H.lerp(1.96, 2.48, u), 0.25],
        scale: [sc, sc * 0.85, sc],
        rotZ: Math.sin(f * 1.4) * 0.06,
        boltsAlpha: u > 0.45 ? 0.55 : 0.0,
        ringAlpha: 0.0,
        shadowAlpha: H.lerp(0.0, 0.16, u),
        shadowScale: H.lerp(0.2, 0.45, u),
        shadowPos: [mayorX, 0.018, 0.25],
      };
      eclipse = H.lerp(0.0, 0.20, u);
    } else if (isEclipse) {
      const dt = f - 409;
      let sc = [1.0, 1.0, 1.0];
      if (dt === 0) sc = [1.26, 1.22, 1.26];
      else if (dt === 1) sc = [0.92, 1.08, 0.92];
      else if (dt === 2) sc = [1.05, 0.96, 1.05];
      else {
        const pulse = 1.0 + Math.sin(dt * 0.45) * 0.025;
        sc = [pulse, pulse, pulse];
      }
      megaOrb = {
        visible: true,
        frame: f,
        pos: [mayorX, 4.18 + Math.sin(dt * 0.35) * 0.05, 0.15],
        scale: sc,
        rotZ: Math.sin(dt * 0.30) * 0.025,
        boltsAlpha: 0.92,
        ringAlpha: dt === 0 ? 0.96 : dt === 1 ? 0.65 : dt === 2 ? 0.28 : 0.0,
        ringScale: dt === 0 ? 0.95 : dt === 1 ? 1.75 : 2.55,
        shadowAlpha: dt < 4 ? 0.46 : 0.38,
        shadowScale: H.lerp(0.55, 1.35, H.clamp(dt / 5, 0, 1)),
        shadowPos: [mayorX - 0.3, 0.018, 0.25],
      };
      eclipse = H.lerp(0.45, 0.28, H.clamp(dt / 12, 0, 1));
    }

    // Camera Vocabulary (Wide VIP reveal -> slow creep -> 18f freeze -> Low-angle eclipse slam!)
    let camPos = [0.15, 2.02, 6.75];
    let camLook = [0.15, 2.08, 0.0];
    let fov = 41.0;
    let rollDeg = 0.0;
    let shake = [0, 0];
    let dof = 0.0;
    let speedlines = 0.0;

    if (f <= 252) {
      camPos = [0.20, 2.02, 6.80];
      camLook = [0.15, 2.10, 0.0];
      fov = 41.5;
    } else if (f <= 372) {
      const t = H.clamp((f - 253) / 110, 0, 1);
      camPos = [H.lerp(0.20, 0.95, t), H.lerp(2.02, 1.88, t), H.lerp(6.80, 5.55, t)];
      camLook = [H.lerp(0.15, 1.12, t), H.lerp(2.10, 2.02, t), 0.0];
      fov = H.lerp(41.5, 39.5, t);
    } else if (f <= 390) {
      // 18-frame Dead-Air 0 dB standoff freeze!
      camPos = [0.95, 1.88, 5.45];
      camLook = [1.18, 2.05, 0.0];
      fov = 39.0;
      dof = 0.30;
    } else if (f <= 408) {
      // Spark tension build
      const u = H.clamp((f - 391) / 17, 0, 1);
      camPos = [H.lerp(0.95, 0.65, u), H.lerp(1.88, 1.62, u), H.lerp(5.45, 6.20, u)];
      camLook = [H.lerp(1.18, 0.85, u), H.lerp(2.05, 2.48, u), 0.0];
      fov = H.lerp(39.0, 42.5, u);
      rollDeg = H.lerp(0.0, 3.0, u);
      shake = f >= 395 ? [(f % 2 === 0 ? 0.015 : -0.015), 0.008] : [0, 0];
      dof = 0.25;
    } else {
      // Low-angle eclipse Mega-Lie hero shot!
      const dt = f - 409;
      camPos = [0.22, 1.32, 7.65];
      camLook = [0.35, 3.00, 0.0];
      fov = 46.5;
      rollDeg = dt <= 5 ? 8.2 : H.lerp(8.2, 2.2, H.clamp((dt - 5) / 16, 0, 1));
      shake = H.evalCameraShake(f, 409, 0.075, 0.055);
      speedlines = dt === 0 ? 0.96 : dt === 1 ? 0.58 : dt === 2 ? 0.28 : 0.0;
      dof = 0.0;
    }

    const beat =
      f === 193 ? 'VIP ENTRANCE [SFX_11]'
      : f === 240 ? 'Spotless empty sky!'
      : f === 275 ? 'VO_08 "Look at this liar"'
      : f === 333 ? 'VO_09 "Never told a lie"'
      : f === 380 ? '0 dB dead-air freeze'
      : f === 395 ? 'SPARK IGNITES [SFX_12]'
      : f === 408 ? 'Pre-eclipse terror'
      : f === 409 ? 'MEGA-LIE! [SFX_13]'
      : f === 410 ? 'ECLIPSE! [SFX_14]'
      : f === 432 ? 'All eyes roll up'
      : f === 456 ? 'Handoff -> Super-Batch C'
      : 'VIP beat';

    return {
      stage: 'street',
      beat,
      hero,
      maya,
      toby,
      ped1,
      ped2,
      mayor,
      guard1: makeGuard(guard1X, g1Walk),
      guard2: makeGuard(guard2X, g2Walk),
      bubble: b1,
      bubble2: b2,
      bubble3: b3,
      bubble4: b4,
      ped1Bubble,
      ped2Bubble,
      megaOrb,
      streetProps,
      cam: { pos: camPos, look: camLook, fov, rollDeg, shake, dof, speedlines, whipBlur: 0, eclipse },
    };
  },
});

export const SUPERBATCH_B_META = ACT_B.meta;
export const SUPERBATCH_B_FRAMES = ACT_B.frames;
