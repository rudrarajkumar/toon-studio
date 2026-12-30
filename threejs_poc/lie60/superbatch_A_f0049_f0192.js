// Super-Batch A (Batches 3-8) — 144 Literal 12 FPS Frames (f0049..f0192 | 4.00s..16.00s)
// Compiled deterministically via frame12_compiler.js — zero Math.random() / Date.now().

import { compileAct12FPS } from './frame12_compiler.js';

const VO_CUES_A = [
  { id: 'VO_03', speaker: 'hero', startFrame: 49, endFrame: 57, text: 'Okay, bye!' },
  { id: 'VO_04', speaker: 'hero', startFrame: 85, endFrame: 95, text: 'Wait... everyone has them?!' },
  { id: 'VO_05', speaker: 'toby', startFrame: 107, endFrame: 117, text: 'Whoa... what did you do?!' },
  { id: 'VO_06', speaker: 'hero', startFrame: 120, endFrame: 128, text: "Nothing! I'm totally innocent!" },
  { id: 'VO_07', speaker: 'hero', startFrame: 155, endFrame: 165, text: 'Okay, okay, I can explain!' },
];

const SFX_CUES_A = [
  { id: 'SFX_05', file: 'whoosh_bolt.wav', frame: 48, gainDb: -1, note: 'Hero bolts out of courtyard' },
  { id: 'SFX_06', file: 'whoosh_whip.wav', frame: 66, gainDb: 0, note: '4-frame REA whip-pan into city street' },
  { id: 'SFX_07', file: 'pop_stack_heavy.wav', frame: 131, gainDb: 0, note: 'Lie #3 SO GUILTY stack slam' },
  { id: 'SFX_08', file: 'boing_tray.wav', frame: 133, gainDb: -2, note: 'Toby drops cafeteria lunch tray + food scatter' },
  { id: 'SFX_09', file: 'pop_stack_heavy.wav', frame: 169, gainDb: 0, note: 'Lie #4 NOPE! stack slam' },
  { id: 'SFX_10', file: 'boom_rumble.wav', frame: 187, gainDb: -1, note: 'Offscreen VIP Mayor arrival rumble' },
];

const ACT_A = compileAct12FPS({
  batchId: 'superbatchA',
  startFrame: 49,
  endFrame: 192,
  fps: 12,
  voCues: VO_CUES_A,
  sfxCues: SFX_CUES_A,
  buildFrame(f, time, H) {
    const heroVo = H.activeVoBySpeaker.hero;
    const tobyVo = H.activeVoBySpeaker.toby;

    // -------------------------------------------------------------------------
    // SEGMENT 1 (f0049..f0068): Courtyard Sprint Escape + Start of Whip-Pan
    // -------------------------------------------------------------------------
    if (f <= 68) {
      const tRun = H.clamp((f - 49) / 17, 0, 1);
      const heroX = H.lerp(-0.62, -3.45, H.smoothstep(tRun));
      const runPose = H.evalLocomotionPose(f, { mode: 'run', speed: 1.25 });
      const b1 = H.evalLieBubbleState(f, { popFrame: 10, basePos: [heroX + 0.14, 2.13, 0.10], followX: heroX + 0.14 });
      const b2 = H.evalLieBubbleState(f, { popFrame: 42, basePos: [heroX + 0.24, 2.62, 0.12], followX: heroX + 0.24 });
      b1.rotZ = 0.12;
      b2.rotZ = 0.16;

      // 4-frame whip-pan begins on f0067-f0068
      let camX = H.lerp(-0.10, -0.45, tRun);
      let lookX = H.lerp(-0.10, -0.60, tRun);
      let whipBlur = 0;
      if (f === 67) { camX = -1.6; lookX = -2.6; whipBlur = 0.72; }
      if (f === 68) { camX = -3.4; lookX = -5.2; whipBlur = 0.96; }

      const beat =
        f === 49 ? 'BOLT! [SFX_05]'
        : heroVo ? `VO_03 "${heroVo.text}"`
        : f === 67 ? 'WHIP-PAN! [SFX_06]'
        : f === 68 ? 'Whip-pan cut'
        : 'Courtyard sprint';

      return {
        stage: 'courtyard',
        beat,
        hero: {
          visible: f <= 66,
          pos: [heroX, 0, 0.08], rotY: -1.35, hipY: runPose.hipY,
          headRot: [0.06, 0.55, 0.04], cowlickRotZ: runPose.cowlickRotZ + 0.12,
          expr: 'wide_panic',
          face: { viseme: heroVo ? heroVo.viseme : 'wavy_gritted', lookX: 0.75, lookY: 0.02, sweat: true, sweatOffset: (f * 9) % 72, blush: true },
          armL: runPose.armL, armR: runPose.armR, legL: runPose.legL, legR: runPose.legR,
        },
        maya: {
          visible: true,
          pos: [0.58, 0, 0.07], rotY: -0.42 - tRun * 0.28, hipY: 0,
          headRot: [0.0, -0.22 - tRun * 0.24, -0.02],
          expr: f < 56 ? 'shock' : 'skeptical',
          face: { viseme: f < 56 ? 'vis_O' : 'flat', lookX: -0.92, lookY: 0.00 },
          armL: { swingX: -0.14, swingZ: 0.28, bend: 0.78, bendOut: 0.16 },
          armR: { swingX: -0.14, swingZ: -0.28, bend: 0.78, bendOut: 0.16 },
          legL: { swingX: 0, bend: 0.06 }, legR: { swingX: 0, bend: 0.06 },
        },
        bubble: f <= 66 ? b1 : { visible: false },
        bubble2: f <= 66 ? b2 : { visible: false },
        cam: {
          pos: [camX, 1.64, 4.46], look: [lookX, 1.72, 0.00], fov: 38.5,
          rollDeg: H.lerp(5.2, 2.0, tRun), shake: f === 49 ? [0.025, -0.015] : [0, 0],
          dof: 0.0, speedlines: f <= 52 ? 0.45 : 0.0, whipBlur,
        },
      };
    }

    // -------------------------------------------------------------------------
    // SEGMENT 2 (f0069..f0192): LIVING CITY STREET STAGE
    // -------------------------------------------------------------------------
    const tStreet = (f - 69) / 123;
    // Moving background traffic on the road (deterministic wraps)
    const car1X = -9.5 + ((f - 69) * 0.22) % 22.0;
    const car2X = 11.0 - ((f - 69) * 0.18) % 23.0;

    // Pedestrians stroll smoothly along sidewalk until f0145, then spin & point at Hero's 3-bubble stack!
    const ped1Walk = H.evalLocomotionPose(f, { mode: 'walk', speed: 0.9, phaseOffset: 2 });
    const ped2Walk = H.evalLocomotionPose(f, { mode: 'walk', speed: 0.85, phaseOffset: 9 });

    let ped1X = f < 145 ? H.lerp(-4.6, -2.15, H.clamp((f - 69) / 76, 0, 1)) : -2.15;
    let ped2X = f < 145 ? H.lerp(4.8, 2.35, H.clamp((f - 69) / 76, 0, 1)) : 2.35;
    let ped1RotY = f < 145 ? 1.15 : 0.52;
    let ped2RotY = f < 145 ? -1.15 : -0.58;
    const pedPointing = f >= 148 && f < 188;
    const pedLookMayor = f >= 188;

    const ped1 = {
      visible: true,
      pos: [ped1X, 0, -0.78], rotY: ped1RotY,
      hipY: f < 145 ? ped1Walk.hipY : 0,
      headRot: pedLookMayor ? [0, 0.24, 0] : pedPointing ? [-0.22, 0.20, 0] : [0, 0, 0],
      expr: pedLookMayor ? 'shock' : pedPointing ? 'shock' : 'relieved',
      face: {
        viseme: pedPointing || pedLookMayor ? 'vis_O' : 'flat',
        lookX: pedLookMayor ? 0.92 : pedPointing ? 0.62 : 0.15,
        lookY: pedLookMayor ? 0.0 : pedPointing ? -0.92 : 0.0,
      },
      armL: f < 145 ? ped1Walk.armL : { swingX: -0.20, swingZ: 0.28, bend: 0.65, bendOut: 0.12 },
      armR: f < 145
        ? ped1Walk.armR
        : pedPointing
          ? { swingX: -0.24, swingZ: -1.95, bend: 0.25, bendOut: 0.16 }
          : { swingX: -0.18, swingZ: -0.28, bend: 0.65, bendOut: 0.12 },
      legL: f < 145 ? ped1Walk.legL : { swingX: 0, bend: 0.06 },
      legR: f < 145 ? ped1Walk.legR : { swingX: 0, bend: 0.06 },
    };

    const ped2 = {
      visible: true,
      pos: [ped2X, 0, -0.86], rotY: ped2RotY,
      hipY: f < 145 ? ped2Walk.hipY : 0,
      headRot: pedLookMayor ? [0, 0.28, 0] : pedPointing ? [-0.22, -0.22, 0] : [0, 0, 0],
      expr: pedLookMayor ? 'shock' : pedPointing ? 'shock' : 'neutral',
      face: {
        viseme: pedPointing || pedLookMayor ? 'vis_O' : 'flat',
        lookX: pedLookMayor ? 0.95 : pedPointing ? -0.65 : -0.15,
        lookY: pedLookMayor ? 0.0 : pedPointing ? -0.92 : 0.0,
      },
      armL: f < 145
        ? ped2Walk.armL
        : pedPointing
          ? { swingX: -0.24, swingZ: 1.95, bend: 0.25, bendOut: 0.16 }
          : { swingX: -0.18, swingZ: 0.28, bend: 0.65, bendOut: 0.12 },
      armR: f < 145 ? ped2Walk.armR : { swingX: -0.20, swingZ: -0.28, bend: 0.65, bendOut: 0.12 },
      legL: f < 145 ? ped2Walk.legL : { swingX: 0, bend: 0.06 },
      legR: f < 145 ? ped2Walk.legR : { swingX: 0, bend: 0.06 },
    };

    const ped1Bubble = {
      visible: true,
      pos: [ped1X, 1.98 + Math.sin(f * 0.45) * 0.02, -0.74],
      scale: [0.92, 0.92, 0.92], rotZ: 0.01, tailRotZ: 0, ringAlpha: 0, burstAlpha: 0,
    };
    const ped2Bubble = {
      visible: true,
      pos: [ped2X, 2.10 + Math.cos(f * 0.42) * 0.02, -0.82],
      scale: [0.92, 0.92, 0.92], rotZ: -0.01, tailRotZ: 0, ringAlpha: 0, burstAlpha: 0,
    };

    // Hero trajectory & choreography across Batches 4-8
    let heroX = 0.28;
    let heroZ = 0.22;
    let heroRotY = -0.18;
    let heroHipY = 0;
    let heroHeadRot = [0, 0, 0];
    let heroCowlick = 0;
    let heroExpr = 'wide_panic';
    let heroFace = { viseme: 'wavy_gritted', lookX: 0, lookY: 0, sweat: true, sweatOffset: (f * 8) % 72, blush: false };
    let heroArmL = { swingX: -0.20, swingZ: 0.28, bend: 0.65, bendOut: 0.14 };
    let heroArmR = { swingX: -0.20, swingZ: -0.28, bend: 0.65, bendOut: 0.14 };
    let heroLegL = { swingX: 0, bend: 0.06 };
    let heroLegR = { swingX: 0, bend: 0.06 };

    if (f <= 81) {
      // Skids in from right into street beside shrub
      const t = H.clamp((f - 71) / 10, 0, 1);
      const rp = H.evalLocomotionPose(f, { mode: 'run', speed: 1.15 });
      heroX = H.lerp(3.6, 0.68, H.smoothstep(t));
      heroRotY = -1.20;
      heroHipY = rp.hipY;
      heroCowlick = rp.cowlickRotZ + 0.10;
      heroArmL = rp.armL; heroArmR = rp.armR; heroLegL = rp.legL; heroLegR = rp.legR;
      heroFace = { viseme: 'vis_A', lookX: -0.70, lookY: 0.0, sweat: true, sweatOffset: (f * 10) % 72, blush: true };
    } else if (f <= 96) {
      // Ducks low beside shrub, spots everyone else's tiny yellow bubbles!
      heroX = 0.68;
      heroRotY = -0.35;
      heroHipY = f < 88 ? -0.14 : -0.05;
      heroHeadRot = f < 88 ? [0.05, -0.22, 0] : [-0.08, -0.18, 0];
      heroExpr = f < 86 ? 'cringe' : 'shock';
      heroFace = {
        viseme: heroVo ? heroVo.viseme : 'vis_O',
        lookX: -0.82, lookY: -0.35, sweat: true, sweatOffset: (f * 8) % 72, blush: false,
      };
      heroArmL = { swingX: -0.32, swingZ: 0.36, bend: 1.05, bendOut: 0.16 };
      heroArmR = { swingX: -0.22, swingZ: -1.45, bend: 0.58, bendOut: 0.18 };
      heroLegL = { swingX: 0.06, bend: f < 88 ? 0.34 : 0.16 };
      heroLegR = { swingX: -0.06, bend: f < 88 ? 0.34 : 0.16 };
    } else if (f <= 120) {
      // Steps out trying to look cool while Toby enters from left and stares straight up
      const tStep = H.clamp((f - 97) / 8, 0, 1);
      heroX = H.lerp(0.68, 0.28, H.smoothstep(tStep));
      heroRotY = -0.32;
      heroHipY = 0;
      heroExpr = f < 110 ? 'smug' : 'wide_panic';
      heroFace = {
        viseme: f < 110 ? 'smirk' : 'wavy_gritted',
        lookX: -0.78, lookY: 0.08, sweat: true, sweatOffset: (f * 8) % 72, blush: f >= 112,
      };
      heroArmL = { swingX: -0.14, swingZ: 0.26, bend: 0.50, bendOut: 0.12 };
      heroArmR = { swingX: -0.14, swingZ: -0.26, bend: 0.50, bendOut: 0.12 };
    } else if (f <= 131) {
      // Frantically yells "Nothing! I'm totally innocent!"
      heroX = 0.28;
      heroRotY = -0.34;
      heroHipY = Math.sin(f * 1.4) * 0.012;
      heroExpr = 'wide_panic';
      heroFace = {
        viseme: heroVo ? heroVo.viseme : 'vis_A',
        lookX: -0.80, lookY: 0.04, sweat: true, sweatOffset: (f * 9) % 72, blush: true,
      };
      const wave = Math.sin(f * 1.6) * 0.18;
      heroArmL = { swingX: -0.28, swingZ: 0.68 + wave, bend: 0.90, bendOut: 0.30 };
      heroArmR = { swingX: -0.28, swingZ: -0.68 - wave, bend: 0.90, bendOut: 0.30 };
    } else if (f <= 144) {
      // SQUASHED by Lie #3 "SO GUILTY"!
      const dt = f - 132;
      heroX = 0.28;
      heroRotY = -0.20;
      heroHipY = dt === 0 ? -0.085 : dt === 1 ? -0.060 : -0.038;
      heroHeadRot = dt < 4 ? [0.10, 0, -0.06] : [-0.18, 0, 0];
      heroCowlick = dt === 0 ? -0.22 : dt === 1 ? 0.14 : 0;
      heroExpr = dt < 5 ? 'cringe' : 'wide_panic';
      heroFace = {
        viseme: 'wavy_gritted',
        lookX: 0.0, lookY: dt < 5 ? 0.0 : -1.0, sweat: true, sweatOffset: (f * 9) % 72, blush: true,
      };
      heroArmL = { swingX: -0.34, swingZ: dt === 0 ? 0.82 : 0.34, bend: 1.05, bendOut: 0.24 };
      heroArmR = { swingX: -0.34, swingZ: dt === 0 ? -0.82 : -0.34, bend: 1.05, bendOut: 0.24 };
      heroLegL = { swingX: 0.06, bend: dt === 0 ? 0.34 : 0.18 };
      heroLegR = { swingX: -0.06, bend: dt === 0 ? 0.34 : 0.18 };
    } else if (f <= 169) {
      // Backs up nervously as crowd points, yelling "Okay, okay, I can explain!"
      const tBack = H.clamp((f - 145) / 20, 0, 1);
      heroX = H.lerp(0.28, -0.10, H.smoothstep(tBack));
      heroRotY = -0.06;
      heroHipY = Math.sin(f * 1.1) * 0.01;
      heroExpr = 'wide_panic';
      heroFace = {
        viseme: heroVo ? heroVo.viseme : 'wavy_gritted',
        lookX: f < 156 ? -0.65 : 0.50, lookY: 0.02, sweat: true, sweatOffset: (f * 9) % 72, blush: true,
      };
      heroArmL = { swingX: -0.26, swingZ: 0.62, bend: 0.88, bendOut: 0.26 };
      heroArmR = { swingX: -0.26, swingZ: -0.62, bend: 0.88, bendOut: 0.26 };
    } else {
      // f0170..f0192: SQUASHED by Lie #4 "NOPE!", then on f0188 snaps eyes hard right for VIP Mayor!
      const dt4 = f - 170;
      heroX = -0.10;
      heroRotY = f >= 188 ? 0.28 : -0.04;
      heroHipY = dt4 === 0 ? -0.095 : dt4 === 1 ? -0.065 : -0.030;
      heroHeadRot = f >= 188 ? [0.0, 0.26, 0] : dt4 < 5 ? [0.10, 0, 0.06] : [-0.20, 0, 0];
      heroCowlick = dt4 === 0 ? -0.24 : dt4 === 1 ? 0.14 : 0;
      heroExpr = f >= 188 ? 'shock' : dt4 < 5 ? 'cringe' : 'wide_panic';
      heroFace = {
        viseme: f >= 188 ? 'vis_O' : 'wavy_gritted',
        lookX: f >= 188 ? 0.94 : 0.0,
        lookY: f >= 188 ? 0.02 : -1.0,
        sweat: true, sweatOffset: (f * 9) % 72, blush: dt4 < 12,
      };
      heroArmL = { swingX: -0.32, swingZ: dt4 === 0 ? 0.86 : 0.34, bend: 1.05, bendOut: 0.22 };
      heroArmR = { swingX: -0.32, swingZ: dt4 === 0 ? -0.86 : -0.34, bend: 1.05, bendOut: 0.22 };
      heroLegL = { swingX: 0.06, bend: dt4 === 0 ? 0.36 : 0.14 };
      heroLegR = { swingX: -0.06, bend: dt4 === 0 ? 0.36 : 0.14 };
    }

    // Toby (Cafeteria Kid) enters on f0097 from left carrying cafeteria tray + Kenney 3D food, drops tray on f0133!
    const tobyVisible = f >= 97;
    const tTobyWalk = H.clamp((f - 97) / 11, 0, 1);
    const tobyX = H.lerp(-3.2, -1.18, H.smoothstep(tTobyWalk));
    const tobyWalkPose = H.evalLocomotionPose(f, { mode: 'walk', speed: 1.1, phaseOffset: 4 });
    const tobyDropped = f >= 133;
    const dtDrop = f - 133;
    const tobyJump = dtDrop >= 0 && dtDrop <= 3 ? Math.sin((dtDrop / 3) * Math.PI) * 0.12 : 0;

    const toby = {
      visible: tobyVisible,
      pos: [tobyX, 0, 0.30],
      rotY: f >= 188 ? 0.52 : 0.56,
      hipY: f < 108 ? tobyWalkPose.hipY : tobyJump,
      headRot: f >= 188 ? [0, 0.22, 0] : f >= 109 ? [-0.24, 0.14, 0] : [0, 0.12, 0],
      expr: f < 108 ? 'sparkle_joy' : 'shock',
      face: {
        viseme: tobyVo ? tobyVo.viseme : (f >= 108 ? 'vis_O' : 'smile'),
        lookX: f >= 188 ? 0.94 : f >= 108 ? 0.65 : 0.40,
        lookY: f >= 188 ? 0.0 : f >= 108 ? -0.96 : 0.0,
      },
      // Holds tray forward until f0132, throws arms up in shock on f0133+
      armL: !tobyDropped
        ? { swingX: -0.68, swingZ: 0.14, bend: 0.95, bendOut: 0.08 }
        : { swingX: -0.45, swingZ: f >= 148 && f < 188 ? 1.85 : 0.62, bend: f >= 148 && f < 188 ? 0.30 : 1.05, bendOut: 0.24 },
      armR: !tobyDropped
        ? { swingX: -0.68, swingZ: -0.14, bend: 0.95, bendOut: 0.08 }
        : { swingX: -0.45, swingZ: -0.62, bend: 1.05, bendOut: 0.24 },
      legL: f < 108 ? tobyWalkPose.legL : { swingX: 0, bend: 0.08 },
      legR: f < 108 ? tobyWalkPose.legR : { swingX: 0, bend: 0.08 },
    };

    // Toby's Lunch Tray + 3D Kenney Food Kit Physics Arc (carried -> thrown up -> bounces on sidewalk!)
    let tray = { visible: false };
    let food1 = { visible: false };
    let food2 = { visible: false };
    let food3 = { visible: false };
    if (tobyVisible) {
      if (!tobyDropped) {
        const tx = tobyX + 0.24;
        const ty = 0.72 + (f < 108 ? tobyWalkPose.hipY : 0);
        const tz = 0.62;
        tray = { visible: true, pos: [tx, ty, tz], rot: [0.06, 0.50, 0] };
        food1 = { visible: true, pos: [tx - 0.12, ty + 0.02, tz - 0.02], rot: [0, 0.4, 0] };
        food2 = { visible: true, pos: [tx + 0.14, ty + 0.02, tz - 0.04], rot: [0, 0.2, 0] };
        food3 = { visible: true, pos: [tx + 0.02, ty + 0.02, tz + 0.08], rot: [0, 0.8, 0] };
      } else {
        const u = H.clamp(dtDrop / 7, 0, 1);
        const arc = Math.sin(u * Math.PI) * 0.55;
        const bounce = dtDrop >= 7 && dtDrop <= 10 ? Math.sin(((dtDrop - 7) / 3) * Math.PI) * 0.08 : 0;
        const groundY = 0.025;
        tray = {
          visible: true,
          pos: [H.lerp(tobyX + 0.24, tobyX + 0.42, u), H.lerp(0.72, groundY, u * u) + arc * 0.65 + bounce, H.lerp(0.62, 0.92, u)],
          rot: [H.lerp(0.06, 0.0, u), 0.50 + u * 1.1, H.lerp(0, Math.PI, u)],
        };
        food1 = {
          visible: true,
          pos: [H.lerp(tobyX + 0.12, tobyX + 0.10, u), H.lerp(0.74, 0.01, u * u) + arc * 1.05 + bounce, H.lerp(0.60, 1.08, u)],
          rot: [u * 3.1, u * 1.4, u * 2.2],
        };
        food2 = {
          visible: true,
          pos: [H.lerp(tobyX + 0.38, tobyX + 0.68, u), H.lerp(0.74, 0.01, u * u) + arc * 1.25 + bounce, H.lerp(0.58, 0.86, u)],
          rot: [u * 4.2, u * 2.0, u * 1.5],
        };
        food3 = {
          visible: true,
          pos: [H.lerp(tobyX + 0.26, tobyX + 0.36, u), H.lerp(0.74, 0.01, u * u) + arc * 0.95 + bounce, H.lerp(0.70, 1.22, u)],
          rot: [u * 2.4, u * 3.0, u * 2.8],
        };
      }
    }

    // Maya jogs onto right side of street in Batch 8 (f0173..f0192)
    const mayaOnStreet = f >= 173;
    const tMayaRun = H.clamp((f - 173) / 10, 0, 1);
    const mayaX = H.lerp(4.2, 1.42, H.smoothstep(tMayaRun));
    const mayaRun = H.evalLocomotionPose(f, { mode: 'run', speed: 1.05, phaseOffset: 3 });
    const maya = {
      visible: mayaOnStreet,
      pos: [mayaX, 0, 0.32],
      rotY: f >= 188 ? 0.32 : -0.52,
      hipY: f < 183 ? mayaRun.hipY : 0,
      headRot: f >= 188 ? [0, 0.24, 0] : [-0.14, -0.18, 0],
      expr: f >= 188 ? 'shock' : 'smug',
      face: {
        viseme: f >= 188 ? 'vis_O' : 'smirk',
        lookX: f >= 188 ? 0.92 : -0.78,
        lookY: f >= 188 ? 0.0 : -0.55,
      },
      armL: f < 183 ? mayaRun.armL : { swingX: -0.12, swingZ: 0.26, bend: 0.74, bendOut: 0.14 },
      armR: f < 183 ? mayaRun.armR : { swingX: -0.12, swingZ: -0.26, bend: 0.74, bendOut: 0.14 },
      legL: f < 183 ? mayaRun.legL : { swingX: 0, bend: 0.06 },
      legR: f < 183 ? mayaRun.legR : { swingX: 0, bend: 0.06 },
    };

    // Towering 4-Bubble Crimson Stack above Hero (tightly spaced so ALL 4 stay in frame!)
    const stackDip = f === 132 ? -0.07 : f === 170 ? -0.09 : 0;
    const b1 = H.evalLieBubbleState(f, { popFrame: 10, basePos: [heroX, 2.08 + stackDip, 0.22], followX: heroX, scaleMul: 0.94 });
    const b2 = H.evalLieBubbleState(f, { popFrame: 42, basePos: [heroX, 2.52 + stackDip, 0.23], followX: heroX, scaleMul: 0.94 });
    const b3 = H.evalLieBubbleState(f, { popFrame: 132, basePos: [heroX, 2.96 + stackDip, 0.24], followX: heroX, scaleMul: 0.96 });
    const b4 = H.evalLieBubbleState(f, { popFrame: 170, basePos: [heroX, 3.40 + stackDip, 0.25], followX: heroX, scaleMul: 0.98 });

    // Camera choreography across Living City Street (deep focus wide shots + sharp impact tilts!)
    let camPos = [0.0, 1.85, 5.85];
    let camLook = [0.0, 1.80, 0.0];
    let fov = 40.0;
    let rollDeg = 0.0;
    let shake = [0, 0];
    let dof = 0.0;
    let speedlines = 0.0;
    let whipBlur = 0.0;

    if (f === 69) {
      camPos = [2.4, 1.78, 5.60]; camLook = [1.8, 1.74, 0.0]; whipBlur = 0.85;
    } else if (f === 70) {
      camPos = [0.9, 1.78, 5.65]; camLook = [0.5, 1.74, 0.0]; whipBlur = 0.38;
    } else if (f <= 96) {
      camPos = [0.15, 1.76, 5.65]; camLook = [0.10, 1.72, 0.0]; fov = 39.5;
    } else if (f <= 120) {
      const t = H.clamp((f - 97) / 14, 0, 1);
      camPos = [H.lerp(0.15, -0.35, t), 1.82, H.lerp(5.65, 5.35, t)];
      camLook = [H.lerp(0.10, -0.35, t), 1.76, 0.0];
      fov = 39.5;
    } else if (f <= 131) {
      camPos = [-0.25, 1.86, 5.45]; camLook = [-0.25, 1.86, 0.0]; fov = 40.0;
    } else if (f <= 144) {
      // Lie #3 SLAM + Toby tray drop!
      camPos = [-0.22, 1.98, 5.85];
      camLook = [-0.20, 2.00, 0.0];
      fov = 40.5;
      rollDeg = f <= 136 ? 6.2 : H.lerp(6.2, 1.5, (f - 136) / 8);
      shake = H.evalCameraShake(f, 132, 0.048, 0.036);
      dof = f <= 134 ? 0.36 : 0.0;
      speedlines = f === 132 ? 0.90 : f === 133 ? 0.45 : 0.0;
    } else if (f <= 169) {
      // Wide deep-focus crowd reveal
      camPos = [0.0, 2.02, 6.25];
      camLook = [0.0, 2.02, 0.0];
      fov = 41.0;
    } else {
      // Lie #4 "NOPE!" stack slam (-6 deg comedic sting) + Maya arrival + Mayor rumble look right
      camPos = [0.10, 2.15, 6.65];
      camLook = [0.10, 2.14, 0.0];
      fov = 41.5;
      rollDeg = f <= 174 ? -5.8 : H.lerp(-5.8, 0.0, H.clamp((f - 174) / 8, 0, 1));
      const s4 = H.evalCameraShake(f, 170, 0.052, 0.038);
      const sRumble = f >= 188 ? [(f % 2 === 0 ? 0.022 : -0.022), 0.012] : [0, 0];
      shake = [s4[0] + sRumble[0], s4[1] + sRumble[1]];
      dof = f <= 172 ? 0.35 : 0.0;
      speedlines = f === 170 ? 0.92 : f === 171 ? 0.48 : 0.0;
    }

    const beat =
      f === 69 ? 'Street reveal (whip)'
      : f === 82 ? 'Hides by bush'
      : f === 90 ? 'VO_04 "Everyone has them?!"'
      : f === 104 ? 'Toby enters w/ tray'
      : f === 112 ? 'VO_05 "What did you do?!"'
      : f === 125 ? 'VO_06 "Totally innocent!"'
      : f === 132 ? 'LIE #3 SLAM! [SFX_07]'
      : f === 134 ? 'TRAY DROP! [SFX_08]'
      : f === 152 ? 'Crowd points at stack'
      : f === 160 ? 'VO_07 "I can explain!"'
      : f === 170 ? 'LIE #4 NOPE! [SFX_09]'
      : f === 180 ? 'Maya arrives on street'
      : f === 188 ? 'RUMBLE! [SFX_10]'
      : f === 192 ? 'Eyes right -> Super-Batch B'
      : 'Street beat';

    return {
      stage: 'street',
      beat,
      hero: {
        visible: true,
        pos: [heroX, 0, heroZ], rotY: heroRotY, hipY: heroHipY,
        headRot: heroHeadRot, cowlickRotZ: heroCowlick,
        expr: heroExpr, face: heroFace,
        armL: heroArmL, armR: heroArmR, legL: heroLegL, legR: heroLegR,
      },
      maya,
      toby,
      ped1,
      ped2,
      bubble: b1,
      bubble2: b2,
      bubble3: b3,
      bubble4: b4,
      ped1Bubble,
      ped2Bubble,
      streetProps: { car1X, car2X, tray, food1, food2, food3 },
      cam: { pos: camPos, look: camLook, fov, rollDeg, shake, dof, speedlines, whipBlur },
    };
  },
});

export const SUPERBATCH_A_META = ACT_A.meta;
export const SUPERBATCH_A_FRAMES = ACT_A.frames;
